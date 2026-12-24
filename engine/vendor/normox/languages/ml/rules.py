"""Malayalam: a case ending behind the digits grows into the number word, and hundreds and thousands bend to join on."""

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
UNITS, RATES, PER, SCALES, MONEY, SHORTS, BEFORE, SHORT_MONTHS, ENGLISH = (
    DATA[name] for name in ("units", "rates", "per", "scales", "money", "shorts", "before_number", "months", "english")
)
MONTHS = json.loads((Path(__file__).parent / "cldr.json").read_text("utf-8"))["months"]
MONTHS = [name.replace("\u200c", "") for name in MONTHS]


def either(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


# Letters of the script, with the joiners of the old spelling.
D = r"\u0d00-\u0d65\u0d70-\u0d7f\u200c\u200d"
W = rf"A-Za-z0-9{D}"
START, END = rf"(?<![{W}])", rf"(?![{W}])"
# A short form starts here, also right after a title: "പ്രൊഫ.ഡോ.".
FREE = rf"(?:(?<![{W}.])|(?<=ഡോ\.)|(?<=ഫ\.)|(?<=ഫാ\.)|(?<=റവ\.))"
NB, NE = r"(?<!\d)(?<!\d[.,:/])", r"(?!\d|[.,:/]\d)"
NUM = r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)|\d{1,2},\d{5}(?![\d,])|\d+)(?:\.\d+)?"
TO = r" ?(?:-|–|—|−|മുതൽ|മുതല്\u200d?|to) ?"

# Old chillus: a consonant with a virama and a joiner, which many texts have lost.
CHILLU = {"ണ്": "ൺ", "ന്": "ൻ", "ര്": "ർ", "ല്": "ൽ", "ള്": "ൾ"}
OLD = {new: old for old, new in CHILLU.items()}
L = r"(?:ൽ|ല്\u200d?(?![ലയവ]))"


def spelled(pattern: str) -> str:
    """A pattern that also finds the old spellings of the chillus."""
    return re.sub("[ൺൻർൽൾ]", lambda m: f"(?:{m[0]}|{OLD[m[0]]}\u200d?)", pattern)


def context(pattern: str) -> re.Pattern[str]:
    return re.compile(spelled(pattern))


# Case endings behind digits. Those of WRITTEN are also read after a space, as no word starts so.
LOCATIVE = (
    rf"{L}|ലെ(?![{D}])|ലെ(?=ത്ത|ങ്കി|ന്ന)|ലാ(?=ണ|യ|ക|ദ്യ|ര)|ലും(?![{D}])|ലു(?=മാ|മു|ള്ള|ണ്ട)|ലേ(?=ക്ക|യ്ക്ക|ക്|റെ|റ|ത|യു)"
    r"|ലൂടെ|ലധിക|ലൊ(?=രു|തു)|ലോ(?![\u0d00-\u0d7f])|ലുണ്ടാ"
)
DATIVE = (
    rf"ന്(?![{D}])|ന്റെ|ൻ്?റെ|ന്\u200d്?റെ|നു(?![{D}])|നു(?=ള്ള|ശേഷ|മു|മേ)|നും|നാ(?=ണ(?!യ)|യിരു)|നാ(?![{D}])|നകം|നപ്പുറ"
    rf"|നടുത്ത|നെ(?![{D}])|നെ(?=തിര)|നോ(?=ട(?!്ട)|ളം)|നേ(?=ക്കാ)|നേ(?![{D}])|നൊപ്പ|നിട(?=യി|യ്ക്ക)"
)
ORDINAL = rf"ആം(?![{D}])|ആമ(?=ത|ൻ|നാ|ന്)|മത്(?![{D}])|മ(?=ത്തെ|ത്തേ|താ|തെ(?![{D}])|തു(?![{D}]))|ം(?![{D}])"
VOWEL = (
    rf"ഓള|ഓടെ|ഓട്(?![{D}])|ഓടു|ഉം(?![{D}])|ഇൽ|ഇല്\u200d?(?![{D}])|ഇലെ|ഇന്(?![{D}])|എണ്ണ(?=ം|ത്ത)"
    r"|ത്തോള|ത്തിൽ|ത്തില്|ത്തിന|ത്തിന്|ത്തിലധ|ത്തിലേ"
)
SIGN = r"[\u0d3e-\u0d4c]"
BELONGS = rf"കാര(?:ൻ|ന്|നാ|നെ|നു|ി(?!ക|ന))|കളി(?=ൽ|ല്|ലെ|ലാ|ലും|ലേ)|കളുടെ|വും(?![{D}])"
WRITTEN = rf"{LOCATIVE}|{DATIVE}|{ORDINAL}|{VOWEL}|{SIGN}|{BELONGS}|യി(?=(?:ൽ|ല്\u200d?|ലെ)(?![{D}]))|യുടെ(?![{D}])"
# These follow only the digits themselves: apart from them they are words.
GLUED = (
    rf"{WRITTEN}|നായി|നുമ|കൾ|കള്|കളെ|കളു|ആണ|ആയ|ആക്ക|മാണ|ഏറെ|മത|ക്ക്(?![{D}])|യ്ക്ക|ക്കു(?![{D}])|ക്കുള്ള|ക്കും|ക്കാ|ക്കക"
    r"|യി(?=ൽ|ല്|ലെ|ലു|ലാ|ലേ)|യുടെ|യെ|യും|യാ(?=ണ|യ)|യോട|വി(?=ൽ|ല്|ലെ|ലാ|ലേ|ന്)|വിന|വാണ"
)
SUF = rf"(?:(?P<sp> ?[-–−‐](?P<gap> ?)|(?P<gap2> )|)(?P<suf>(?:(?<= )(?:{WRITTEN})|(?<! )(?:{GLUED}))[{D}]*))?"
VOWELS = dict(zip("അആഇഈഉഊഎഏഐഒഓ", ["", *"ാിീുൂെേൈൊോ"], strict=True))

MONTH = (
    r"(?:(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?"
    rf"|Nov(?:ember)?|Dec(?:ember)?|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)\b\.?"
    rf"|(?:{either(name for name in SHORT_MONTHS if name[0] > 'z')})\.)"
)
MONTH_NAMES = spelled(
    "ജനുവരി|ഫെബ്രുവരി|മാർച്ച്|ഏപ്രിൽ|മെയ്|മേയ്?|ജൂൺ|ജൂലൈ|ജൂലായ്|[ആഓ]ഗസ്റ്റ്|[ആഓ]ഗസ്ത്|സെപ്\u200c?റ്റംബർ|സെപ്തംബർ"
    "|ഒക്\u200c?ടോബർ|ഒക്റ്റോബർ|നവംബർ|ഡിസംബർ"
)
UNIT = rf"(?:{either(UNITS)})(?![A-Za-z\d²³])"
SCALE = rf"(?: ?(?P<scale>{either(SCALES)})(?:(?<![{D}])|(?![{D}]))(?![A-Za-z\d]))"
SIGNED = rf"(?:(?<![{W}])(?P<cur>{either(set(MONEY) - {'/-'})}) ?)"
SPAN = rf"(?P<a>{NUM})(?:{TO}(?P<b>{NUM}))?"
CLOCK = r"(?P<h>\d{1,2})(?:(?P<dot>[:.])(?P<mi>\d\d))?"
HALF = r"(?P<half>[AaPp]\.? ?[Mm])(?:\.|(?![A-Za-z]))"
O_CLOCK = r"മണി"

SCHOOL_YEAR = context(r" ?(?:അധ്യയ|അദ്ധ്യയ|സാമ്പത്തി|സീസ|ബാച്ച|അക്കാദ)")
# In front of these "2.5" is "രണ്ടര" and not "രണ്ട് ദശാംശം അഞ്ച്".
HALVES = context(
    r" ?(?:ലക്ഷ|കോടി|ആയിര|മില്യ|ബില്യ|കിലോ|ലിറ്റ|മണി|വർഷ|മാസ|ദിവസ|ഏക്ക|ഹെക്ട|സെന്റ|ശതമാ|മീറ്റ|അടി|ഇഞ്ച|ടൺ|ടീ|ടേ|കപ്പ|ഗ്ലാസ"
    r"|സ്പൂ|മിനി|മിനു|ഗ്രാം|പവ|ഇരട്ടി|മടങ്ങ|ഡിഗ്രി|വയസ|നൂറ്റാ|പേജ|സെക്ക)"
)
QUARTERS = context(r" ?(?:ലക്ഷ|കോടി|മണി(?!ക്കൂ)|കിലോ(?!മീ)|ലിറ്റ|ഏക്ക)")
PARTS = {
    (1, 2): "അര", (1, 4): "കാൽ", (3, 4): "മുക്കാൽ", (1, 3): "മൂന്നിലൊന്ന്", (2, 3): "മൂന്നിൽ രണ്ട്",
    (1, 5): "അഞ്ചിലൊന്ന്", (2, 5): "അഞ്ചിൽ രണ്ട്", (3, 5): "അഞ്ചിൽ മൂന്ന്", (4, 5): "അഞ്ചിൽ നാല്",
}  # fmt: skip
VULGAR = {"½": "5", "¼": "25", "¾": "75", "1/2": "5", "1/4": "25", "3/4": "75"}

DAY = [("അർധരാത്രി", 3), ("പുലർച്ചെ", 6), ("രാവിലെ", 12), ("ഉച്ചയ്ക്ക്", 16), ("വൈകിട്ട്", 19), ("രാത്രി", 24)]
PART_OF_DAY = r"രാവില|വൈകി|വൈകു|രാത്രി|ഉച്ച|പുലർ|സന്ധ്യ|പാതിരാ|അർധരാ|അർദ്ധരാ"
AFTER_PART = context(rf"(?:{PART_OF_DAY})[{D}]*(?: (?:ഏകദേശം|കൃത്യം|ഏതാണ്ട്))? ?$")
ABOUT_TIME = context(rf"{PART_OF_DAY}|മണി|സമയ|ക്ലോക്ക|ടൈം|(?i:time)")
NO_TIME = context(
    r" ?(?:ശതമ|%|രൂപ|₹|ഡോളർ|കിലോ|കോടി|ലക്ഷ|ഇഞ്ച|അടി|മീറ്റ|കി\.മീ|സെ\.മീ|സെക്ക|ഡിഗ്രി|°|ലിറ്റ|ഗ്രാം|മണിക്കൂ|ഓവ|റേറ്റിങ|തീവ്രത"
    r"|മില്യ|ബില്യ|സെന്റ|ഏക്ക|ഹെക്ട|മടങ്ങ|പോയി|യൂണി|റൺ)"
)
# Behind a time these need no other word about time, and those of UNTIL only when nothing is measured.
WHEN = context(
    r" ?(?:ആകുമ്പ|ആവുമ്പ|ആയപ്പ|ആകാറാ|കഴിഞ്ഞപ്പ|കഴിഞ്ഞാ|മണി(?!ക്കൂ))|(?:ന്|നു|നാണ|നായിരു|നേ|നും)(?![\u0d3e-\u0d4d]|റെ| ?(?:മുകളി|താഴെ|മേൽ))"
    r"|ന്റെ (?:ട്രെയി|ട്രയി|ബസ|കെഎസ്ആർടിസി|KSRTC|വണ്ടി|ഷോ|ഫ്ലൈ)| ?[ഓോ]ടെ"
)
UNTIL = context(
    r" ?(?:വരെ|മുതൽ|തൊട്ട്|ആയി|ആയാ|ആകും|ആവും|ആയേ|കഴിഞ്ഞ|കഴിയ|മുമ്പ|മുൻപ|മുന്നേ|ശേഷം|വെച്ച്|എത്ത|ഇറങ്ങ|പുറപ്പെ|തുടങ്ങ|സ്റ്റാർട്ട|യ?്?ക്ക)"
)
DAYS = context(
    r"ഇന്ന്|ഇന്നലെ|നാളെ|മറ്റന്നാ|മിനിഞ്ഞാ|ാഴ്ച|KSRTC|ട്രെയി|ട്രയി|ബസ്|ഫ്ലൈറ്റ|ഫ്ളൈറ്റ|വിമാന|ഷോ|മീറ്റി|ക്ലാസ|ഇന്റർവ്യൂ|ലഞ്ച|അലാറം|കുർബാന|മുഹൂർത്ത"
)
MEASURED = context(
    r"വില|നിരക്ക|ശരാശ|മൂല്യ|റേറ്റ|സൂചിക|പവർ|സെക്ഷ|പതിപ്പ|വേർഷ|(?i:version|gpa|\bph\b|rate|score)|മാർക്ക|സ്കോ|പോയിന്റ|റൺ|ഓവ|ഉയര|നീള|വീതി|ദൂര"
    r"|ഭാര|തൂക്ക|തീവ്ര|റെക്കോ|റെക്കോഡ|രൂപ|ഡോള|ലാഭ|പലിശ|ശതമാ|ഗ്രേഡ|₹"
)
CHANGED = context(r" ?(?:ലാഭ|നഷ്ട|രേഖ|എന്ന|കൂടി|കൂടു|കുറ|ഉയ|ഇടി|താഴ|ആണ് (?:വില|നിര|ശരാ))")
# The numbers of these have a point that is no decimal sign.
SECTIONS = context(
    r"(?:സെക്ഷൻ|വകുപ്പ്|അദ്?ധ്യായം|ഖണ്ഡിക|ക്ലോസ്|ചട്ടം|ചിത്രം|പട്ടിക|ടേബിൾ|പാഠം|വാല്യം|യൂണിറ്റ്|വേർഷൻ|പതിപ്പ്|ആൻഡ്രോയ[്ി]ഡ്|ബ്ലൂടൂത്ത്|യുഎസ്ബി"
    r"|(?i:\b(?:section|sec|fig|figure|table|chapter|clause|version|ver|v|android|ios|bluetooth|usb|unit)))\.? ?$"
)
# Behind these any number of five digits and more is said digit by digit.
NUMBERED = context(r"(?:നമ്പർ|നം|നമ്പ|ഐഡി|(?i:\b(?:no|number|id)))[ .:#–-]*(?:ആണ് |is )?$")
CODES = context(
    r"(?i)(?:otp|ഒടിപി|ഒ\.ടി\.പി\.?|pin|പിൻ ?കോഡ്|പി(?:ൻ|ന്\u200d?)(?: (?:നമ്പർ|നമ്പര്\u200d?))?"
    r"|പാസ്\u200c?വേഡ്|password|passcode|a/c(?: no\.?)?|account(?: no\.?)?"
    r"|അക്കൗണ്ട് (?:നമ്പർ|നമ്പര്\u200d?|നം\.)|ആധാർ(?: നമ്പർ)?|pnr|കോഡ്|code|ഐഡി|\bid|utr|hotline"
    r"|(?:order|ticket|tracking|ref|invoice)(?: no\.?| number| id)?|ട്രെയിൻ (?:നമ്പർ|നം\.)|ട്രെയിന്\u200d? നമ്പര്\u200d?"
    r"|ഹെൽപ്പ്? ?ലൈൻ(?: നമ്പർ)?|ടോൾ ?ഫ്രീ(?: നമ്പർ)?|(?:ഹോട്ട്|ഹെൽപ്പ്?)\u200c? ?ലൈനിലോ?"
    r"|(?:ഫോൺ|മൊബൈൽ|വാട്സ്\u200c?ആപ്പ്|വാട്ട്സ്ആപ്പ്|വിളിക്കുക|വിളിക്കേണ്ട|ബന്ധപ്പെടേണ്ട|ബന്ധപ്പെടുക)"
    r"(?: (?:നമ്പർ|നം\.))?|(?:ഓർഡർ|ടിക്കറ്റ്|ബുക്കിംഗ്|ബുക്കിങ്|രജിസ്റ്റർ|രജിസ്ട്രേഷൻ|കൺസ്യൂമർ|ഉപഭോക്തൃ|കാർഡ്|അക്കൗണ്ട്|മീറ്റർ|ബിൽ|പോളിസി|റോൾ"
    r"|റഫറൻസ്|ട്രാൻസാക്ഷൻ|പാസ്\u200c?പോർട്ട്|ലൈസൻസ്|പരാതി|ഡോക്കറ്റ്|അപേക്ഷാ?) (?:നമ്പർ|നം\.?|ഐഡി)|acc?(?: no\.?)?"
    r"|ഗൂഗിൾ പേ|g ?pay|phonepe|whats ?app"
    r"|phone|mob(?:ile)?|ph|call|contact)"
    r"[ :.#(\-]*(?:is |ആണ് )?$"
)
# A short number to call: "1930 ൽ വിളിക്കുക".
CALLED = context(
    r" ?(?:എന്ന )?(?:(?:ടോൾ ?ഫ്രീ|ഹെൽപ്പ്? ?ലൈൻ)(?: നമ്പ\S*)?|നമ്പ[റര]ി\S+)? ?(?:ഉടൻ |ഉടനെ )?(?:വിളി|ഡയൽ|ബന്ധപ്പെ)"
)
VERSES = context(
    r"(?:മത്തായി|മത്താ|മർക്കോ|ലൂക്കാ|ലൂക്കോ|യോഹ|റോമാ|റോമർ|കോറി|കൊരി|ഗലാ|എഫേ|ഫിലി|കൊളോ|തെസ|തിമോ|തിമൊ|ഹെബ്രാ|എബ്രാ|യാക്കോ|പത്രോ"
    r"|വെളി|ഉത്പ|ഉൽപ|പുറപ്പാ|ലേവ്യ|സംഖ്യ|നിയമാ|ആവർത്ത|ജോഷ്വ|യോശുവ|സാമു|ശമു|രാജാ|ജോബ്|ഇയ്യോ|സങ്കീ|സുഭാ|സദൃശ|ഏശയ്യാ|യെശ|ജറെ|യിരെ"
    rf"|എസെ|യെഹെ|ദാനി|ജോയേ|യോവേ|മലാ|മീഖാ|അധ്യായ|അദ്ധ്യായ|ഖുർആൻ|വിശുദ്ധ|ഗീത|അപ്പ|പ്രവൃ|നടപടി)[{D}]*[ .,:()]*\d?$"
)
GOALS = context(
    r"ജയി|ജയം|വിജയ|തോൽ|പരാജയ|സമനില|ഗോൾ|സ്കോർ|സ്കോറ|സ്‌കോ|തകർ|കീഴട|മുന്നി|ലീഡ്|പരമ്പര|വീഴ്ത്ത|മറികട|(?i:score|won|beat)"
)
CRICKET = context(r"റൺ|വിക്കറ്റ|ഓവ|ഇന്നിംഗ്|ഇന്നിങ്|സ്കോ|സ്‌കോ|ക്രിക്ക|(?i:score|over)")
MARKS = context(r"(?i)മാർക്ക|മാര്ക്ക|marks?|റേറ്റി|rating|സ്കോ|സ്‌കോ|score|review|റിവ്യൂ|പരീക്ഷ|സ്റ്റാർ")
SETS = context(r"സെറ്റ|ടെന്നീ|ബാഡ്മി|വിംബി|ഗ്രാൻ")
LEGAL = context(r"കേസ|നമ്പ|നം\.|ക്രൈം|ഉത്തരവ|ഹർജി|G\.?O|No\.?|റിട്ട്|ബിൽ|ക്രമ|ഫയൽ|സർക്കുലർ|വിജ്ഞാപ")
PRESSURE = context(r"(?i)bp|ബിപി|ബി\.പി|രക്തസമ്മ|പ്രഷ|mmhg")
COUNTED = context(
    r" ?(?:പേ|ആൾ|ദിവസ|മാസ|വർഷ|മണിക്കൂ|മിനി|മിനു|തവണ|ആഴ്ച|രൂപ|കോടി|ലക്ഷ|ഡോള|മത്സര|കളി|വയസ|ടീം|കുട്ടി|എണ്ണ|കിലോ|ശതമ|മീറ്റ|സെറ്റ|പന്ത)"
)
DATED = context(
    r"(?i)(?:തീയതി|തിയതി|തിയ്യതി|തീയ്യതി|ഞായറാഴ്ച|ഞായർ|തിങ്കൾ|തിങ്കളാഴ്ച|ചൊവ്വ|ചൊവ്വാഴ്ച|ബുധൻ|ബുധനാഴ്ച|വ്യാഴം|വ്യാഴാഴ്ച|വെള്ളി|വെള്ളിയാഴ്ച"
    r"|ശനി|ശനിയാഴ്ച|ഇന്ന്|നാളെ|ഇന്നലെ|മറ്റന്നാൾ|ജനനം|ജനന തീയതി|വിവാഹം|കല്യാണം|നിശ്ചയം|ഡേറ്റ്|ഡെയ്റ്റ്|date|dt\.?|dated"
    r"|ബർത്ത്ഡേ|dob|d\.o\.b\.?)[ :,(–-]*$"
)
NO_DAY = context(r" ?(?:പേ[രർ]|വീട|സ്കോ|ഭാഗ|മാർക്ക|തവണ|എണ്ണ|പാസ്|കപ്പ|സ്പൂ|ടീ|ടേ|വോട്ട|സീറ്റ|നമ്പ)")
DAY_AFTER = context(r" ?,? ?\(?(?:തീയതി|തിയ്?യതി|തീയ്യതി|ഞായ|തിങ്ക|ചൊവ്വ|ബുധ|വ്യാഴ|വെള്ളി|ശനി|രാവിലെ|വൈകി)")
MEASURE = context(
    r" ?(?:കപ്പ|ടീ|ടേ|സ്പൂ|tsp|tbsp|cup|കിലോ|kg|ലിറ്റ|മണിക്കൂ|ഏക്ക|ഗ്ലാസ|ഭാഗ|മുറി|ഇഞ്ച|inch|പാക്ക|നാരങ്ങ|സവാള|തേങ്ങ|പേജ|പേ)"
)
# "5-10 മിനിറ്റ്": the "വരെ" comes behind these.
UNIT_WORDS = spelled(
    "രൂപ|ശതമാനം|കിലോമീറ്റർ|മീറ്റർ|സെന്റീമീറ്റർ|വയസ്സ്?|മണി|മിനി?റ്റ്|മിനുട്ട്|മണിക്കൂർ|ദിവസം|ആഴ്ച|മാസം|വർഷം|പേർ|ഡോളർ|ലിറ്റർ|ഗ്രാം"
    "|കിലോ|കിലോഗ്രാം|സെന്റ്|ഏക്കർ|ലക്ഷം|കോടി"
)
# What follows a "1" that is no "ഒരു": words that are no nouns.
NO_NOUN = context(
    rf" (?:മുതൽ|മുതല്|വരെ|ആണ|ആയ|ആകു|എന്ന|എന്നീ|എന്നി|ഉം|കൂടി|മാത്ര|നും|കഴി|വയസ്സിൽ|അല്ല|ഇല്ല|നേടി|ആം|ഞായ|തിങ്ക|ചൊവ്വ|ബുധ|വ്യാഴ|വെള്ളി|ശനി"
    rf"|അഥവാ|അല്ലെ|ഓടെ|ന്|ൽ|ലെ|{MONTH_NAMES})"
)
# In front of a "1" that is a name: "സീസൺ 1", "ജനുവരി 1".
LABEL = context(
    rf"(?:{MONTH_NAMES}|{MONTH}|സീസൺ|ക്ലാസ്|ക്ലാസ്സ്|നമ്പർ|ഭാഗം|പാർട്ട്|വാർഡ്|അധ്യായം|അദ്ധ്യായം|ഘട്ടം|ഗ്രൂപ്പ്|ഫേസ്|ദൃശ്യം"
    r"|ടൈപ്പ്|നിലവാരം|ഡിവിഷൻ|യൂണിറ്റ്|എപ്പിസോഡ്|ലെവൽ|ബ്ലോക്ക്|സെക്ഷൻ|വകുപ്പ്|ഫോർമുല|റാങ്ക്|സർവേ|[A-Za-z]+|#)\u200d? ?[-–:.]? ?$"
)
KINGS = spelled("ജോൺ പോൾ|ചാൾസ്|ലൂയിസ്?|ജോർജ്|ഹെന്റി|എഡ്വേർഡ്|ഫിലിപ്പ്|നെപ്പോളിയൻ|വില്യം|പയസ്|പീയൂസ്|ബെനഡിക്ട്|നിക്കോളാസ്")
QUEENS = spelled("എലിസബത്ത്|കാതറിൻ|മേരി")
ROMAN = r"(X{0,3}(?:IX|IV|V?I{0,3}))"
ROMAN_AFTER = spelled(
    "ഭാഗം|ഘട്ടം|അദ്?ധ്യായം|വാല്യം|പാർട്ട്|ഫേസ്|ടൈപ്പ്|ക്ലാസ്സ്?|യൂണിറ്റ്|പേപ്പർ|ഗ്രേഡ്|മോഡ്യൂൾ|ലോകമഹായുദ്ധം|Part|Phase|Type|Paper|Module"
)
SUM = {
    "+": "പ്ലസ്", "-": "മൈനസ്", "−": "മൈനസ്", "–": "മൈനസ്", "x": "ഗുണം", "X": "ഗുണം", "×": "ഗുണം", "*": "ഗുണം",
    "/": "ഹരണം", "÷": "ഹരണം", "=": "സമം",
}  # fmt: skip
AGO = {"hr": "hour", "hrs": "hours", "min": "minutes", "mins": "minutes", "sec": "seconds", "secs": "seconds"}


def rest(m: Match) -> str:
    return m.string[m.end() : m.end() + 60]


def before(m: Match) -> str:
    return ahead(m.string, m.start())


def about_time(m: Match, minutes: str) -> bool:
    """Whether "8.45" is a time by the words around it."""
    suf = m["suf"] if "suf" in m.re.groupindex else None
    ahead_of, after = before(m), (suf or "") + rest(m)
    if NO_TIME.match(rest(m)) or re.search(r"\.[6-9]\d\D{1,8}$", ahead_of) or re.match(r"\D{1,8}\d+\.[6-9]\d", after):
        return False
    if ABOUT_TIME.search(ahead_of[-30:] + "|" + rest(m)[:25]) or WHEN.match(after):
        return True
    if int(minutes) % 5 or MEASURED.search(ahead_of[-40:]):
        return False
    return bool(UNTIL.match(after) or (DAYS.search(ahead_of[-45:]) and not CHANGED.match(after)))


def joined_on(head: str, word: str) -> str:
    """A number word behind "നൂറ്റി" or "ആയിരത്തി": "നൂറ്റിയഞ്ച്", "ആയിരത്തിപ്പത്ത്"."""
    if word[0] in VOWELS:
        return f"{head}യ{VOWELS[word[0]]}{word[1:]}"
    return head + ("പ്പ" + word[1:] if word == "പത്ത്" else word)


def modern(suf: str) -> str:
    """An ending with the chillus of today."""
    suf = re.sub(r"ൻ്?റെ|ന്\u200d്?റെ", "ന്റെ", suf)
    suf = re.sub("[ണനരലള]്\u200d", lambda m: CHILLU[m[0][:2]], suf)
    return re.sub("(?<!ല)ല്$", "ൽ", suf)


def ending(suf: str) -> str:
    """The ending as it grows into a word: with a vowel sign first."""
    suf = modern(suf)
    suf = re.sub("^ല്(?=നിന്ന)", "ൽ ", suf)
    if suf[0] == "വ" or (suf[0] == "യ" and suf[1:2] in "ിോു") or suf[:2] in {"മാ", "യാ"}:
        suf = suf[1:]
    if suf.startswith("ുടെ"):
        return "ിന്റെ" + suf[3:]
    if suf.startswith("യെ"):
        return "ിനെ" + suf[2:]
    if found := re.match("യ?്?ക്ക്?", suf):
        return "ിന്" if suf.endswith("്") else "ിന" + suf[found.end() :]
    suf = suf.removeprefix("ത്ത")
    if suf[0] in VOWELS:
        return VOWELS[suf[0]] + suf[1:]
    if suf[0] in "ലനൽ":
        return "ി" + suf
    if suf[0] == "ം" or suf[0] == "മ":
        return "ാ" + suf
    return suf


def bend(said: str, suf: str | None) -> str:
    """A number word or the name of a unit with an ending: "അഞ്ച്" and "ന്" is "അഞ്ചിന്"."""
    if not suf:
        return said
    suf = ending(suf)
    stem, last = said[:-1], said[-1]
    if suf.startswith("കാര"):
        return (stem + "ു" if last == "്" else said) + suf
    if suf[0] == "ക":
        return stem + ("ു" + suf if last == "്" else "ങ്ങ" + suf[1:] if last == "ം" else f"{last}{suf}")
    if last in {"്", "ു"}:
        return stem + suf
    if last == "ം":
        if suf.startswith("ാമ") or suf == "ാം":
            return stem + suf
        if suf.startswith("ും"):
            return stem + "വ" + suf
        if said.endswith("ഗ്രാം") or suf[0] == "െ" or suf.startswith(("ാണ", "ായ")):
            return stem + "മ" + suf
        return stem + "ത്ത" + suf
    if last in "ർൽൾൺൻ":
        return stem + {"ർ": "റ", "ൽ": "ല", "ൾ": "ള", "ൺ": "ണ", "ൻ": "ന"}[last] + suf
    suf = re.sub("^ിന്റെ", "ുടെ", re.sub("^ിനെ", "െ", suf))
    if found := re.match("ിന(?:[്ു]?$|(?=ു))", suf):
        return said + ("ക്ക" if last in "ിീ" else "യ്ക്ക") + (suf[found.end() :] or "്")
    return said + "യ" + suf


def in_thousands(first: str, last: str | None, scale: str | None) -> tuple[str, str | None, str | None]:
    """One word for "50k": "അൻപതിനായിരം"."""
    if not scale or not scale.startswith("ആയിരം"):
        return first, last, scale
    first, last = (part and str(round(float(part.replace(",", "")) * 1000)) for part in (first, last))
    return first, last, scale.removeprefix("ആയിരം").strip()


def tail(said: str, m: Match) -> str:
    return bend(said, m["suf"])


def month(name: str) -> int:
    name = name.rstrip(".")
    return SHORT_MONTHS[name.lower()[:3] if name[0].isascii() else name]


def always(said: str) -> Callable[[Match], Said]:
    return lambda _m: said


EYES = context("കണ്ണ|കണ്ണട|ലെൻസ|പവർ|പവര്|കാഴ്ച")


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:രാവിലെ|ഉച്ചയ്ക്ക്|ഉച്ചക്ക്|വൈകിട്ട്|വൈകീട്ട്|രാത്രി)[^\\s\\d]*"
TO_WORD, HOURLY = "മുതൽ|മുതല്\u200d", "ബസ്|ട്രെയിൻ|വിമാനം|കെഎസ്ആർടിസി"


class Rules(Steps):
    signs = {0xD66 + digit: str(digit) for digit in range(10)} | {0x2009: " ", 0x200B: ""}

    def steps(self) -> Iterable[Step]:
        yield (
            r"(?<![^\s(:,])([+−–-])\s?(\d{1,2}[.]\d\d?)(?![\d.])|(?<![\d.,/])(\d{1,2}[.]\d\d?)([+−–-])(?!\s?\d)",
            self._lens,
        )
        yield from self._names()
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

    def _names(self) -> Iterable[Step]:
        site = r"(?<![\w@.-])[\w-]+(?:\.[\w-]+)*\.(?:com|in|org|net|gov|edu|io|co|tv)\b(?:/\S*)?|(?<!\w)@[^\W\d]\w*"
        yield site, lambda m: m[0]
        # "8 hrs ago" stays English.
        yield (
            rf"{NB}(\d{{1,4}}) (hrs?|hours?|mins?|minutes?|secs?|seconds?|days?|weeks?|months?|years?)(?= ago\b)",
            lambda m: f"{self.english(int(m[1]))} {'minute' if m.group(1, 2) == ('1', 'min') else AGO.get(m[2], m[2])}",
        )

    def _phones(self) -> Iterable[Step]:
        yield r"(?<![\w+])(?:\+|00)(\d{1,3})[ -]?((?:\d[ -]?){8,11}\d)(?!\d)" + SUF, self._abroad
        yield (
            (
                r"(?<![\w.,-])(?P<a>[6-9]\d{4}[ -]\d{5}|[6-9]\d{2}[ -]\d{3}[ -]\d{4}|[6-9]\d{3}[ -]\d{6}"
                r"|[6-9]\d{3}[ -]\d{3}[ -]\d{3}|[6-9]\d{3}[ -]\d\d[ -]\d\d[ -]\d\d"
                r"|\(?0\d{2,4}(?:\)[ -]?|[ -])\d{6,8}|\(?0\d{2,4}(?:\)[ -]?|[ -])\d{3,4}[ -]\d{3,4}"
                r"|1[89]00(?:[ -]?\d{3,4}){2}|0[6-9]\d{9}|\d{4}(?:[ -]\d{4}){2,3})(?!\d)" + SUF
            ),
            lambda m: tail(self.groups(m["a"]), m),
        )
        yield (
            rf"{START}([A-Z]{{2}})[ -]?(\d\d?)[ -]?([A-Z]{{1,3}})[ -]?(\d{{1,4}}){END}",
            lambda m: f"{m[1]} {self.digits(m[2])} {m[3]} {self.digits(m[4])}",
        )
        yield (
            r"(?<![\w*#])\*\d{1,4}(?:\*\d+)*#(?!\w)",
            lambda m: " ".join({"*": "സ്റ്റാർ", "#": "ഹാഷ്"}.get(sign) or self.digits(sign) for sign in m[0]),
        )
        yield (
            r"(?<![\w.,/-])\d{2,6}(?:[ -]\d{2,6}){1,4}(?![\w/-]|[.,]\d)",
            lambda m: self.groups(m[0]) if CODES.search(before(m)) else None,
        )
        yield (
            r"(?:(?<=[A-Z]{2})\d{5,}|(?<=[Xx*]{2})\d{3,6}|(?<=\b[A-Z]{2} )\d{6}(?<!000))(?!\w|[.,]\d)",
            lambda m: self.digits(m[0]),
        )
        # A postcode after the name of the town.
        yield (
            rf"(?<=[{D}])( ?[-–] ?)(6[789]\d ?\d{{3}})(?!\d|[.,]\d)",
            lambda m: (m[1] if " " in m[1] else " ") + self.digits(m[2]),
        )

        yield (
            rf"(?:(?<=[{D}] )|(?<=[{D}], ))(6[789]\d{{4}})(?<!00)(?=$|[.,)\n])",
            lambda m: self.digits(m[1]),
        )

    def _dates(self) -> Iterable[Step]:
        yield (
            rf"{NB}(?P<d>\d\d?) ?(?P<s>[/.-]) ?(?P<mo>\d\d?) ?(?P=s) ?(?P<y>\d{{4}}|\d\d)(?![\d/]|[.-]\d){SUF}",
            self._date,
        )
        yield rf"{NB}(?P<y>(?:19|20)\d\d)(?P<s>[-/.])(?P<mo>\d\d)(?P=s)(?P<d>\d\d)(?!\d){SUF}", self._date
        yield (
            rf"{NB}(?P<d>\d\d?)(?:st|nd|rd|th)?[ -]?(?P<mon>{MONTH})(?:,? ?-?(?P<y>(?:19|20)\d\d)(?!\d))?{SUF}",
            self._named_date,
        )
        yield (
            (
                rf"(?<![A-Za-z])(?P<mon>{MONTH}) ?(?P<d>\d\d?)(?:st|nd|rd|th)?(?![\d:.]\d|\d|,\d{{3}}(?!\d)|[A-Za-z])"
                rf"(?:,? (?P<y>(?:19|20)\d\d)(?!\d))?{SUF}"
            ),
            self._named_date,
        )
        # "ലീവ് 23.12 മുതൽ 01.01 വരെ"
        yield (
            rf"{NB}(\d\d?)\.(\d\d?)(?: മുതല്?ൽ? |{TO})(\d\d?)\.(\d\d?)(?![\d.])(?! ?മണി)",
            self._days_between,
        )
        # "ജനുവരി 5-10": the first number is a day as well.
        yield (
            (
                rf"(?P<mon>{MONTH_NAMES})(?P<gap3> )(?P<a>\d\d?)(?:st|nd|rd|th)?(?![\d:.]\d|\d|,\d{{3}}(?!\d))"
                rf"(?= ?[{D},.)]|$)"
                rf"(?! ?മണി){SUF}"
            ),
            lambda m: f"{m['mon']}{m['gap3']}{tail(self.count(int(m['a'])), m)}" if 0 < int(m["a"]) < 32 else None,
        )

    def _times(self) -> Iterable[Step]:
        # "രാവിലെ 7-30ന്", and the doses of a medicine: "1-0-1".
        yield (
            rf"{NB}(?P<h>\d\d?)-(?P<mi>00|15|30|45)(?= ?മണി|ന്|നു){SUF}",
            lambda m: (
                tail(self._clock(int(m["h"]), int(m["mi"]), halves=not m["suf"]), m)
                if AFTER_PART.search(before(m))
                else None
            ),
        )
        yield (
            r"(?<![\w-])([0-3])-([0-3])-([0-3])(?![\w-])",
            lambda m: ", ".join(self.count(int(number)) for number in m.groups()),
        )
        yield (
            rf"{NB}(?P<a>\d{{1,3}}) ?[:;] ?(?P<b>\d{{1,3}})(?:(?P<to>{TO}|, ?)(?P<c>\d{{1,3}}))?(?!\d|:\d)",
            self._verse,
        )
        yield (
            r"(?<=\d )([0-2]?\d):([0-5]\d):([0-5]\d)(?![\d:])",
            lambda m: " ".join(self.count(int(part)) for part in m.groups()),
        )
        yield (
            rf"{NB}(\d\d?):([0-5]\d)[:.]([0-5]\d)(?![\d:.])",
            lambda m: f"{self._some(m[1], 'മണിക്കൂർ')} {self._some(m[2], 'മിനിറ്റ്')} {self._some(m[3], 'സെക്കൻഡ്')}",
        )
        yield (
            rf"{NB}(\d\d?):([0-5]\d)\.(\d\d?)(?![\d:.])",
            lambda m: f"{self._some(m[1], 'മിനിറ്റ്')} {self.value(f'{m[2]}.{m[3]}')} സെക്കൻഡ്",
        )
        yield (
            (
                rf"{NB}(?P<h>\d\d?)(?:[:.](?P<mi>[0-5]\d))?(?: ?(?P<half>[AaPp]\.?[Mm])\.?)?{TO}"
                rf"(?P<h2>\d\d?)(?:[:.](?P<mi2>[0-5]\d))?"
                rf"(?: ?(?P<half2>[AaPp]\.?[Mm])(?:\.|(?![A-Za-z]))|(?= ?{O_CLOCK}(?!ക്കൂ))|(?!\d|[:.]\d))"
            ),
            self._times_between,
        )
        yield (
            rf"{NB}{CLOCK}(?!\d|[:.]\d)(?: ?{HALF})?(?P<word> ?{O_CLOCK}(?!ക്കൂ)[{D}]*)?{SUF}",
            self._time,
        )

    def _sums(self) -> Iterable[Step]:
        yield (
            rf"(?<![{W}<>=/-])([<>]) ?({NUM})(%?)(?![{W}<>/.-])",
            lambda m: (
                bend(f"{self.value(m[2])}{' ശതമാനം' * bool(m[3])}", "നേക്കാൾ") + (" കൂടുതൽ" if m[1] == ">" else " കുറവ്")
            ),
        )
        yield r"(?<![\d/])24 ?[/xX×*] ?7(?![\d/])", always("ട്വന്റി ഫോർ ബൈ സെവൻ")
        # The last two classes of school in Kerala.
        yield r"(?<![\w+)])(?<![\d)] )\+ ?([12])(?![\d+=]|[.,]\d| ?[+=])", lambda m: f"പ്ലസ് {self.english(int(m[1]))}"
        yield rf"{NB}{NUM}(?: ?[-+−–xX×*/÷] ?{NUM}){{1,9}} ?=(?: ?{NUM})?", self._sum
        yield rf"{NB}{NUM}(?: ?[+÷] ?{NUM})+{NE}", self._sum

    def _money(self) -> Iterable[Step]:
        yield (
            rf"{NB}(\d[\d,]*)\.(\d\d)(?<!00) ?രൂപ{END}(?! ?/)",
            lambda m: f"{self._some(m[1].replace(',', ''), 'രൂപ')} {self._some(m[2], 'പൈസ')}" if m[1] != "0" else None,
        )
        yield (
            (
                rf"{SIGNED}(?P<a>{NUM})"
                rf"(?:(?: ?(?P<s1>{either(SCALES)}))?{TO}(?:₹|Rs\.?|രൂ\.?|\$)? ?(?P<b>{NUM}))?(?:{SCALE}|(?!\d))"
                rf"(?: ?(?P<cur2>/-|രൂ\.|രൂ{END}|രൂപ{END}))?(?: ?/ ?(?P<per>{either(PER)}){END})?{SUF}"
            ),
            self._price,
        )
        yield (
            (
                rf"{NB}(?P<cur>(?!))?{SPAN}{SCALE}? ?(?P<cur2>(?:{either(MONEY)})(?:(?<=[.\-$€£¥₹])|{END}))"
                rf"(?: ?/ ?(?P<per>{either(PER)}){END})?{SUF}"
            ),
            self._price,
        )
        yield (
            rf"{NB}(?P<cur>(?!))?{SPAN}{SCALE}? ?(?P<cur2>രൂപ) ?/ ?(?P<per>{either(PER)}){END}{SUF}",
            self._price,
        )

    def _parts(self) -> Iterable[Step]:
        yield (
            rf"{NB}(?P<a>\d{{1,2}})(?: (?P<v>1/2|1/4|3/4)| ?(?P<v2>[½¼¾]))(?![\d/])",
            lambda m: self.mixed(f"{m['a']}.{VULGAR[m['v'] or m['v2']]}"),
        )
        yield "[½¼¾]", lambda m: self.mixed(f"0.{VULGAR[m[0]]}")
        yield (
            rf"{NB}(\d{{1,2}}\.\d) ?/ ?(5|10)(?![\d/]|\.\d)",
            lambda m: f"{bend(self.count(int(m[2])), 'ൽ')} {self.value(m[1], halves=True)}",
        )
        yield (
            r"(?<![\d/])\d{1,4}(?:/\d{1,4}){2,}(?![\d/])",
            lambda m: " ബാർ ".join(self.count(int(n)) for n in m[0].split("/")),
        )
        yield rf"{NB}(9|26)/11(?![\d/])(?= (?:ആക്രമ|ഭീകര|ദുരന്ത|സ്ഫോ))", lambda m: f"{self.english(int(m[1]))} ഇലവൻ"
        yield rf"{NB}(?P<a>\d{{1,5}}) ?[/\\] ?(?P<b>\d{{1,4}})(?![\d/]|[.,]\d|[A-Za-z]){SUF}", self._slash

    def _units(self) -> Iterable[Step]:
        yield (
            rf"{START}([248]) ?[Kk](?= ?(?:വീഡി|വിഡി|ഡിസ്|ടിവി|റെസ|സ്മാ|അൾ|HD|UHD|TV|[Vv]ideo))",
            lambda m: f"{self.english(int(m[1]))} കെ",
        )
        yield (
            r"(?<![\d.,])(\d) ?['’′] ?(\d\d?) ?(?:\"|”|″|''|’’)?(?!\d)",
            lambda m: f"{self._some(m[1], 'അടി')} {self._some(m[2], 'ഇഞ്ച്')}",
        )
        yield (
            rf"{NB}(?<![A-Za-z])({NUM}) ?[xX×*] ?({NUM})(?: ?[xX×*] ?({NUM}))?(?!\d)",
            lambda m: " ബൈ ".join(self.value(size) for size in m.groups() if size),
        )
        yield rf"{NB}{SPAN} ?(?P<u>{either(RATES)})(?![A-Za-z\d]){SUF}", self._rate
        # "50k-60k"
        yield (
            rf"{NB}(?<![A-Za-z])(?P<a>{NUM}) ?(?P<s1>{either(SCALES)}){TO}(?P<b>{NUM}){SCALE}(?P<per>(?!))?{SUF}",
            lambda m: self._scaled(m) if SCALES[m["s1"]] == SCALES[m["scale"]] else None,
        )
        yield rf"{NB}(?<![A-Za-z]){SPAN}{SCALE}(?<![LMB])(?: ?/ ?(?P<per>{either(PER)}){END})?{SUF}", self._scaled
        yield (
            (
                rf"{NB}(?<![A-Za-z]){SPAN} ?(?P<scale>[MB])"
                rf"(?= ?(?:[Vv]iew|[Ff]ollow|[Ss]ubs|വ്യൂ|ഫോളോ|സബ്|ലൈക്ക്))(?P<per>(?!))?{SUF}"
            ),
            self._scaled,
        )
        yield (
            (
                rf"(?<![A-Za-z])(?<!\d)(?<!\d[.,:/])(?P<minus>(?<![{W}])[-−–])?"
                rf"(?P<a>{NUM})(?: ?%?{TO}(?P<b>{NUM}))? ?(?P<u>{UNIT})"
                rf"(?:(?<![{D}])|(?![{D}]))(?: ?/ ?(?P<per>{either(PER)}){END})?{SUF}"
            ),
            self._unit,
        )

    def _labels(self) -> Iterable[Step]:
        yield (
            rf"(?P<n>(?:(?<![{D}])(?:ട്വ(?:ന്റ|ൻറ|ന്\u200dറ|ൻ്റ|ന്റ്റ)ി|ടി)|{START}T)) ?[-–]? ?20(?!\d|[.,]\d){SUF}",
            lambda m: (
                ("ട്വന്റി" if m["n"][0] == "ട" and len(m["n"]) > 2 else m["n"]) + " " + self._foreign("ട്വന്റി", m["suf"])
            ),
        )
        yield rf"{START}([2-6]) ?(?:G|ജി){END}", lambda m: f"{self.english(int(m[1]))} ജി"
        yield rf"{START}([2-7]) ?-?(?:D|ഡി)((?:യ[ിുാ][{D}]*)?){END}", lambda m: f"{self.english(int(m[1]))} ഡി{m[2]}"
        yield rf"{START}([1-6]) ?(BHK|bhk|Bhk|ബിഎച്ച്കെ|RK){END}", lambda m: f"{self.english(int(m[1]))} {m[2]}"
        yield (
            rf"(?:(?<=ന്യൂസ്)|(?<=ന്യൂസ് )|(?<=News)|(?<=News )|(?<=ചിക്കൻ )|(?<=ചിക്കന് )|(?<=ഗോബി ))(18|65){END}",
            lambda m: self.english(int(m[1])),
        )
        # "HbA1c", "SW23", "M340i", "Covid-19", "എ350": digits that belong to letters are said in English.
        yield (
            rf"{START}(?=[A-Za-z]*\d)[A-Za-z]{{1,12}}\d{{1,4}}(?=[A-Za-z])(?:[A-Za-z]+\d{{1,3}})*[A-Za-z]*{END}",
            lambda m: re.sub(r"\d+", lambda digits: f" {self.model(digits[0])} ", m[0]).strip(),
        )
        yield (
            rf"(?:(?<![{W}.])(?P<l>[A-Za-z]{{1,12}}|[{D}]{{1,3}}?)|(?<![{W}.])(?P<l2>[A-Z]{{1,3}})\.)(?P<h>[-–]?)(?P<n>\d{{1,4}}){NE}(?![A-Za-z]){SUF}",
            self._lettered,
        )
        yield (
            rf"{NB}(\d{{1,4}})-(\d{{1,3}})([A-Z]{{1,3}}){END}",
            lambda m: f"{self.model(m[1])}, {self.model(m[2])} {m[3]}",
        )

    def _counts(self) -> Iterable[Step]:
        yield (
            rf"{NB}(?P<a>\d{{1,3}})\.(?P<b>\d{{1,2}}){NE}(?!%){SUF}",
            lambda m: (
                tail(f"{self.count(int(m['a']))} പോയിന്റ് {self.count(int(m['b']))}", m)
                if SECTIONS.search(before(m))
                else None
            ),
        )
        yield (
            rf"(?<!\d)(?P<a>\d+(?:\.\d+){{2,}})(?!\d){SUF}",
            lambda m: tail(" പോയിന്റ് ".join(self.value(part) for part in m["a"].split(".")), m),
        )
        yield (
            rf"{NB}(?P<a>\d)\.0(?![\d.,/%]){SUF}",
            lambda m: (
                None if NO_TIME.match(rest(m)) else self._foreign(f"{self.english(int(m['a']))} പോയിന്റ് സീറോ", m["suf"])
            ),
        )
        yield rf"{NB}(\d+)(st|nd|rd|th){END}(?: ?(ന്|നു){END})?", self._english_ordinal
        yield rf"{NB}(?:19|20)?([2-9]0)['’]?s{END}", lambda m: self.english(int(m[1]))[:-1] + "ീസ്"
        yield rf"{NB}(?P<a>{NUM}){TO}(?P<b>{NUM}){NE}(?!-\d){SUF}", self._spread
        yield (
            r"(?<!\d)(\d{1,3}):(\d{1,3})(?!\d)",
            lambda m: f"{bend(self.count(int(m[1])), 'ന്')} {self.count(int(m[2]))}",
        )
        yield rf"(?<=[A-Za-z{D}])-(?P<a>\d+)(?![\d-]|[.,]\d){SUF}", lambda m: " " + self._number(m)
        yield rf"(?<![{W}.)])[-−](?P<a>{NUM})(?![\d-]){SUF}", self._minus
        yield r"#(?=\d+(?!\w))", always("നമ്പർ ")
        yield (
            rf"(?<![{W}])(?:(?P<more>≥|>=)|≤|<=) ?(?P<a>{NUM})",
            lambda m: f"{bend(self.value(m['a']), 'ഓ')} അതിൽ {'കൂടുതലോ' if m['more'] else 'കുറവോ'}",
        )
        yield rf"(?<![{W}+)/])\+(?=\d{{1,5}}(?!\d))", always("പ്ലസ് ")
        yield r"@ ?(?=₹|Rs|\d)", always("അറ്റ് ")
        yield rf"(?<!\d)(?<!\d,)(?P<a>{NUM})\+(?!\d){SUF}", lambda m: f"{self._number(m)} പ്ലസ്"
        yield rf"{NB}(?P<a>\d{{1,2}}, \d{{3}})(?!\d|,|\.\d)(?= ?(?:രൂപ|പേ|ഡോള|വോട്ട|കോടി)){SUF}", self._number
        yield rf"{NB}1 ?ആ((?:ൾ|ള)[{D}]*)", lambda m: "ഒരാ" + m[1]
        yield rf"(?P<a>{NUM}){NE}{SUF}", self._number
        yield rf"(?P<a>\d+){SUF}", self._number

    def _shorts(self) -> Iterable[Step]:
        joined = {short for short in SHORTS if short.count(".") > 1 or short in {"എ.ഡി", "ബി.സി"}}
        yield (
            rf"(?:{ROMAN_AFTER})( ?[-–]? ?)(?=[XVI]){ROMAN}{END}",
            lambda m: m[0].removesuffix(m[2]) + self.count(from_roman(m[2])),
        )
        yield (
            rf"({KINGS}|{QUEENS})(\u200d? )(?=[XVI]){ROMAN}{END}",
            lambda m: f"{m[1]}{m[2]}{bend(self.count(from_roman(m[3])), 'ാം' if re.match(QUEENS, m[1]) else 'ാമൻ')}",
        )
        yield rf"(?<![A-Za-z]){MONTH}(?= ?(?:19|20)\d\d(?!\d))", lambda m: MONTHS[month(m[0]) - 1]
        yield (
            (
                rf"{FREE}(?:{either(joined)})"
                rf"(?!\.?[{D}])"
            ),
            self._short,
        )
        yield rf"{FREE}(?:{either(BEFORE)})(?= ?\d)", lambda m: BEFORE[m[0]]
        yield (
            rf"{FREE}(?:{either(set(SHORTS) - joined)})(?:(?<=[.:])|{END})(?!/)",
            self._short,
        )
        yield (
            (
                rf"{START}(?P<u>{either(DATA['units_alone'])})(?![A-Za-z\d²³/])(?:(?<![{D}])|(?![{D}]))"
                rf"(?! ?[{D}]{{1,3}}\.){SUF}"
            ),
            lambda m: tail(UNITS[m["u"]], m),
        )
        yield r"%", always("ശതമാനം")
        yield rf"(?<=[%{D}])\+(?![{W}+])", always(" പ്ലസ്")
        yield r"(?<= )\+(?= )", always("പ്ലസ്")
        yield r"(?<= )=(?= )", always("സമം")
        yield rf"(?<=[{W}.\"”]) [xX×] (?=\d)", always(" ബൈ ")
        yield r" ?× ?(?=\d)", always(" ഗുണം ")
        yield rf"#(?=[{W}])", always("ഹാഷ്ടാഗ് ")
        yield "± ?", always("പ്ലസ് ഓർ മൈനസ് ")
        yield r"~ ?(?=\d)", always("ഏകദേശം ")

    def prepare(self, text: str) -> str:
        """Also mends letters typed by their looks: the digits "൪" and "൯" for "ർ" and "ൻ", and "ഒാ" for "ഓ"."""
        text = re.sub(r"(?<=[\u0d05-\u0d4d])([൪൯])(?!\d|[.,]\d)", lambda m: {"൪": "ർ", "൯": "ൻ"}[m[1]], text)
        return self.known_forms(re.sub(r"(?<=\d)([ -]?)ഒാ", r"\1ഓ", super().prepare(text)))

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
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?(?!അടി|മീ|സെ|ഇഞ്ച|ft|feet|in|cm|mm|m\b)"
                    r"[A-Za-z\u0d00-\u0d7f]{2,}\.?(?: [\u0d00-\u0d7f]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:രൂ)\.?)? ?\d)"
                ),
                r"\1 ഗുണം ",
            ),
            (r"(?<=[xX×] )(\d{2,4}) ?m(?![\w²³/'])", r"\1 മീറ്റർ"),
            # A short name of a month before an amount
            (
                rf"(?:{either(m for m in SHORT_MONTHS if m[0] > 'z')})\.(?= ?\d{{1,3}},\d{{3}})",
                lambda m: MONTHS[month(m[0][:-1]) - 1],
            ),
            (r"(?<![\w.,])(\d{1,3})['’′] ?([xX×]) ?(\d{1,3})['’′](?![\w'’′])", r"\1 \2 \3 അടി"),
            (r"(?<![\w.,])([2-8])[xX×](?!\w| ?[\d(])", lambda m: f"{self.english(int(m[1]))} എക്സ്"),
            (r"(?<![\w.,])(\d[\d.]*) ?[\x22”″] ?[xX×] ?(\d[\d.]*) ?[\x22”″]", r"\1x\2 ഇഞ്ച്"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"എക്സ് {self.english(int(m[1]))}"),
            # The two years after the tenth class, and what one gets for nothing
            (r"(?<=പ്ലസ് )([12])(?![\d.,:/%])", lambda m: self.english(int(m[1]))),
            (r"(?<![\w.,:/-])1(?= ?(?:സൗജന്യം|ഫ്രീ)(?![\u0d00-\u0d7f]))", "ഒന്ന്"),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {self.english(int(m[2]))}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {self.english(int(m[1]))} N {self.english(int(m[2]))}"),
            # "2.45" before hours is two and three quarters
            (
                r"(?<![\w.,:/-])(\d{1,2})\.(15|30|45)(?= ?(?:മണിക്കൂ))",
                lambda m: f"{int(m[1]) or ''}{'¼½¾'[int(m[2]) // 15 - 1]}",
            ),
            (rf"(?<![\w.,:/-])(\d{{1,2}}\.[1-9])0(?= ?(?:{TO_WORD}) [\d.]+ ?(?:ലക്ഷ|കോടി))", r"\1"),
            # Days without a year
            (
                r"((?:തീയതി|തിയതി|തീയ്യതി)[ :-]{0,3}(?:[012]?[1-9]|[123]0|31))\.(0?[1-9]|1[0-2])(?![\d%]|[.,/-]\d)",
                r"\1/\2",
            ),
            (
                r"(?<![\w.,/:₹$-])(?<![₹$] )(1[3-9]|2\d|3[01]|0[1-9])\.(0[1-9]|1[0-2])(?= ?ന്(?![\u0d00-\u0d7f]))",
                r"\1/\2",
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
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:മണി))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|ശത|കി|ലക്ഷ|കോടി|രൂ|ഡിഗ്രി))"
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
        return super()._touch(first, second) or (first in set(".,:;)%+=") and is_letter(second))

    def _small(self, number: int) -> str:
        """Numbers under a thousand."""
        if number == 1:
            return "ഒന്ന്"
        hundreds, low = divmod(number, 100)
        if not hundreds:
            return super().count(number)
        # The table has "നാന്നൂറ്" for 400, which is a slip for "നാനൂറ്".
        said = "നാനൂറ്" if hundreds == 4 else super().count(hundreds * 100)
        if not low:
            return said
        head = "തൊള്ളായിരത്തി" if hundreds == 9 else said[:-1] + "്റി"
        glued = low < 11 or (hundreds < 9 and low in {20, 50, 60, 70, 80})
        return joined_on(head, self._small(low)) if glued else f"{head} {self._small(low)}"

    def _thousands(self, number: int) -> str:
        """The words for so many thousands. The table lacks the "ഇന" of "ഇരുപതിനായിരം" and has "അഞ്ചായിരം"."""
        said = "" if number == 1 else self._small(number)
        for end, new in (("മൂന്ന്", "മൂവ്"), ("ഞ്ച്", "യ്യ്"), ("പത്ത്", "പതിന്"), ("പത്", "പതിന്")):
            if said.endswith(end):
                said = said.removesuffix(end) + new
                break
        return said[:-1] + "ായിരം" if said else "ആയിരം"

    def count(self, number: int, _table: str = "") -> str:
        """Own words from a hundred up: the table writes "രണ്ടായിരത്തിഇരുപത്തിനാല്" in one, with some slips."""
        if number < 1000:
            return self._small(number)
        if number >= 10**7:
            crores, left = divmod(number, 10**7)
            return f"{self._one(crores)} കോടി" + (f" {self.count(left)}" if left else "")
        if number >= 10**5:
            lakhs, left = divmod(number, 10**5)
            said = f"{self._one(lakhs)} ലക്ഷം"
            return f"{said[:-1]}ത്തി {self.count(left)}" if left else said
        thousands, low = divmod(number, 1000)
        said = self._thousands(thousands)
        if not low:
            return said
        head, word = said[:-1] + "ത്തി", self._small(low)
        return joined_on(head, word) if low < 11 or low in {500, 600, 700, 800} else f"{head} {word}"

    def _one(self, number: int) -> str:
        return "ഒരു" if number == 1 else self.count(number)

    def _some(self, number: str, noun: str) -> str:
        return f"{self._one(int(number))} {noun}"

    def digits(self, text: str) -> str:
        return " ".join(self.count(int(sign)) for sign in text if sign.isdigit())

    def groups(self, text: str) -> str:
        parts = re.findall(r"\d+", text)
        if len(parts) == 1 and len(parts[0]) == 10:
            parts = [parts[0][:5], parts[0][5:]]
        return ", ".join(self.digits(part) for part in parts)

    def mixed(self, text: str, *, quarters: bool = True) -> str | None:
        """2.5 is "രണ്ടര", 5.25 "അഞ്ചേകാൽ", 3.75 "മൂന്നേമുക്കാൽ"; None when the number has no such word."""
        whole, _, part = text.replace(",", "").partition(".")
        number, part = int(whole), part.rstrip("0")
        if number > 99 or part not in {"5", "25", "75"} or (part != "5" and not quarters):
            return None
        if not number:
            return {"5": "അര", "25": "കാൽ", "75": "മുക്കാൽ"}[part]
        return self.count(number)[:-1] + {"5": "ര", "25": "േകാൽ", "75": "േമുക്കാൽ"}[part]

    def value(self, text: str, *, halves: bool = False, quarters: bool = False) -> str:
        if "." in text and halves and (said := self.mixed(text, quarters=quarters)):
            return said
        whole, _, part = re.sub("[, ]", "", text).removesuffix(".00").partition(".")
        said = self.digits(whole) if len(whole) > 12 or (len(whole) > 2 and whole[0] == "0") else self.count(int(whole))
        return said + (f" ദശാംശം {self.digits(part)}" if part else "")

    def english(self, number: int) -> str:
        small, tens = ENGLISH["small"], ENGLISH["tens"]
        if number < 20:
            return small[number]
        if number < 100:
            return tens[number // 10 - 2] + (f" {small[number % 10]}" if number % 10 else "")
        for size, name in ((1000, "തൗസൻഡ്"), (100, "ഹൺഡ്രഡ്")):
            if number >= size:
                left = f" {self.english(number % size)}" if number % size else ""
                return f"{self.english(number // size)} {name}{left}"
        raise ValueError(number)

    def model(self, digits: str) -> str:
        """The number of a model: "350" is "ത്രീ ഫിഫ്റ്റി", "737" "സെവൻ ത്രീ സെവൻ"."""
        number = int(digits)
        if digits[0] == "0" or (len(digits) == 3 and number % 10 and number % 100 > 9) or len(digits) > 4:
            return " ".join(self.english(int(digit)) for digit in digits)
        if number < 100 or number % 100 == 0 or number % 100 < 10 or 2000 <= number < 2010:
            return self.english(number)
        return f"{self.english(number // 100)} {self.english(number % 100)}"

    def _foreign(self, said: str, suf: str | None) -> str:
        """An English number word with an ending: "ത്രീയിൽ", "ടുവിൽ"."""
        if not suf:
            return said
        suf = modern(suf) if suf[0] in "യവ" else ending(suf)
        if suf[0] in "യവ" and said[-1] != "്":
            return said + suf
        return bend(said, suf)

    def _abroad(self, m: Match) -> str:
        return tail(f"പ്ലസ് {self.groups(m[1])}, {self.groups(m[2])}", m)

    def _date(self, m: Match) -> Said:
        day, name, year = int(m["d"]), int(m["mo"]), int(m["y"])
        if name > 12 and day < 13 and m["s"] == "/":
            day, name = name, day
        if not (0 < day < 32 and 0 < name < 13):
            return None
        if len(m["y"]) == 2:
            # "1.2.10" is a version, "15.8.24" and "05.08.24" are dates.
            sure = day > 12 or "0" in {m["d"][0], m["mo"][0]} or re.match("ന|ലെ", m["suf"] or "")
            if m["s"] == "." and not (DATED.search(before(m)) or (sure and not SECTIONS.search(before(m)))):
                return None
            year += 2000 if year < 50 else 1900
        return tail(f"{self.count(year)} {MONTHS[name - 1]} {self.count(day)}", m)

    def _named_date(self, m: Match) -> Said:
        year = f"{self.count(int(m['y']))} " if m["y"] else ""
        if not 0 < int(m["d"]) < 32:
            return None
        return tail(f"{year}{MONTHS[month(m['mon']) - 1]} {self.count(int(m['d']))}", m)

    def _days_between(self, m: Match) -> Said:
        first, name, last, name2 = (int(part) for part in m.groups())
        if not (0 < first < 32 and 0 < last < 32 and 0 < name < 13 and 0 < name2 < 13):
            return None
        if not re.search("ലീവ|അവധി|തീയതി|ക്യാമ്പ", before(m)[-30:]) and not (
            max(first, last) > 12 and "0" in {part[0] for part in m.groups()}
        ):
            return None
        return f"{MONTHS[name - 1]} {self.count(first)} മുതൽ {MONTHS[name2 - 1]} {self.count(last)}"

    def _verse(self, m: Match) -> Said:
        """A place in the Bible or the Quran: "യോഹന്നാൻ 3:16"."""
        if not VERSES.search(before(m)):
            return None
        last = ""
        if m["c"]:
            last = ", " + self.count(int(m["c"])) if m["to"][0] == "," else f" മുതൽ {self.count(int(m['c']))} വരെ"
        return f"{self.count(int(m['a']))}, {self.count(int(m['b']))}{last}"

    def _clock(self, hour: int, minute: int, *, halves: bool = False) -> str:
        if not minute:
            return self.count(hour or 12)
        if halves and hour < 13 and (said := self.mixed(f"{hour or 12}.{minute * 100 // 60}")) and minute % 15 == 0:
            return said
        return f"{self.count(hour)} {'പൂജ്യം ' * (minute < 10)}{self.count(minute)}"

    @staticmethod
    def _part_of_day(hour: int, half: str) -> str:
        hour = hour % 12 + 12 * (half[0] in "pP")
        return next(name for name, end in DAY if hour < end)

    def _times_between(self, m: Match) -> Said:
        """A stretch of time: "9:30-6:30", "10 am - 5 pm"."""
        first, last = (int(m["h"]), int(m["mi"] or 0)), (int(m["h2"]), int(m["mi2"] or 0))
        halves = (m["half"] or (m["half2"] and first[0] < last[0] and m["half2"]), m["half2"])
        after = rest(m)
        named = re.match(rf" ?{O_CLOCK}(?!ക്കൂ)", after)
        if max(first[0], last[0]) > (12 if any(halves) else 24):
            return None
        if not (named or any(halves)) and not (m["mi"] and m["mi2"] and (":" in m[0] or self._both_times(m))):
            return None
        said = [
            (f"{self._part_of_day(hour, half)} " if half and not (n == 0 and AFTER_PART.search(before(m))) else "")
            + self._clock(hour, minute, halves=bool(named))
            for n, ((hour, minute), half) in enumerate(zip((first, last), halves, strict=True))
        ]
        until = "" if re.match(r" ?വരെ", after) or named else " വരെ"
        return f"{said[0]} മുതൽ {said[1]}{until}"

    @staticmethod
    def _both_times(m: Match) -> bool:
        quarters = {m["mi"], m["mi2"]} <= {"00", "15", "30", "45"}
        return about_time(m, m["mi"]) or (quarters and not MEASURED.search(before(m)) and not NO_TIME.match(rest(m)))

    def _time(self, m: Match) -> Said:
        hour, minute, word, half = int(m["h"]), int(m["mi"] or 0), m["word"], m["half"]
        if hour > 24 or minute > 59 or (half and hour > 12):
            return None
        suf, after = m["suf"], rest(m)
        if not (word or half or m["dot"] == ":" or (m["mi"] and hour and about_time(m, m["mi"]))):
            return None
        lead = "" if not half or AFTER_PART.search(before(m)) else self._part_of_day(hour, half) + " "
        if word:
            said = "ഒരു" if hour == 1 and not minute else self._clock(hour, minute, halves=True)
            return f"{lead}{said} {bend(word.strip(), suf)}"
        if suf and re.match("യ?്?ക്ക", suf):
            return lead + bend(self._clock(hour, minute, halves=True), suf)
        ranged = re.match(rf"{TO}\d| ?വരെ| ?മുത", after) or re.search(rf"\d(?: ?[AaPp]\.?[Mm]\.?)?{TO}$", before(m))
        if not minute and (half or m["dot"] == ":") and not ranged:
            # "11 am ന്" is "പതിനൊന്ന് മണിക്ക്".
            said = f"{lead}{self._one(hour or 12)} മണി"
            return bend(said, suf) if suf else said
        return lead + tail(self._clock(hour, minute), m)

    def _sum(self, m: Match) -> str:
        return " ".join(SUM.get(part) or self.value(part) for part in re.findall(NUM + r"|[-+−–xX×*/÷=]", m[0]))

    def _between(self, first: str, last: str | None, unit: str, suf: str | None, **how: bool) -> str:
        """One number or two in front of a unit: "അഞ്ച് ശതമാനം", "അഞ്ച് മുതൽ പത്ത് ശതമാനം വരെ"."""
        said = self.value(first, **how)
        if not unit:
            said, unit = (self.value(first), self.value(last)) if last else ("", said)
            return f"{said} മുതൽ {bend(unit, suf)}{' വരെ' * (not suf)}" if last else bend(unit, suf)
        if not last:
            return f"{'ഒരു' if said == 'ഒന്ന്' else said} {bend(unit, suf)}"
        if suf:
            return f"{said} മുതൽ {self.value(last, **how)} വരെ {bend(unit, suf)}"
        return f"{said} മുതൽ {self.value(last, **how)} {unit} വരെ"

    def _until(self, said: str, m: Match) -> str:
        """No second "വരെ" when the text has one."""
        return said.removesuffix(" വരെ") if re.match(r" ?വരെ", rest(m)) else said

    def _price(self, m: Match) -> Said:
        name, scale = MONEY.get(m["cur"] or m["cur2"], "രൂപ"), SCALES.get(m["scale"] or "")
        first, last = m["a"], m["b"] or ""
        if m["cur"] and m["s1"] and SCALES[m["s1"]] != scale:
            low = self._between(first, None, SCALES[m["s1"]], None, halves=True)
            return f"{low} മുതൽ {self._between(last, None, f'{scale or ""} {name}'.strip(), None, halves=True)} വരെ"
        first, last, scale = in_thousands(first.removesuffix(".00"), last.removesuffix(".00"), scale)
        per = f"{PER[m['per']]} " if m["per"] else ""
        whole, _, paise = first.partition(".")
        if not scale and not last and name == "രൂപ" and len(paise) == 2:
            rupees = f"{self._some(whole.replace(',', ''), name)} " if whole.strip("0,") else ""
            return f"{per}{rupees}{self._some(paise, bend('പൈസ', m['suf']))}"
        named = re.match(r" ?(?:രൂപ|ഡോളർ|ഡോളര്|രൂ\.|റിയാ|ദിർഹ)", rest(m))
        unit = f"{scale} {name}" if scale else name
        if named and not m["suf"]:
            unit = scale or ""
        said = self._between(first, last, unit, m["suf"], halves=bool(scale), quarters=bool(scale))
        return self._until(per + re.sub("  +", " ", said).strip(), m)

    def _slash(self, m: Match) -> str:
        """3/4: a part, a day and month, marks out of, wickets, or just two numbers."""
        first, last = int(m["a"]), int(m["b"])
        ahead_of, after = before(m)[-40:], rest(m)[:30]
        near = ahead_of + "|" + after
        one, two = self.count(first), self.count(last)
        if 1900 <= first < 2100 and last in {(first + 1) % 100, first + 1}:
            return tail(f"{one} {two}", m)
        dated = DATED.search(ahead_of)
        is_date = 0 < first < 32 and 0 < last < 13 and not (MEASURE.match(after) or NO_DAY.match(after))
        if first < 13 and 1950 < last < 2100 and first and not LEGAL.search(near):
            return tail(f"{two} {MONTHS[first - 1]}", m)
        if is_date and (dated or DAY_AFTER.match(after)):
            return tail(f"{MONTHS[last - 1]} {one}", m)
        part = PARTS.get((first, last))
        if part and not m["suf"] and (last < 5 or MEASURE.match(after)):
            return part
        if last <= 10 and first > 20 and CRICKET.search(near):
            return (
                f"{'എല്ലാ' if last == 10 else self._one(last)} {'വിക്കറ്റിനും' if last == 10 else 'വിക്കറ്റിന്'} {tail(one, m)}"
            )
        if first <= last and (MARKS.search(near) or last in {50, 100}):
            return f"{bend(two, 'ൽ')} {tail(one, m)}"
        if PRESSURE.search(near):
            return tail(f"{one} ബൈ {two}", m)
        written = "0" in {m["a"][0], m["b"][0]} or (
            first > 12 and last not in {5, 9, 10} and not LEGAL.search(ahead_of)
        )
        if is_date and (written or re.match("ന[്ു]?$|നാണ|ലെ$", m["suf"] or "")):
            return tail(f"{MONTHS[last - 1]} {one}", m)
        legal = last > 1900 or first > 100 or LEGAL.search(ahead_of)
        return tail(f"{one} {'ബാർ' if legal else 'ബൈ'} {two}", m)

    def _rate(self, m: Match) -> str:
        first, unit = RATES[m["u"]]
        return self._until(f"{first} {self._between(m['a'], m['b'], unit, m['suf'])}", m)

    def _unit(self, m: Match) -> Said:
        short, name = m["u"], UNITS[m["u"]]
        first, last = m["a"], m["b"]
        if short in {"L", "V", "W", "g", "m", "l"} and re.match(r"[-.&]\w", rest(m)):
            return None
        # A quotation mark that closes one before it is no inch.
        line = m.string[max(0, m.start() - 300) : m.start()].rpartition("\n")[2]
        if m["u"] in {'"', "”"} and ("“" in line or quoted(line)):
            return None
        if short == "സെ." and first.isdigit() and re.match(rf" ?[{D}]{{1,3}}\.", rest(m)):
            return None
        if name == "എണ്ണം" and not last:
            return "ഒരെണ്ണം" if first == "1" else bend(self.value(first), name)
        per = f"{PER[m['per']]} " if m["per"] else ""
        said = self._between(first, last, name, m["suf"], halves=bool(HALVES.match(name)), quarters=False)
        minus = m["minus"] or ""
        if minus:
            minus = "മൈനസ് " if name.startswith("ഡിഗ്രി") or name == "ശതമാനം" else f"{minus} "
        stop = "." if short.endswith(".") and not m["suf"] and not rest(m).strip() else ""
        return self._until(f"{minus}{per}{said}", m) + stop

    def _scaled(self, m: Match) -> Said:
        first, last, scale = in_thousands(m["a"], m["b"], SCALES[m["scale"]])
        said = self._between(first, last, scale, m["suf"], halves=True, quarters=True)
        said = (f"{PER[m['per']]} " if m["per"] else "") + re.sub(" +", " ", said).strip()
        if m["b"] and not m["suf"]:
            # "2-3 ലക്ഷം രൂപ": the "വരെ" comes behind the noun.
            if noun := re.match(rf" ?(രൂപ|പേർ|ഡോളർ){END}(?! ?വരെ)", rest(m)):
                return f"{said.removesuffix(' വരെ')} {noun[1]} വരെ", m.end() + noun.end()
            return self._until(said, m)
        return said

    def _lettered(self, m: Match) -> Said:
        letters, digits = m["l"] or m["l2"], m["n"]
        if letters[0] > "z":
            # "എ350" and "ഡി4" are names, "ജനുവരി5" and "രൂ500" are not.
            if m["h"] or letters not in {
                "എ",
                "ബി",
                "സി",
                "ഡി",
                "ഇ",
                "എഫ്",
                "ജി",
                "എച്ച്",
                "ഐ",
                "കെ",
                "എം",
                "എൻ",
                "പി",
                "ആർ",
                "എസ്",
                "ടി",
                "വി",
                "എക്സ്",
                "ക്യു",
            }:
                return None
        elif re.match("(?i)(?:rs|no|ph|mob|pin|rm|page|class|inr)$", letters) or (
            len(digits) == 4 and int(digits) in range(1900, 2100)
        ):
            return None
        return f"{letters} {self._foreign(self.model(digits), m['suf'])}"

    def _english_ordinal(self, m: Match) -> Said:
        said = self.count(int(m[1]))
        # A day of every month: "EMI 5th ന്".
        near = m.string[max(0, m.start() - 200) : m.start()]
        is_day = int(m[1]) < 32 and re.search("തീയതി|തിയ്?യതി|മാസ|(?i:emi|date)", near)
        if is_day and (m[3] or re.match(spelled(" (?:മുതൽ|വരെ|ആയി)"), rest(m))):
            return bend(f"{bend(said, 'ാം')} തീയതി", m[3])
        if m[3]:
            return bend(said, m[3])
        if re.search(rf"(?:{MONTH_NAMES})\u200d? ?$", before(m)) or re.match(rf" ?(?:{MONTH_NAMES})", rest(m)):
            return said
        return bend(said, "ാം")

    def _spread(self, m: Match) -> Said:
        first, last, suf, after = m["a"], m["b"], m["suf"], rest(m)
        low, high = float(first.replace(",", "")), float(last.replace(",", ""))
        one, two = self.value(first), self.value(last)
        is_year = re.fullmatch(r"(?:1[1-9]|20)\d\d", first)
        if is_year and len(last) == 2 and int(last) == (low + 1) % 100:
            return bend(f"{one} {two}", suf)
        if high == low + 1 and re.match(r"[12]\d$", first) and SCHOOL_YEAR.match(after):
            return bend(f"{one} {two}", suf)
        years = is_year and (len(last) == 2 or re.fullmatch(r"(?:1[1-9]|20)\d\d", last))
        named = "മുത" in m[0] or "to" in m[0]
        near, top = before(m)[-60:] + "|" + after[:45], max(low, high)
        if not years and not named:
            goals = (top < 20 and GOALS.search(near)) or (top < 31 and SETS.search(near))
            goals = goals and "." not in first + last and not (HALVES.match(after) or COUNTED.match(after))
            if goals or low >= high:
                return bend(f"{one}-{two}", suf)
        if suf:
            return f"{one} മുതൽ {bend(two, suf)}" if named else bend(f"{one}-{two}", suf)
        until = "" if re.match(r" ?വരെ", after) else " വരെ"
        if years and re.match(" ?കാല(?:ത്ത|ഘട്ട|യള)", after):
            until = " വരെയുള്ള"
        # "ഒരു 17-18 വയസ്സ്" is about so many.
        if not named and low + 1 == high < 100 and "." not in first + last and re.search("(?<![ം-ൿ])ഒരു $", before(m)):
            return f"{one} {two}"
        hours = AFTER_PART.search(before(m)) and not COUNTED.match(after)
        if not (named or hours) and low + 1 == high <= 10 and first.isdigit() and last.isdigit() and until:
            return f"{one[:-1]}ോ {two[:-1]}ോ" if COUNTED.match(after) else f"{one}, {two}"
        how = {"halves": bool(HALVES.match(after)), "quarters": bool(QUARTERS.match(after))}
        one, two = self.value(first, **how), self.value(last, **how)
        if named and "to" not in m[0] and until:
            return f"{one} മുതൽ {two}"
        if until and (unit := re.match(rf" ?({UNIT_WORDS}){END}", after)):
            return f"{one} മുതൽ {two} {unit[1]} വരെ", m.end() + unit.end()
        return f"{one} മുതൽ {two}{until}"

    def _minus(self, m: Match) -> str:
        cold = re.search(r"(?:താപനില|=|പൂജ്യ|temp)\D{0,12}$", before(m))
        cold = cold or re.match(" ?(?:ഡിഗ്രി|ശതമാനം|മുതൽ -)", rest(m)) or re.search(r"-\d+ മുതൽ $", before(m))
        return ("മൈനസ് " if cold else f"{m[0][0]} ") + self._number(m)

    def _number(self, m: Match) -> str:
        number, suf, after, ahead_of = m["a"], m["suf"], rest(m), before(m)
        if number.isdigit() and (
            (number in {"112", "911", "999"} and CALLED.match(after))
            or (len(number) >= 4 and (CODES.search(ahead_of) or (len(number) == 4 and CALLED.match(after))))
            or (len(number) > 4 and NUMBERED.search(ahead_of))
            or (len(number) >= 8 and not number.endswith("000"))
            or (len(number) > 2 and number[0] == "0")
        ):
            return tail(self.groups(number), m)
        alone = re.match(" മുഴുവ", after) and re.search(rf"[{D}] $", ahead_of)
        alone = alone or suf or not re.match(rf" ?[{D}]", after) or NO_NOUN.match(after) or LABEL.search(ahead_of)
        if number == "1" and not alone:
            return "ഒരു"
        if number.isdigit() and suf and suf[0] in "യവ" and int(number) < 100 and not suf.startswith(("വും", "യ്ക്ക")):
            english = self.english(int(number))
            if english[-1] == {"യ": "ീ", "വ": "ു"}[suf[0]] or (suf[0], english[-1]) == ("യ", "ി"):
                return self._foreign(english, suf)
        said = self.value(number, halves=bool(HALVES.match(after)), quarters=bool(QUARTERS.match(after)))
        if not suf and number.isdigit() and self._is_english(ahead_of, after) and int(number) < 10000:
            return self.model(number)
        return tail(said, m)

    @staticmethod
    def _is_english(ahead_of: str, after: str) -> bool:
        """Whether a number stands in the middle of an English sentence."""
        return bool(
            re.search(r"(?<![A-Za-z])(?!Rs|No|NH|SH)[A-Za-z]{2,},? $", ahead_of)
            and re.match(r" [a-z]{3,}(?![A-Za-z])", after)
        )

    def _short(self, m: Match) -> Said:
        short, after = m[0], rest(m)
        # The first letters of a name: "ഫാ. ജോ." is none, but "ഡെ. ആ." is.
        if short in {"സെ.", "ഗവ.", "പേ."} and re.match(rf" ?[{D}]{{1,3}}\.", after):
            return None
        # Before Christ or two letters of a name.
        if SHORTS[short][-2:] in {"ഡി", "സി", " ഇ"} and not (
            re.match(rf" ?(?:\d|[{D}]+ാം |[{D}]+ (?:നൂറ്റാ|ശതക))", after) or re.search(r"(?:\d|നൂറ്റാണ്ട്) ?$", before(m))
        ):
            return None
        last = not after.strip() or after.startswith("\n")
        return SHORTS[short] + ("." if last and short.endswith(".") else "")

    def _lens(self, m: re.Match[str]) -> Said:
        """The power of glasses, with its sign before or after it."""
        if not EYES.search(before(m)):
            return None
        return ("പ്ലസ് " if "+" in (m[1], m[4]) else "മൈനസ് ") + self.value(m[2] or m[3])
