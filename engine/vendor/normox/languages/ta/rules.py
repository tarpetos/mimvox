"""Tamil: a case ending grows into the number word, and "one" has a short form in front of a noun."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer.rules import ahead, quoted
from mimvox_normalizer.steps import Steps, is_letter
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.steps import Said, Step

    Match = re.Match[str]

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, MONEY, SCALES, PER = DATA["units"], DATA["money"], DATA["scales"], DATA["per"]
SHORTS, BEFORE, SHORT_MONTHS, ENDINGS = DATA["shorts"], DATA["before_number"], DATA["months"], DATA["endings"]
ENGLISH, ENGLISH_TENS = DATA["english"], DATA["english_tens"]
MONTHS = json.loads((Path(__file__).parent / "cldr.json").read_text("utf-8"))["months"]


def either(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


# The sign that a vowel has inside a word.
SIGNS = {"அ": "", "ஆ": "ா", "இ": "ி", "ஈ": "ீ", "உ": "ு", "ஐ": "ை", "ஏ": "ே", "ஓ": "ோ"}


def join(word: str, ending: str) -> str:
    """The word with a case ending grown into it: "பத்து" and "இல்" give "பத்தில்"."""
    if not ending:
        return word
    in_m, last = word.endswith("ம்"), word[-1]
    # People type "பத்துல" as they say it, but "கோடில" only after "ு" and "ம்" keeps the sound.
    if ending.startswith("உல") and not in_m and last != "ு":
        ending = "இ" + ending[1:]
    if ending.startswith("கள"):
        return (word[:-2] + "ங்" if in_m else word) + ending
    if ending[:2] in {"க்", "ற்"}:
        glide = "ு" if ending[0] == "க" else "ி"
        if in_m:
            return f"{word[:-2]}த்த{glide}{ending}"
        if last == "ு":
            if glide == "ு" and re.search("(?:எண்ணூறு|நூறு)$", word):
                return f"{word[:-2]}ற்று{ending}"
            return word[:-1] + glide + ending
        ending = "க்" + ending[2:]
        if last in "ிீைே" or word.endswith("ய்"):
            return word + ending
        if last == "்":
            return _bare(word) + "ு" + ending
        return f"{word}வு{ending}"
    sign = SIGNS[ending[0]] + ending[1:]
    if in_m:
        return word[:-2] + ("த்த" if re.match("இ|ஐ|ஓ|ஆல்|உடன்|உல", ending) else "ம") + sign
    if last == "ு":
        return word[:-1] + sign
    if last in "ிீைே":
        return f"{word}ய{sign}"
    return (_bare(word) if last == "்" else f"{word}வ") + sign


def _bare(word: str) -> str:
    """The word without the dot on its last letter, which a "ட்" doubles: "வாட்" is "வாட்ட-"."""
    return f"{word}ட" if re.search("(?<!்)(?<!ஸ்)ட்$", word) else word[:-1]


def spellings() -> dict[str, str]:
    """The ways to write each ending after digits: "இல்", "ல்" and "ில்" are the same."""
    out = {"ஆம": "ஆம்", "கு": "க்கு", "கும்": "க்கும்", "யில்": "இல்", "யை": "ஐ", "வுக்கு": "க்கு", "வுக்குள்": "க்குள்"}
    for ending in ENDINGS:
        out[ending] = ending
        if ending[0] in SIGNS:
            out.setdefault(SIGNS[ending[0]] + ending[1:], ending)
            if ending[:2] == "உல" or (ending[0] in "இஆ" and ending[:2] != "ஆக" and ending != "ஆல்"):
                out.setdefault(ending[1:], ending)
        elif ending[:2] in {"க்", "ற்"}:
            out.setdefault(("ு" if ending[0] == "க" else "ி") + ending, ending)
            out.setdefault("இ" + ending, ending)
    return out


WRITTEN = spellings()
# The last letters of the number word written once more: "5-தாம்", "2-டாவது". After a space they are words.
AGAIN = {
    letters + SIGNS[ending[0]] + ending[1:]: ending
    for letters in ("த", "ட", "ற", "ழ", "க", "ன்ற", "ண்ட", "ந்த", "த்த", "ட்ட")
    for ending in ("ஆம்", "ஆவது", "இல்")
}
# "லட்சத்தை" is "லட்சம்" with an ending, which moves on to the word "ரூபாய்".
BENT = {
    join(word, ending): (said, ending)
    for word, said in (
        ("லட்சம்", "லட்சம்"), ("இலட்சம்", "லட்சம்"), ("கோடி", "கோடி"), ("ஆயிரம்", "ஆயிரம்"), ("மில்லியன்", "மில்லியன்"),
        ("பில்லியன்", "பில்லியன்"), ("லட்சம் கோடி", "லட்சம் கோடி"), ("ஆயிரம் கோடி", "ஆயிரம் கோடி"),
    )
    for ending in ["", *ENDINGS]
    if not ending.startswith("கள")
} | {word: (said, "") for word, said in SCALES.items()}  # fmt: skip

D = r"\u0b80-\u0be5\u200c\u200d"
W = rf"A-Za-z0-9{D}"
START, END = rf"(?<![{W}])", rf"(?![{W}])"
FREE = rf"(?:(?<![{W}.])|(?<=திரு\.)|(?<=டாக்டர்\.))"
NB, NE = r"(?<!\d)(?<!\d[.,:/])", r"(?!\d|[.,:/]\d)"
NUM = r"(?:\d{1,3}(?:,\d{2,3})*(?:,\d{3}|, 000)(?!\d)|\d+)(?:\.\d+)?"
TO = r" ?(?:-|–|—|‐|‑|~|to|டு) ?"
DATE_WORD = "தேதி|திகதி"
WEEKDAY = "(?:திங்கள்|திங்கட்|செவ்வாய்|புதன்|வியாழன்|வியாழக்|வெள்ளி|சனி|ஞாயிறு|ஞாயிற்றுக்)(?:கிழமை)?"
# An ending of the number, written together, after a hyphen or after a space. "ந்" only stands ahead of a date.
SUF = (
    rf"(?: ?[-–‘’'`_]?[-–‘’'`]? ?(?:(?P<suf>{either(WRITTEN)}|(?<! )(?:{either(AGAIN)}|ஆ(?=\?))){END}"
    rf"|(?P<suf2>[ஆா]?ந்|[ஆா]?ம்)(?= ?(?:{DATE_WORD}|ஆண்டு|வகுப்பு|நாள்))))?"
)
MONTH = (
    r"(?:"
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?"
    r"|Nov(?:ember)?|Dec(?:ember)?)\b\.?"
    rf"|(?:{either(m for m in SHORT_MONTHS if m[0] > 'z')})(?:\.,?|(?=[ -]?\d)|{END}))"
)
UNIT = rf"(?P<u>{either(UNITS)})(?![A-Za-z\d²³])(?:(?<=[\"”″%°.])|(?![{D}])|(?=(?:{either(WRITTEN)}){END}))"
PERS = rf"(?: ?(?:/|per|ஒரு) ?(?P<per>{either(PER)}){END})?"
SCALE = rf"(?P<scale>{either(BENT)}){END}"
# "1 கோடியே 10 லட்சம்", "6 ஆயிரத்து 381"
LINKED = r"(?:\d[\d,.]* ?(?:ஆயிரத்து|இ?லட்சத்து|கோடியே|கோடி) ?(?=\d))"
SUM_OF = rf"(?P<links>{LINKED}*)(?P<a>{NUM})(?:{TO}(?:ரூ\.?|₹|Rs\.?)? ?(?P<b>{NUM}))?"
SIGNED = rf"(?:(?:{START}|(?=[$₹€£]))(?P<cur>{either(set(MONEY) - {'/-', '/='})}) ?[.:]? ?)"
CLOCK = r"(?P<h>\d{1,2})(?:[:.](?P<mi>[0-5]\d))?"
HALF_DAY = r"(?:[AaPp]\.?[Mm]\b\.?)"

HALVES = re.compile(
    r" ?(?:மணி ?நேர|மணித்தியால|இ?லட்ச|கோடி|கிலோ|கி\.கி|கிகி|kg|ஏக்கர்|ஹெக்டேர்|வருட|ஆண்டு|மாத|அடி|லிட்டர்|நாள|மடங்கு|பவுன்|டன்|மைல்"
    r"|மில்லியன்|பில்லியன்|ஆயிர|கப்|ஸ்பூன்|டீஸ்பூன்|டேபிள்ஸ்பூன்|வயது|சென்ட்|கிராம்)"
)
PARTS = {(1, 2): "அரை", (1, 4): "கால்", (3, 4): "முக்கால்"}
VULGAR = {"½": 30, "¼": 15, "¾": 45, "1/2": 30, "1/4": 15, "3/4": 45}

DAY = [("அதிகாலை", 4), ("காலை", 12), ("மதியம்", 16), ("மாலை", 19), ("இரவு", 24)]
AFTER_PART = re.compile(
    r"(?:காலை|மாலை|இரவு|மதியம்|நண்பகல்|பிற்பகல்|முற்பகல்|பகல்|நள்ளிரவு|காலம்|எமகண்டம்|குளிகை|மு\.ப\.?|பி\.ப\.?|மணி|நேரம்)"
    r"(?: (?:சுமார்|சரியாக|மணி))?[ :-]*$"
    r"|\d[.:][0-5]\d (?:மணி )?(?:முதல்|மற்றும்|அல்லது) $"
)
ABOUT_TIME = re.compile(
    r"பஸ்|பேருந்து|ரயில்|டிரெயின்|ட்ரெயின்|மீட்டிங்|கூட்டம்|கிளாஸ்|வகுப்பு|கிளம்ப|வந்து|வரேன்|வருவ|புறப்ப|தொடங்|ஆரம்ப|முகூர்த்த"
    r"|பூஜை|டைம்|(?<!மணி )நேரம்:?"
    r"|ஷோ\b|காட்சி|சந்திப்|நைட்|மார்னிங்|ஈவ்னிங்|காலைல|மாலைல|சாயங்கால|ராத்திரி|மீட் பண்ண|எழுந்|தூங்க"
)
NO_TIME = re.compile(
    r" ?(?:%|சதவ|சதவி|விழுக்|ரூ|₹|இ?லட்ச|கோடி|கிலோ|கி\.|மி\.|செ\.|அடி|டிகிரி|°|லிட்டர்|புள்ளி|ஓவர்|மில்லியன்"
    r"|மடங்கு|மீட்டர்|ஏக்கர்|kg|km|மதிப்ப)"
)
COUNTRY = r"1|7|2[07]|3[0-469]|4[013-9]|5[1-8]|6[0-6]|8[1246]|9[0-58]|\d{3}"
TOWN = re.compile(rf"(?:{either(DATA['towns'])}|மாவட்டம்|தமிழ்நாடு|தமிழகம்|அஞ்சல்)$")
CODES = re.compile(
    r"(?i)(?:\botp|ஓடிபி|ஓ\.டி\.பி\.?|\bpin(?: ?code)?|பின் ?கோடு|பின் (?:எண்|நம்பர்)|அஞ்சல் குறியீடு|கடவுச்சொல்|password"
    r"|பாஸ்வேர்ட்|a/c(?: no\.?)?|account(?: no\.?)?|கணக்கு (?:எண்|நம்பர்)|ஆதார்(?: அட்டை)?(?: எண்| நம்பர்)?|\bpnr|கோடு|\bcode|குறியீடு"
    r"|(?:ரயில்|வண்டி) எண்|(?:உதவி|ஹெல்ப்லைன்|இலவச|புகார்|தொடர்பு|தொலைபேசி|தொலைப்பேசி|அலைபேசி|கைபேசி|கைப்பேசி|செல்போன்"
    r"|செல்பேசி|மொபைல்|போன்|ஃபோன்|வாட்ஸ்அப்|வாட்ஸ் ?ஆப்|ஆர்டர்|டிக்கெட்|புக்கிங்"
    r"|வாடிக்கையாளர்|இணைப்பு|கஸ்டமர்|சர்வீஸ்|மீட்டர்|பாலிசி|கார்டு|அட்டை|பதிவு|தேர்வு|நுகர்வோர்|அழைப்பு) ?(?:எண்கள்|எண்|நம்பர்)?"
    r"|(?:order|ticket|tracking|ref|meeting|mobile|phone|ph|mob|cell|contact|call)"
    r"(?: (?:id|no\.?|number))?|\bid|ஐடி|utr|txn|upi(?: ref)?|consumer(?: no\.?)?|eb(?: no\.?)?|policy(?: no\.?)?)"
    r"[ :.#\-–]*(?:is |ஆனது )?$"
)
CALLED = re.compile(
    r"(?:க்கு|ஐ|இல்)? ?(?:என்ற |எனும் )?(?:(?:இலவச |கட்டணமில்லா |உதவி |அவசர |ஹெல்ப்லைன் |தொலைபேசி )*(?:எண்|நம்பர்)"
    r"|ஹெல்ப்லைன்|டயல்|டோல் ஃப்ரீ|அழை|போன் பண்|கால் பண்|போன் செய்|கூப்பிட)"
)
GOALS = re.compile(r"கோல்|வென்ற|வெற்றி|தோல்வி|டிரா|சமநிலை|வீழ்த்தி|தோற்கடி|முன்னிலை|கணக்கில்|செட்|தொடரை|தோற்ற|புள்ளிக்கணக்கு|ஸ்கோர்")
SUMS = re.compile(r"(?i) ?(?:பட்ஜெட்|சம்பள|ரூ|வியூ|டாலர்|மக்கள்|பார்வை|லைக்|சப்ஸ்|ஃபாலோ|views|followers|subs|likes|users|downloads)")
DATED = re.compile(rf"(?i)(?:{DATE_WORD}|நாள்|\bdate|\bdt\.?|{WEEKDAY})[ :.,(-]*$")
DATE_AFTER = re.compile(rf" ?(?:அன்று|அன்னிக்கு|[(,]? ?{WEEKDAY}|(?:காலை|மாலை|இரவு) )")
LENT = re.compile(r"(?:அட்வான்ஸ்|வாடகை|சம்பளம்|கடன்|விலை|பட்ஜெட்|லோன்|முன்பணம்)[ :-]*$")
COUNTED = re.compile(r" ?(?:பேர்|நாள|நாட்க|மணி|மாத|ஆண்டு|வருட|வார|நிமிட|முறை|வயது|ரூபா|சதவ|%|இ?லட்ச|கோடி|ஆயிர|தேதி|திகதி)")
CRICKET = re.compile(r"ரன்|ஓவர்|விக்கெட்|இன்னிங்ஸ்|ஓட்ட|ஸ்கோர்")
MARKS = re.compile(r"(?i)மதிப்பெண்|மார்க்|ரேட்டிங்|rating|review|விமர்சன|ஸ்டார்|மதிப்பீடு")
SHARE = re.compile(r" ?(?:பங்கு|பகுதி|பங்க|மெஜாரிட்டி|பெரும்பான்மை)")
EYES = re.compile(r"கண்ணாடி|பவர்|லென்ஸ்|பார்வை|(?i:power|\b[RL]E\b)")
VERSES = re.compile(
    r"(?:குர்ஆன்|மத்தேயு|மாற்கு|லூக்கா|யோவான்|அப்போஸ்தலர்|ரோமர்|கொரிந்தியர்|கலாத்தியர்|எபேசியர்|பிலிப்பியர்|கொலோசெயர்|தெசலோனிக்கேயர்"
    r"|தீமோத்தேயு|தீத்து|எபிரெயர்|யாக்கோபு|பேதுரு|வெளிப்படுத்துதல்|வெளிப்படுத்தின விசேஷம்|ஆதியாகமம்|யாத்திராகமம்|லேவியராகமம்|எண்ணாகமம்"
    r"|உபாகமம்|யோசுவா|நியாயாதிபதிகள்|சாமுவேல்|ராஜாக்கள்|நாளாகமம்|யோபு|சங்கீதம்|நீதிமொழிகள்|பிரசங்கி|ஏசாயா|எரேமியா|எசேக்கியேல்|தானியேல்"
    r"|மீகா|மல்கியா|அதிகாரம்|வசனம்|கீதை"
    r"|(?<![\u0b80-\u0be5])(?:நீதி|சங்|மத்|மாற்|லூக்|யோவா?|ரோம|கொரி|கலா|எபே|பிலி|எபி|யாக்|ஆதி|யாத்|உபா|ஏசா|எரே|வெளி)\.?)[ .,(:-]*$"
)
COLD = re.compile(r"(?:பேலன்ஸ்|இருப்பு|லாபம்|வெப்பநிலை|வெப்பம்|குளிர்|தட்பவெப்ப|=)\D{0,14}$")
# What stands ahead of a number that names a thing and does not count.
NAMING = re.compile(
    r"(?:எண்|எண்\.|நம்பர்|நெ\.|ஏகே|எஸ்கே|தளபதி|தலைவர்|பகுதி|பாகம்|பக்கம்|பாடல்|பிரிவு|படி|அத்தியாயம்|பிளஸ்|குரூப்|வார்டு|மண்டலம்|பிளாட்|வகுப்பு|வயது|தரம்|கட்டம்|சீசன்"
    r"|லெவல்|பதிப்பு|தொகுதி|அலகு|யூனிட்|அறை|நிலை|சட்டம்|விதி|கேள்வி|பாடம்|அப்பல்லோ|விண்டோஸ்|ஐபோன்|பிக்சல்|ஆண்ட்ராய்டு|[A-Za-z#)]"
    rf"|(?<![{D}])(?:{either(DATA['written_months'])}))[ :.#–-]*$"
)
NO_NOUN = re.compile(rf" (?:{either(DATA['no_noun'])}){END}")
# What people do with it: "1 போதுமா", "1 வாங்கினேன்".
DOING = re.compile(
    rf" (?:போது|வேண|வேண்டா|குடு|கொடு|எடுத்|எடுங்|வாங்க|வாங்கி|இருக்(?!கை)|இருந்|உள்ள(?!ா)|உண்டா|இல்ல|தான|மட்டு|கிடைச்|கிடைக்|கிடைத்"
    rf"|வந்த|வந்து|வருது|வரும்|வரல|இலவச|வெச்|வைங்|வைத்|போட்ட|போடு|அனுப்ப|சேர்த்|சேருங்|ஆச்சு|ஆயி|ஆகு|குறைந்|குறைவ|அதிக|மிச்ச|பாக்கி|எங்க|எவ்வளவு|எவ்ள"
    rf"|என்ன|எப்ப|எப்படி|யார்|யாரு|பத்தல|பத்தாது|சரி(?!ய)|ஓகே|ப்ளீஸ்|கேட்ட|தரேன்|தரவா|தரல|தருவ|தரணும்|தந்|தாரு|ரெடி|காலி(?!ப்ப)|புக்|ஆர்டர்"
    rf"|[{D}]{{2,}}(?:கிறேன்|கிறது|ட்டேன்|ந்தேன்|ினேன்|ந்தது|த்தது|ட்டது|ினார்|த்தார்|ட்டார்|ந்தார்|ார்கள்|ுங்க|ுங்கள்|ச்சு|லாம்|லாமா|ட்டுமா|ணும்|ணுமா"
    rf"|ட்டும்){END})"
)
YEARLY = re.compile(r" ?ஆண்டு(?!கள|கால|வி| (?:கால|பழ|பாரம்பரிய|வரலா))")
FIRST_IN_ROW = re.compile(rf" ?(?:{DATE_WORD}|வகுப்பு|எண்|நம்பர்|இலக்க|படிவ)")
SCHOOL = r"(?:(?<=[Ss]td )|(?<=[Ss]td\. )|(?<=[Cc]lass ))"
ROMAN = r"(?=[XVI])(X{0,3}(?:IX|IV|V?I{0,3}))"
SUM = {
    "+": "கூட்டல்", "-": "கழித்தல்", "−": "கழித்தல்", "–": "கழித்தல்", "x": "பெருக்கல்", "X": "பெருக்கல்", "×": "பெருக்கல்",
    "*": "பெருக்கல்", "/": "வகுத்தல்", "÷": "வகுத்தல்", "=": "சமம்",
}  # fmt: skip
LATIN = {int(number): word for number, word in DATA["latin"].items()}


def rest(m: Match) -> str:
    return m.string[m.end() : m.end() + 60]


def before(m: Match) -> str:
    return ahead(m.string, m.start())


def ending_of(m: Match) -> str:
    """The case ending behind a number as the word wants it."""
    return "ஆம்" if m["suf2"] else (WRITTEN | AGAIN).get(m["suf"], m["suf"]) or ""


def also(m: Match) -> str:
    """The ending behind money and units, where "ம்" is "and": "ரூ.4ம்" is "நான்கு ரூபாயும்"."""
    return "உம்" if m["suf"] == "ம்" else ending_of(m)


def month(name: str) -> str:
    name = name.rstrip(".,")
    return MONTHS[SHORT_MONTHS[name.lower()[:3] if name[0].isascii() else name] - 1]


def short_one(said: str) -> str:
    """The number word in front of a noun: "ஒன்று" is "ஒரு", "இருபத்து ஒன்று" is "இருபத்தொரு"."""
    return re.sub("(^| )ஒன்று$", r"\1ஒரு", re.sub("(?:ு ஒ|ொ)ன்று$", "ொரு", said))


def soft(said: str, then: str) -> str:
    """A hard letter doubles behind "பத்துக்கு": "பத்துக்குப் பன்னிரண்டு"."""
    return f"{said}{then[0]}் {then}" if then[0] in "பத" else f"{said} {then}"


def in_latin(number: int) -> str:
    if number in LATIN:
        return LATIN[number]
    if number < 100:
        return f"{LATIN[number // 10 * 10]} {LATIN[number % 10]}"
    if 1100 <= number < 2000 or 2010 <= number < 2100:
        low = number % 100
        return f"{in_latin(number // 100)} " + (("oh " if low < 10 else "") + in_latin(low) if low else "hundred")
    size, name = next(pair for pair in ((10**6, "million"), (1000, "thousand"), (100, "hundred")) if number >= pair[0])
    return f"{in_latin(number // size)} {name}" + (f" {in_latin(number % size)}" if number % size else "")


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:காலை|மதியம்|பிற்பகல்|மாலை|இரவு)[^\\s\\d]*"
TO_WORD, HOURLY = "முதல்", "பேருந்து|பஸ்|ரயில்|விமானம்"


class Rules(Steps):
    signs = {0xBE6 + digit: str(digit) for digit in range(10)} | {0x2009: " "}

    def steps(self) -> Iterable[Step]:
        yield (
            r"(?<![^\s(:,])([+−–-])\s?(\d{1,2}\.\d\d?)(?!\.?\d)|(?<![\d.,/])(\d{1,2}\.\d\d)([+−–-])(?!\s?\d)",
            self.lens,
        )
        yield (
            r"(?<![\w@.-])[\w-]+(?:\.[\w-]+)*\.(?:com|in|org|net|gov|edu|io|co|lk)\b(?:/\S*)?|(?<!\w)@[A-Za-z_]\w*",
            lambda m: m[0],
        )
        yield from self._phones()
        yield from self._dates()
        yield from self._times()
        yield from self._sums()
        yield from self._money()
        yield from self._parts()
        yield from self._units()
        yield from self._labels()
        yield from self._counts()
        yield from self._shorts()

    def _phones(self) -> Iterable[Step]:
        yield rf"(?<![\w+])(?:\+({COUNTRY})[ -]?|00(\d{{1,3}})[ -])((?:\(?\d\)?[ -]?){{7,11}}\d)(?!\d)", self._abroad
        yield (
            (
                r"(?<![\w.,-])(?:[6-9]\d{4}[ -]\d{5}|[6-9]\d{2}[ -]\d{3}[ -]\d{4}"
                r"|[6-9]\d{3}[ -]\d{6}|[6-9]\d{3}[ -]\d{3}[ -]\d{3}"
                r"|\(?0\d{2,4}(?:\)[ -]?| ?[ -] ?)\d{3,4}[ -]?\d{3,4}"
                r"|\(\d{3}\) ?\d{3}[ -]\d{4}|1[89]00(?:[ -]?\d{3,4}){2}|0[6-9]\d{8,9}|\d{4}(?:[ -]\d{4}){2,3})"
                r"(?!\d)"
            ),
            lambda m: self.groups(m[0]),
        )
        yield (
            rf"{START}([A-Z]{{2}})[ -]?(\d\d?)[ -]?([A-Z]{{1,3}})[ -]?(\d{{4}}){END}",
            lambda m: f"{m[1]} {self.digits(m[2])} {m[3]} {self.digits(m[4])}",
        )
        yield (
            r"(?<![\w*#])\*\d{1,4}(?:\*\d+)*#(?!\w)",
            lambda m: " ".join({"*": "ஸ்டார்", "#": "ஹாஷ்"}.get(sign) or self.digits(sign) for sign in m[0]),
        )
        yield (
            r"(?<![\w.,/-])\d{3,5}(?:[ -]\d{2,7}){1,4}(?![\w/-]|[.,]\d)",
            lambda m: self.groups(m[0]) if CODES.search(before(m)) else None,
        )
        # An account or a consumer number: "09-123-456-789".
        yield (
            r"(?<![\w.,/+-])(?!\d\d-\d\d-(?:\d{4}|\d\d)(?![\d-]))(?:0\d{1,4}(?:-\d{2,6}){2,5}|\d{2,6}(?:-\d{2,6}){3,5})(?![\w/-]|[.,]\d)",
            lambda m: self.groups(m[0]),
        )
        yield r"(?<=[Xx*]{4}) \d{4}(?!\w|[.,]\d)", lambda m: " " + self.digits(m[0])
        yield (
            r"(?:(?<=[A-Z]{5})\d{4}(?=[A-Z]\b)|(?<=[A-Z]{2})\d{5,}(?!\w)|(?<=[Xx*]{2})\d{3,6}(?!\w))(?![.,]\d)",
            lambda m: self.digits(m[0]),
        )
        yield (
            rf"(?<=[{D}])(,? |,? ?[-–] ?)(\d{{3}} ?\d{{3}})(?!\d|[.,]\d)",
            lambda m: " " + self.groups(m[2]) if TOWN.search(before(m)) and not COUNTED.match(rest(m)) else None,
        )
        # A postcode after a dash.
        yield (
            rf"(?<=[{D}])( ?[-–] ?)([56]\d\d ?\d{{3}})(?!\d|[.,]\d)",
            lambda m: (m[1] if " " in m[1] else " ") + self.groups(m[2]),
        )

    def _dates(self) -> Iterable[Step]:
        yield (
            rf"{NB}(?P<d>\d\d?) ?(?P<s>[/.-]) ?(?P<mo>\d\d?) ?(?P=s) ?(?P<y>\d{{4}}|\d\d)(?![\d/]|[.-]\d){SUF}",
            self._date,
        )
        yield rf"{NB}(?P<y>(?:19|20)\d\d)(?P<s>[-/.])(?P<mo>\d\d)(?P=s)(?P<d>\d\d)(?!\d)T?{SUF}", self._date
        yield (
            rf"{NB}(?P<d>\d\d?)(?:st|nd|rd|th)?[ -]?(?P<mon>{MONTH})(?:,? ?-?(?P<y>(?:19|20)\d\d)(?!\d))?{SUF}",
            self._named_date,
        )
        yield (
            (
                rf"{START}(?P<mon>{MONTH})[ -]?(?P<d>\d\d?)(?:st|nd|rd|th)?(?![\d:.]\d|\d|,\d{{3}}(?!\d))"
                rf"(?:,? ?(?P<y>(?:19|20)\d\d)(?!\d))?{SUF}"
            ),
            self._month_first,
        )
        yield (
            rf"{NB}(?P<a>\d\d?)[.-](?P<b>\d\d?)(?![\d:]|[.,/-]\d){SUF}(?P<day> ?(?:அன்று|அன்னிக்கு|{DATE_WORD}))?",
            self._day_and_month,
        )
        yield rf"{START}(?P<mon>{MONTH})[ -]?(?=(?:18|19|20)\d\d(?!\d))", lambda m: f"{month(m['mon'])} "

    def _times(self) -> Iterable[Step]:
        yield (
            rf"{NB}(\d{{1,3}}): ?(\d{{1,3}})(?:{TO}(\d{{1,3}}))?(?![\d:])",
            lambda m: self._ratio(m) if VERSES.search(before(m)) else None,
        )
        yield (
            rf"{NB}(\d\d?):([0-5]\d):([0-5]\d)(?![\d:.])",
            lambda m: f"{self.count(int(m[1]))} மணி {self.count(int(m[2]))} நிமிடம் {self.count(int(m[3]))} விநாடி",
        )
        yield (
            rf"{NB}(\d\d?):([0-5]\d)\.(\d\d?)(?![\d:.])",
            lambda m: f"{self.count(int(m[1]))} நிமிடம் {self.value(f'{int(m[2])}.{m[3]}')} விநாடி",
        )
        yield rf"{NB}(\d\d?)[.:]30(?= ?மணி ?நேர)", lambda m: self.quarters(int(m[1]), 30)
        yield (
            # "காலை 9 - மதியம் 1 மணி"
            rf"{NB}(\d\d?)(?:[.:]([0-5]\d))? ?[-–] ?(?=(?:காலை|மதியம்|நண்பகல்|பிற்பகல்|மாலை|இரவு) \d)",
            lambda m: (
                f"{self.clock(int(m[1]), int(m[2] or 0))} முதல் "
                if int(m[1]) < 25 and AFTER_PART.search(before(m))
                else None
            ),
        )
        yield (
            rf"{NB}(?P<h>\d\d?)-(?P<mi>00|15|30|45)(?= ?மணி(?! ?நேர))",
            lambda m: self.clock(int(m["h"]), int(m["mi"])) if int(m["h"]) < 13 else None,
        )
        yield (
            (
                rf"{NB}{CLOCK} ?(?P<half>{HALF_DAY})?{TO}(?P<h2>\d\d?)(?:[:.](?P<mi2>[0-5]\d))?(?![\d:]|\.\d)"
                rf"(?: ?(?P<half2>{HALF_DAY}))?(?P<word> ?மணி(?! ?நேர|த்தி)[{D}]*)?"
            ),
            self._times_between,
        )
        yield (
            (
                rf"{NB}{CLOCK}(?![\d:]|\.\d)(?: ?(?P<half>{HALF_DAY}))?"
                rf"(?:(?P<word> ?மணி(?! ?நேர|த்தி)[{D}]*)|{SUF})"
            ),
            self._time,
        )
        yield (
            rf"{NB}(\d{{1,3}}): ?(\d{{1,3}})(?:{TO}(\d{{1,3}}))?(?![\d:])",
            self._ratio,
        )

    def _sums(self) -> Iterable[Step]:
        yield r"(?<![\d/])24 ?[/xX×*] ?7(?![\d/])", lambda _m: "ட்வென்டி ஃபோர் செவன்"
        yield rf"{NB}{NUM}(?: ?[-+−–xX×*/÷] ?{NUM}){{1,9}} ?=(?: ?{NUM})?", self._sum
        yield rf"{NB}{NUM}(?: ?[+÷] ?{NUM})+{NE}", self._sum
        yield (
            rf"(?<![{W}<>=/-])([<>]) ?({NUM})(%?)(?![{W}<>/.-])",
            lambda m: join(self.value(m[2]) + " சதவீதம்" * bool(m[3]), "க்கு") + (" மேல்" if m[1] == ">" else "க் கீழ்"),
        )

    def _money(self) -> Iterable[Step]:
        after = rf"(?: ?(?:/-|/=|-/))?(?: ?ரூபாய்{END})?{PERS}{SUF}"
        yield (
            rf"{NB}(\d[\d,]*)\.(\d\d) ?ரூபாய்(?![{D}])",
            lambda m: f"{short_one(self.value(m[1]))} ரூபாய்" + (f" {self.count(int(m[2]))} காசு" if m[2] != "00" else ""),
        )
        # Before a sum in thousands: "4K" is a screen.
        yield rf"{START}([48]) ?K(?![{W}])(?! ?(?:ரூ|சம்பள))", lambda m: ENGLISH[int(m[1])] + " கே"
        yield rf"{SIGNED}{SUM_OF}(?: ?{SCALE}|(?!\d)){after}", self._price
        yield (
            rf"{NB}(?P<cur>(?!))?{SUM_OF}(?: ?{SCALE})? ?(?P<cur2>{either(MONEY)})(?![A-Za-z{D}]){PERS}{SUF}",
            self._price,
        )

    def _parts(self) -> Iterable[Step]:
        # How often to take a medicine: "1-0-1".
        yield r"(?<![\d-])(\d)-(\d)-(\d)(?![\d-])", lambda m: "-".join(self.count(int(n)) for n in m.groups())
        yield (
            rf"{NB}(\d{{1,2}})(?: (1/2|1/4|3/4)| ?([½¼¾]))(?![\d/])",
            lambda m: self.quarters(int(m[1]), VULGAR[m[2] or m[3]]),
        )
        yield "[½¼¾]", lambda m: {"½": "அரை", "¼": "கால்", "¾": "முக்கால்"}[m[0]]
        yield (
            r"(?<![\d/])\d{1,3}(?:/\d{1,3}){2,}(?![\d/])",
            lambda m: ", ".join(self.count(int(n)) for n in m[0].split("/")),
        )
        yield rf"{NB}(?P<a>\d+(?:\.\d)?) ?/ ?(?P<b>\d{{1,4}})(?![\d/]|[.,]\d|[A-Za-z]){SUF}", self._slash
        yield rf"(?<=\d)/(?=[A-Za-z{D}]{END})", lambda _m: " "

    def _units(self) -> Iterable[Step]:
        yield (
            r"(?<![\d.,])(\d{1,3})(?= (?:sec|min|hour|hr|day|week|month|year)s? ago)(?! 0)",
            lambda m: in_latin(int(m[1])),
        )
        yield rf"{START}([2-5])g(?= ?(?:போன்|நெட்|சேவை|மொபைல்|ஸ்மார்ட்|சிம்|டேட்டா|phone))", lambda m: ENGLISH[int(m[1])] + " ஜி"
        yield (
            r"(?<![\d.,])(\d) ?['’′] ?(\d\d?) ?(?:\"|”|″|''|’’)?(?!\d)",
            lambda m: f"{self.count(int(m[1]))} அடி {self.count(int(m[2]))} அங்குலம்",
        )
        # A car that drives all its wheels.
        yield (
            r"(?<![\w.,/])4 ?[xX×] ?4(?![\d.,'’\"]| ?(?:அடி|மீ|செ|இன்ச்|அங்குல|cm|ft|in|m\b|=))",
            lambda _m: "ஃபோர் பை ஃபோர்",
        )
        yield rf"{NB}({NUM})(['’]|\"|”)? ?[xX×*] ?({NUM})(['’]|\"|”)?(?: ?[xX×*] ?({NUM}))?(?!\d)", self._size
        # "250 கி மைதா" is in grams, "5 கி அரிசி" in kilos.
        yield (
            rf"{NB}(\d{{1,3}}) ?கி(?![.{D}])",
            lambda m: f"{short_one(self.count(int(m[1])))} " + ("கிலோ" if int(m[1]) < 50 else "கிராம்"),
        )
        # "30 ஆயிரம்" is one word: "முப்பதாயிரம்".
        yield rf"{NB}(?P<links>{LINKED}*)(?P<a>\d{{1,3}}) ?ஆயிர(?P<end>[{D}]+)", self._thousands
        yield rf"{NB}(?P<links>{LINKED}+)(?P<a>{NUM})(?= )", lambda m: self.linked(m["links"]) + self.noun_form(m)
        yield rf"(?<![A-Za-z\d])(?<!\d[.,]){SUM_OF} ?{SCALE}(?<=[A-Za-z.])", self._scaled
        yield rf"(?<![A-Za-z\d])(?<!\d[.,]){SUM_OF}(?= ?(?:இ?லட்ச|கோடி|மில்லியன|பில்லியன))", self._scaled
        yield (
            (
                rf"(?<![A-Za-z])(?<!\d)(?<!\d[.,:/])(?P<minus>(?<![{W}])[-−–])?"
                rf"(?P<a>{NUM})(?:%?{TO}(?P<b>{NUM}))? ?{UNIT}{PERS}{SUF}"
            ),
            self._unit,
        )

    def _labels(self) -> Iterable[Step]:
        yield rf"{START}\+([12])(?![\d.,])(?! ?\d)", lambda m: f"பிளஸ் {ENGLISH[int(m[1])]}"
        yield r"(?<=பிளஸ்)[ -]?([12])(?![\d.,])", lambda m: f" {ENGLISH[int(m[1])]}"
        yield rf"{START}(?<!\d[.,])([2-7]) ?(G|ஜி|D|டி)(?![{W}]|\.[{D}])", self._generation
        yield rf"{START}([23])டி(ய[ிை][{D}]*|யாக){END}", lambda m: f"{ENGLISH[int(m[1])]} டி{m[2]}"
        yield rf"{START}([1-6]) ?(?:BHK|bhk|Bhk|பிஹெச்கே|பிஎச்கே){END}", lambda m: ENGLISH[int(m[1])] + " பிஎச்கே"
        yield rf"{START}(T|டி)[ -]?20(?!\d)", lambda m: ("டி" if m[1] == "T" else m[1]) + " ட்வென்டி"
        yield rf"{START}([2-9])0(?:['’]?s|['’]?ஸ்){END}", lambda m: self.english(int(m[1]) * 10)[:-1] + "ீஸ்"
        yield (
            rf"{START}[A-Za-z]{{1,12}}[1-9](?=[A-Za-z])(?:[A-Za-z]+[1-9])*[A-Za-z]*{END}",
            lambda m: re.sub(r"\d", lambda digit: f" {ENGLISH[int(digit[0])]} ", m[0]).strip(),
        )
        yield rf"{START}([A-Z])-?([1-9]\d?){END}", lambda m: f"{m[1]} {self.english(int(m[2]))}"
        yield r"(?<=[A-Za-z] )(\d{1,7})(?= [A-Za-z])", self._among_latin

    def _counts(self) -> Iterable[Step]:
        yield r"(?<![\d.])\d{1,3}(?:\.\d{3}){2,}(?![\d.])", lambda m: self.count(int(m[0].replace(".", "")))
        yield r"(?<!\d)\d+(?:\.\d+){2,}(?!\d)", lambda m: " புள்ளி ".join(self.value(n) for n in m[0].split("."))
        yield rf"{NB}(?P<a>{NUM}){TO}(?P<b>{NUM}){NE}(?!-\d){SUF}", self._spread
        yield rf"(?<=[A-Za-z{D}]) ?-(?P<a>\d+)(?![\d-]|[.,]\d){SUF}", self._dashed
        yield rf"(?<![{W}.])[-−](?P<a>{NUM})(?![\d-]){SUF}", self._minus
        yield r"# ?(?=\d+(?!\w))", lambda _m: "எண் "
        yield rf"{NB}(?P<a>{NUM})\+(?!\d){SUF}", lambda m: f"{self.value(m['a'])} பிளஸ்"
        yield rf"{NB}(?P<a>\d{{2,4}})['’]?s{END}{SUF}", lambda m: join(self.count(int(m["a"])), "கள்")
        yield rf"{NB}(?P<a>\d{{1,3}})(?:st|nd|rd|th)(?![A-Za-z])", self._english_ordinal
        yield rf"{NB}(\d+)-?((?:ந்|த்|ட்|ன்|ண்)?[துறுடுழு]{{2}}){END}", self._said_twice
        yield rf"{NB}1 ?பே(?=ர)", lambda _m: "ஒருவ"
        yield rf"(?P<a>{NUM}){NE}\*?{SUF}", self._number
        yield rf"(?P<a>\d+){SUF}", self._number

    def _shorts(self) -> Iterable[Step]:
        yield (
            rf"(?:பகுதி|பாகம்|அத்தியாயம்|கட்டம்|Part|Phase|Type|உலகப் போர்|குரூப்|அலகு|பாடம்)( ?-? ?){ROMAN}{END}",
            lambda m: m[0].removesuffix(m[2]) + self.count(from_roman(m[2])),
        )
        yield (
            rf"(ஹென்றி|சார்லஸ்|ஜார்ஜ்|லூயி|எட்வர்ட்|ஜான் பால்|நெப்போலியன்|வில்லியம்|எலிசபெத்|பிலிப்|ஜேம்ஸ்) {ROMAN}{END}",
            lambda m: f"{m[1]} {self.ordinal(from_roman(m[2]), 'ஆம்')}",
        )
        yield rf"{START}{ROMAN}(?= (?:வகுப்பு|std\b))", lambda m: self.ordinal(from_roman(m[1]), "ஆம்", " வகுப்பு")
        yield rf"{START}[Ss]td\.? ?(?:{ROMAN}|(\d\d?)){END}", self._standard
        # "கி.மீட்டர்" is half a short form.
        yield rf"{FREE}(கி|செ|மி)\. ?(?=மீட்ட)", lambda m: {"கி": "கிலோ", "செ": "சென்டி", "மி": "மில்லி"}[m[1]]
        yield rf"{MONTH}(?<=\.)(?= ?மாத)", lambda m: month(m[0])
        yield rf"{FREE}(?:{either(BEFORE)})(?= ?[:-]? ?\d)", lambda m: BEFORE[m[0]]
        yield rf"(?:(?<=\d)|(?<=\d ))(மு\.ப|பி\.ப)(?:\.|{END})", lambda m: BEFORE[m[1]]
        yield rf"{FREE}(?:{either(SHORTS)})(?:(?<=[.:)])|{END})", self._short
        yield (
            rf"{START}(?P<u>{either(DATA['units_alone'])})(?![A-Za-z\d²³/])(?:(?![{D}])|(?=(?:{either(WRITTEN)}){END})){SUF}",
            lambda m: self.unit(UNITS[m["u"]], ending_of(m)),
        )
        yield rf"{START}ரூ\.(?=[ ,)]|$)", lambda _m: "ரூபாய்"
        yield rf"%{SUF}", lambda m: join("சதவீதம்", ending_of(m))
        yield r"(?<= )\+(?= )", lambda _m: "பிளஸ்"
        yield rf"(?<![{W})])\+(?=\d)", lambda _m: "பிளஸ் "
        # "30 நாள் x ₹28" is a sum, "10 அடி x 12 அடி" a size.
        yield (
            r" ?(?:(?<= )[xX]|[×*]) ?(?=[₹$\d]|ரூ|Rs)",
            lambda m: (
                " பை " if re.search(r"(?:அடி|மீ\.?|மீட்டர்|இன்ச்|அங்குலம்|ft|cm|inch|['\"])$", before(m)) else " பெருக்கல் "
            ),
        )
        yield r"(?<!\w)@ ?(?=[₹\d]|ரூ|Rs)", lambda _m: "அட் "
        yield r"[≥≤] ?(?=\d)", lambda m: "குறைந்தது " if m[0][0] == "≥" else "அதிகபட்சம் "
        yield r"≈ ?(?=\d)", lambda _m: "சுமார் "
        yield r"(?<= )=(?= )", lambda _m: "சமம்"
        yield rf"#(?=[{W}])", lambda _m: "ஹாஷ்டேக் "
        yield "± ?", lambda _m: "பிளஸ் அல்லது மைனஸ் "
        yield r"~ ?(?=\d)", lambda _m: "சுமார் "

    def prepare(self, text: str) -> str:
        """Many pages write "ர்" with the sign "ா", which looks the same: "போ்" for "பேர்"."""
        text = text.replace("ெ" + "ா", "ொ").replace("ே" + "ா", "ோ").replace("ோ்", "ேர்").replace("ா்", "ர்")
        return self.known_forms(super().prepare(text))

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
                    r"((?:₹|\$|Rs\.?) ?\d[\d,.]*"
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?(?!அடி|மீ|செ\.?மீ|இன்ச்|அங்குல|ft|feet|in|cm|mm|m\b)"
                    r"[A-Za-z\u0b80-\u0bff]{2,}\.?(?: [\u0b80-\u0bff]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:ரூ)\.?)? ?\d)"
                ),
                r"\1 பெருக்கல் ",
            ),
            (r"(?<=[xX×] )(\d{2,4}) ?m(?![\w²³/'])", r"\1 மீட்டர்"),
            (r"(?<=[xX×])( ?\d[\d.]*) ?cm(?!\w)", r"\1 சென்டிமீட்டர்"),
            # A short name of a month before an amount
            (
                rf"(?:{either(m for m in SHORT_MONTHS if m[0] > 'z')})\.(?= ?\d{{1,3}},\d{{3}})",
                lambda m: month(m[0][:-1]),
            ),
            (r"(?i)(?<=news) ?18(?![\w%]|[.,:/]\d)", " எய்ட்டீன்"),
            (r"(?<![\w.,])([2-8])[xX×](?!\w| ?[\d(])", lambda m: f"{self.english(int(m[1]))} எக்ஸ்"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"எக்ஸ் {self.english(int(m[1]))}"),
            (r"(?<![\w.,])(\d{1,3})K(?= ?(?:பஸ்|பேருந்து))", lambda m: f"{self.english(int(m[1]))} கே"),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {self.english(int(m[2]))}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {self.english(int(m[1]))} N {self.english(int(m[2]))}"),
            # "2.45" before hours is two and three quarters
            (
                r"(?<![\w.,:/-])(\d{1,2})\.(15|30|45)(?= ?(?:மணி ?நேர))",
                lambda m: f"{int(m[1]) or ''}{'¼½¾'[int(m[2]) // 15 - 1]}",
            ),
            (
                rf"(?<![\w.,:/-])([1-9]\d?)\.(25|50?|75)(?= ?(?:{TO_WORD}) [\d.]+ ?(?:லட்ச|கோடி))",
                lambda m: m[1] + {"2": "¼", "5": "½", "7": "¾"}[m[2][0]],
            ),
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
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:மணி))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|சத|கிமீ|கி\.|லட்ச|கோடி|ரூ|டிகிரி|மடங்))"
                ),
                r"\1:\2",
            ),
            (rf"(?<![\w.,:/₹$-])(?<![₹$] )(1?\d|2[0-3])\.([0-5][05])(?= (?:{HOURLY}))", r"\1:\2"),
            (r"(?<=[a-z], )([A-Z]{2}) (\d{5})(?![\w]|[.,]\d)", lambda m: f"{m[1]} {self.digits(m[2])}"),
        ]
        for what, by in forms:
            text = re.sub(what, by, text)
        return text

    def _touch(self, first: str, second: str) -> bool:
        return super()._touch(first, second) or (first in set(".,:)%+=") and is_letter(second))

    def is_ending(self, _text: str, _at: int, said: str) -> bool:
        """Whether a word goes on after a taken part of it."""
        return said in {"ஒருவ", "கிலோ", "சென்டி", "மில்லி"}

    def count(self, number: int, table: str = "%spellout-numbering") -> str:
        """Big sums are counted in crores. "ஆயிரத்து" doubles the hard letter behind it."""
        if number >= 10**9:
            crores, left = divmod(number, 10**7)
            return f"{short_one(self.count(crores))} கோடி" + (f"யே {self.count(left)}" if left else "")
        said = super().count(number, table).replace("எண்நூ", "எண்ணூ")
        said = re.sub("(?:ு ஒ|ொ)ன்றாயிர", "ோராயிர", said)
        said = re.sub(
            r"(?:(?<=ொ)|(?<=\bஒ)|ு ஒ)ன்று (?=லட்ச|கோடி)", lambda m: ("ொ" if m[0][0] == "ு" else "") + "ரு ", said
        )
        return re.sub("(?<=்து) (?=([பத]))|(?<=ற்று) (?=([பத]))", lambda m: f"{m[1] or m[2]}் ", said)

    def digits(self, text: str) -> str:
        return " ".join(self.count(int(sign)) for sign in text if sign.isdigit())

    def groups(self, text: str) -> str:
        parts = re.findall(r"\d+", text)
        if len(parts) == 1:
            size = {10: 5, 6: 3}.get(len(parts[0]), len(parts[0]))
            parts = [parts[0][:size], parts[0][size:]] if size < len(parts[0]) else parts
        return ", ".join(self.digits(part) for part in parts)

    def quarters(self, number: int, minute: int) -> str:
        """2 and a half is "இரண்டரை", 2 and a quarter "இரண்டே கால்"."""
        said = self.count(number)
        if minute == 30:
            return f"{said[:-1]}ரை" if number else "அரை"
        part = {15: "கால்", 45: "முக்கால்"}[minute]
        return f"{said[:-1]}ே {part}" if number else part

    def value(self, text: str, *, halves: bool = False) -> str:
        whole, _, part = text.replace(",", "").replace(" ", "").partition(".")
        if part.strip("0") == "" and len(part) == 2:
            part = ""
        if halves and part in {"5", "50"} and int(whole) < 100:
            return self.quarters(int(whole), 30)
        said = self.digits(whole) if len(whole) > 12 or (len(whole) > 2 and whole[0] == "0") else self.count(int(whole))
        return said + (f" புள்ளி {self.digits(part)}" if part else "")

    def english(self, number: int) -> str:
        """A number after a Latin letter: "S23" is "S ட்வென்டி த்ரீ"."""
        if number < 20:
            return ENGLISH[number]
        return ENGLISH_TENS[number // 10] + (f" {ENGLISH[number % 10]}" if number % 10 else "")

    def ordinal(self, number: int, ending: str, after: str = "") -> str:
        """The place in a row: "ஐந்தாம்", "ஐந்தாவது". The first one has a word of its own."""
        if number == 1 and not (ending == "ஆம்" and FIRST_IN_ROW.match(after)):
            return "முதல" + SIGNS["ஆ"] + ending[1:]
        return join(self.count(number), ending)

    def clock(self, hour: int, minute: int) -> str:
        if minute == 0:
            return short_one(self.count(hour))
        if minute in {15, 30, 45} and 0 < hour < 13:
            return self.quarters(hour, minute)
        return f"{self.count(hour)} {self.count(minute)}"

    def unit(self, name: str, ending: str) -> str:
        return join(name.partition("|")[2] or name, ending)

    def noun_form(self, m: Match) -> str:
        """The number as the word after it wants it: "ஒரு நாள்", but "ஒன்று முதல்"."""
        text, after = m["a"], rest(m)
        said = self.value(text, halves=bool(HALVES.match(after)))
        if re.fullmatch(r"(?:1[1-9]|20)\d\d", text):
            return said
        if not said.endswith("ன்று") or "." in text or not re.match(rf" ?[{D}]", after):
            return said
        return said if NO_NOUN.match(after) or DOING.match(after) or NAMING.search(before(m)) else short_one(said)

    def linked(self, links: str) -> str:
        """The words for "1 கோடியே " in front of the rest of the number."""
        out = ""
        for number, name in re.findall(r"(\d[\d,.]*) ?([^\d\s]+)", links):
            said = short_one(self.value(number))
            out += (f"{said[:-1]}ா{name[1:]}" if name.startswith("ஆ") and said[-1] == "ு" else f"{said} {name}") + " "
        return out

    def _abroad(self, m: Match) -> str:
        return f"பிளஸ் {self.digits(m[1] or m[2])}, {self.groups(m[3])}"

    def _date(self, m: Match) -> Said:
        day, name, year = int(m["d"]), int(m["mo"]), int(m["y"])
        if not (0 < day < 32 and 0 < name < 13) or (len(m["y"]) == 2 and m["s"] == "." and not 0 < year < 100):
            return None
        if len(m["y"]) == 2:
            year += 2000 if year < 50 else 1900
        return f"{self.count(day)} {MONTHS[name - 1]} {self.year(year, m)}"

    def year(self, number: int, m: Match) -> str:
        ending = ending_of(m)
        return self.ordinal(number, ending) if ending else self.count(number)

    def _named_date(self, m: Match) -> Said:
        day = int(m["d"])
        if not 0 < day < 32 or (m["mon"].rstrip(".") == "ஆக" and not m["y"]) or m["mon"] in {"மார்", "அக்"}:
            return None
        said = f"{self.count(day)} {month(m['mon'])}"
        return f"{said} {self.year(int(m['y']), m)}" if m["y"] else join(said, ending_of(m))

    def _month_first(self, m: Match) -> Said:
        day, name = int(m["d"]), m["mon"]
        if not 0 < day < 32 or name in {"ஆக", "ஆக்", "மார்", "அக்"}:
            return None
        if m["y"]:
            return f"{month(name)} {self.count(day)}, {self.year(int(m['y']), m)}"
        ending = ending_of(m)
        said = self.ordinal(day, ending, rest(m)) if ending else self.count(day)
        return f"{month(name)} {said}"

    def _day_and_month(self, m: Match) -> Said:
        """A date without a year: "24.12 அன்று"."""
        day, name = int(m["a"]), int(m["b"])
        # "10-12 தேதி" are days.
        dated = m["day"] and ("." in m[0] or day > name)
        if not (0 < day < 32 and 0 < name < 13) or not (dated or ("." in m[0] and DATED.search(before(m)))):
            return None
        return f"{self.count(day)} {join(MONTHS[name - 1], '' if m['day'] else ending_of(m))}{m['day'] or ''}"

    def _ratio(self, m: Match) -> str:
        """A place in a holy book, or parts of a mixture: "3:20"."""
        if re.match(r" ?(?:விகித|என்ற விகித)", rest(m)):
            return f"{join(self.count(int(m[1])), 'க்கு')} {self.count(int(m[2]))}"
        if GOALS.search(rest(m)):
            return f"{self.count(int(m[1]))}-{self.count(int(m[2]))}"
        return f"{self.count(int(m[1]))}, {self.count(int(m[2]))}" + (f" முதல் {self.count(int(m[3]))}" if m[3] else "")

    def _part_of_day(self, hour: int, half: str) -> str:
        hour = hour % 12 + 12 * (half[0] in "Pp")
        return next(name for name, end in DAY if hour < end)

    def _times_between(self, m: Match) -> Said:
        """A stretch of time: "9.30-6.30", "10 AM - 5 PM", "10-12 மணி"."""
        first, last = (int(m["h"]), int(m["mi"] or 0)), (int(m["h2"]), int(m["mi2"] or 0))
        halves = m["half"] or m["half2"]
        if max(first[0], last[0]) > 24 or not (
            halves or m["word"] or ((m["mi"] or m["mi2"]) and max(first[0], last[0]) < 13)
        ):
            return None
        colon = ":" in m[0]
        if not (halves or m["word"] or colon or AFTER_PART.search(before(m)) or ABOUT_TIME.search(before(m)[-30:])):
            return None
        if not halves:
            return f"{self.clock(*first)} முதல் {self.clock(*last)}" + (f" {m['word'].strip()}" if m["word"] else "")
        named = AFTER_PART.search(before(m))
        lead = "" if named else self._part_of_day(first[0], m["half"] or m["half2"]) + " "
        end = self._part_of_day(last[0], m["half2"] or m["half"])
        return f"{lead}{self.clock(*first)} மணி முதல் {end} {self.clock(*last)} மணி"

    def _time(self, m: Match) -> Said:
        hour, minute, half, word = int(m["h"]), int(m["mi"] or 0), m["half"], (m["word"] or "").strip()
        colon = m[0][len(m["h"]) : len(m["h"]) + 1] == ":"
        named = AFTER_PART.search(before(m))
        if hour > 24 or (not half and not m["mi"]) or (word and hour == 24 and minute):
            return None
        about = (
            not (half or word or colon)
            and minute % 5 == 0
            and 0 < hour < 13
            and not NO_TIME.match(rest(m))
            and not re.search("விலை|கட்டண|டிக்கெட்|மதிப்ப|சதவ|%|புள்ளி", before(m)[-25:])
            and (ending_of(m)[:2] == "க்" or ABOUT_TIME.search(before(m)[-40:] + rest(m)[:30]))
        )
        if not (half or word or colon or about) and (
            not named or NO_TIME.match(rest(m)) or re.search("நேரம் $", before(m))
        ):
            return None
        lead = "" if named or not half else self._part_of_day(hour, half) + " "
        said = self.clock(hour, minute)
        exact = minute in {0, 15, 30, 45} and 0 < hour < 13
        if word:
            if word in {"மணி", "மணிக்கு"} and minute and not exact and minute < 10:
                return f"{lead}{self.count(hour)} மணி {self.count(minute)} நிமிட" + ("ம்" if word == "மணி" else "த்துக்கு")
            return f"{lead}{said} {word}"
        if before(m).rstrip(" :-").endswith("மணி"):
            return said
        if exact or minute == 0:
            return lead + join(f"{said} மணி", ending_of(m))
        return lead + join(f"{self.count(hour)} மணி {self.count(minute)} நிமிடம்", ending_of(m))

    def _sum(self, m: Match) -> Said:
        if "=" not in m[0] and re.search(r"\d-\d", m[0]):
            return None
        return " ".join(SUM.get(part) or self.value(part) for part in re.findall(NUM + r"|[-+−–xX×*/÷=]", m[0]))

    def _price(self, m: Match) -> Said:
        name = MONEY[m["cur"] or m["cur2"]]
        first, last = m["a"], m["b"]
        scale, ending = BENT[m["scale"]] if m["scale"] else ("", "")
        ending = also(m) or ending
        per = PER[m["per"]] if m["per"] else ""
        whole, _, paise = first.partition(".")
        lead = self.linked(m["links"])
        if not m["cur"] and before(m).rstrip().endswith("ரூபாய்") and m["cur2"] in {"/-", "/="}:
            return lead + self.value(first)
        small = "காசு" if name.endswith("ரூபாய்") else "சென்ட்" if re.search("டாலர்|யூரோ", name) else ""
        if not (scale or last) and small and len(paise) == 2 and paise != "00":
            rupees = f"{short_one(self.value(whole))} {name} " if whole.strip("0,") else ""
            said = f"{lead}{rupees}{short_one(self.count(int(paise)))}"
            if not re.match(" ?(?:காசு|பைசா|சென்ட்)", rest(m)):
                said = f"{said} {join(small, ending)}"
            return soft(per, said) if per else said
        said = self.value(last or first, halves=bool(scale))
        if "." not in (last or first):
            said = short_one(said)
        if last:
            said = f"{self._first(first, last, halves=bool(scale))}{said}"
        if scale.startswith("ஆயிரம்") and said.endswith("ு"):
            said = f"{said[:-1]}ா{scale[1:]}"
        elif scale:
            said = f"{said} {scale}"
        said = f"{lead}{said} {join(name, ending)}"
        return soft(per, said) if per else said

    def _first(self, first: str, last: str, *, halves: bool = False) -> str:
        """The first of two numbers with what stands between them: "ஐந்து-ஆறு", "ஐந்து முதல் பத்து"."""
        near = first.isdigit() and last.isdigit() and int(last) == int(first) + 1 <= 10
        return self.value(first, halves=halves) + ("-" if near else " முதல் ")

    def _slash(self, m: Match) -> Said:
        """1/2: a part, a day and month, marks out of, wickets, or just two numbers."""
        text, last = m["a"], int(m["b"])
        near, after = before(m)[-40:] + rest(m)[:30], rest(m)
        two = self.count(last)
        if "." in text:
            return f"{join(two, 'க்கு')} {self.value(text)}" if last in {5, 10} else None
        first = int(text)
        one, ending = self.count(first), ending_of(m)
        if 1900 <= first < 2100 and last in {(first + 1) % 100, first + 1}:
            return f"{one}-{join(two, ending)}"
        dated = DATED.search(before(m)) or DATE_AFTER.match(after)
        dated = dated or (ending[:2] in {"க்", "உல"} and first > 12 and not re.search("எண்|கதவு|தெரு", near))
        if 0 < first < 32 and 0 < last < 13 and dated:
            return f"{one} {join(MONTHS[last - 1], ending)}"
        if last == 11 and first in {9, 26} and re.match(r" ?(?:தாக்குதல்|பயங்கரவாத)", after):
            return f"{one} {two}"
        if (
            last == first + 1
            and (first > 1 or re.match(" ?(?:பேர்|முறை)", after))
            and re.match(r" ?(?:வகுப்பு|பேர்|நாள|நாட்க|மாத|வருட|முறை|மணி)", after)
        ):
            return f"{one}-{two}"
        if (part := PARTS.get((first, last))) and not ending:
            return part
        if CRICKET.search(near) and last <= 10 and first > last:
            return f"{join(one, 'க்கு')} {two}"
        if first <= last and MARKS.search(near):
            return soft(join(two, "க்கு"), join(one, ending))
        if first < last < 11 and (SHARE.match(after) or first == 2 == last - 1):
            return f"{join(two, 'இல்')} {one}"
        return f"{one} பை {join(two, ending)}"

    def _size(self, m: Match) -> str:
        if not (m[2] or m[4] or m[5]) and re.match(r" ?(?:ரூ|₹|Rs|/-|=)", rest(m)):
            return f"{self.value(m[1])} பெருக்கல் {self.value(m[3])}"
        said, last = join(self.value(m[1]), "க்கு"), self.value(m[3])
        out = soft(said, last)
        if m[5]:
            out = soft(join(out, "க்கு"), self.value(m[5]))
        mark = m[2] or m[4]
        return out + ("" if not mark else " அடி" if mark in "'’" else " அங்குலம்")

    def _thousands(self, m: Match) -> str:
        said = self.count(int(m["a"]))
        said = "ஓராயிர" if m["a"] == "1" else re.sub("(?:ு ஒ|ொ)ன்றாயிர", "ோராயிர", f"{said[:-1]}ாயிர")
        if m["a"] == "100":
            said = "நூறாயிர"
        return self.linked(m["links"]) + said + m["end"]

    def _scaled(self, m: Match) -> Said:
        """Of "2.5 லட்சம்" only the number is in the match, of "50k" also the scale."""
        first, last = m["a"], m["b"]
        said = self.value(last or first, halves=True)
        said = said if "." in (last or first) else short_one(said)
        said = (self._first(first, last, halves=True) if last else "") + said
        scale = m.groupdict().get("scale")
        # "5 L" is water and "10 B" a class or a house, unless people talk about sums.
        if scale in {"L", "M", "B"} and not (SUMS.match(rest(m)) or LENT.search(before(m))):
            return None
        if scale:
            name = BENT[scale][0]
            said = f"{said[:-1]}ாயிரம்" if name == "ஆயிரம்" and said[-1] == "ு" else f"{said} {name}"
        return self.linked(m["links"]) + said

    def _unit(self, m: Match) -> Said:
        # A quotation mark that closes one before it is no inch.
        line = m.string[max(0, m.start() - 300) : m.start()].rpartition("\n")[2]
        if m["u"] in {'"', "”"} and ("“" in line or quoted(line)):
            return None
        first, last, name, ending = m["a"], m["b"], UNITS[m["u"]], also(m)
        front, _, word = name.rpartition("|")
        said = self.value(last or first, halves=bool(HALVES.match(word)))
        said = said if "." in (last or first) else short_one(said)
        if last:
            said = self._first(first, last, halves=bool(HALVES.match(word))) + said
        if m["minus"]:
            said = f"மைனஸ் {said}"
        front = PER[m["per"]] if m["per"] else front
        front = "" if not front or before(m).rstrip().endswith(front) else f"{front} "
        after = rest(m)
        if word == "சதவீதம்" and not ending and re.match(rf" ?(?:{either(DATA['attributive'])})", after):
            word = "சதவீத"
        stop = "." if m["u"].endswith(".") and m["u"][0] > "z" and not (ending or after.strip()) else ""
        return f"{front}{said} {join(word, ending)}{stop}"

    def _generation(self, m: Match) -> str:
        return f"{ENGLISH[int(m[1])]} " + {"G": "ஜி", "D": "டி"}.get(m[2], m[2])

    def _among_latin(self, m: Match) -> Said:
        """A number inside an English sentence is said in English."""
        near = before(m)[-25:] + rest(m)[:25]
        return None if re.search(rf"[{D}]", near) or m[1][0] == "0" else in_latin(int(m[1]))

    def _spread(self, m: Match) -> str:
        first, last, ending, after = m["a"], m["b"], ending_of(m), rest(m)
        if not ending and re.match(" ?வகுப்பு(?!கள)", after):
            ending = "ஆம்"
        low, high = float(first.replace(",", "").replace(" ", "")), float(last.replace(",", "").replace(" ", ""))
        is_year = re.fullmatch(r"(?:1[1-9]|20)\d\d", first)
        said = self.value(last, halves=bool(HALVES.match(after)))
        if ending:
            said = self.ordinal(int(high), ending, after) if high.is_integer() else join(said, ending)
        elif said.endswith("ன்று") and re.match(rf" [{D}]", after) and not NO_NOUN.match(after) and not is_year:
            said = short_one(said)
        if is_year and len(last) == 2 and int(last) == (low + 1) % 100:
            return f"{self.value(first)}-{said}"
        if VERSES.search(before(m)) or re.search("கீதை", before(m)[-40:]):
            return f"{self.value(first)}, {said}"
        near = before(m)[-45:] + after[:40]
        years = is_year and (len(last) == 2 or re.fullmatch(r"(?:1[1-9]|20)\d\d", last))
        goals = max(low, high) < 31 and GOALS.search(near) and not COUNTED.match(after)
        if is_year and not years and re.search(r" [-–—] ", m[0]):
            return f"{self.value(first)} - {said}"
        if not years and "." not in first + last and (goals or low >= high):
            return f"{self.value(first)}-{said}"
        return self._first(first, last, halves=bool(HALVES.match(after))) + said

    def _dashed(self, m: Match) -> str:
        """The dash of "கோவிட்-19" is no minus, unless it is cold."""
        if m[0][0] == " " and (COLD.search(before(m)) or re.match(r" ?(?:டிகிரி|°)", rest(m))):
            return f" மைனஸ் {self._number(m)}"
        return f" {self._number(m)}"

    def _minus(self, m: Match) -> str:
        cold = COLD.search(before(m)) or re.match(r" ?டிகிரி", rest(m))
        return ("மைனஸ் " if cold else f"{m[0][0]} ") + self._number(m)

    def _english_ordinal(self, m: Match) -> Said:
        after = rest(m)
        number = int(m["a"])
        if number < 4 and re.search("[A-Za-z] $", before(m)):
            return ("", "first", "second", "third")[number]
        if re.match(rf" ?(?:{MONTH}|{either(DATA['written_months'])})", after):
            return self.count(number)
        if standard := re.match(r"(?i) ?(?:std|standard)\b\.?", after):
            return self.ordinal(number, "ஆம்", " வகுப்பு") + " வகுப்பு", m.end() + standard.end()
        return self.ordinal(number, "ஆம்" if re.match(r" ?(?:வகுப்பு|தேதி|ஆண்டு|நூற்றாண்டு)", after) else "ஆவது", after)

    def _said_twice(self, m: Match) -> Said:
        """The end of the number word written behind the number: "5-து பேர்"."""
        said = self.count(int(m[1]))
        return said if said.endswith(m[2]) else None

    def _standard(self, m: Match) -> str:
        return self.ordinal(from_roman(m[1]) if m[1] else int(m[2]), "ஆம்", " வகுப்பு") + " வகுப்பு"

    def _number(self, m: Match) -> str:
        number, ending, after = m["a"], ending_of(m), rest(m)
        if number.isdigit():
            if (
                (len(number) >= 4 and CODES.search(before(m)) and not re.match(r" ?(?:பேர்|ரூ|ஆம்|மாணவ)", after))
                or (len(number) >= 5 and re.search(r"(?:எண்|நம்பர்|\b[Nn]o\.?|\bNO\.?)[ .:–-]*$", before(m)))
                or (len(number) >= 8 and not number.endswith("000"))
                or (len(number) > 2 and number[0] == "0")
                or (
                    (len(number) == 4 or number in {"181", "112", "911", "999", "155"})
                    and CALLED.match((ending + after) if ending in {"க்கு", "ஐ", "இல்"} else after)
                )
            ):
                return join(self.groups(number), ending)
            if ending:
                return (
                    self.ordinal(int(number), ending, after)
                    if ending[:2] in {"ஆம", "ஆவ"}
                    else join(self.value(number), ending)
                )
            if (len(number) == 4 and 1100 <= int(number) < 2100 and YEARLY.match(after)) or (
                int(number) < 32 and re.match(rf" ?(?:{DATE_WORD}|வகுப்பு)(?!கள)", after)
            ):
                return self.ordinal(int(number), "ஆம்", after)
        if ending:
            return join(self.value(number), ending)
        return self.noun_form(m)

    def _short(self, m: Match) -> Said:
        short, after = m[0], rest(m)
        if short == "திரு." and re.match(r"வி\.", after):
            return None
        last = short.endswith(".") and not after.strip()
        return SHORTS[short] + ("." if last else "")

    def lens(self, m: Match) -> Said:
        """The power of glasses, with its sign before or after it."""
        if not EYES.search(before(m)):
            return None
        return ("பிளஸ் " if "+" in (m[1], m[4]) else "மைனஸ் ") + self.value(m[2] or m[3])
