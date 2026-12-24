"""Telugu: endings grow onto the number word, and hundreds and thousands bend in front of a noun."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer.rules import ahead
from mimvox_normalizer.steps import Steps, is_letter
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from collections.abc import Callable, Iterable

    from mimvox_normalizer.steps import Said, Step

    Match = re.Match[str]

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
# The words of units, money and scales as pairs: for one and for many.
UNITS, RATES, PER, SCALES, MONEY = (DATA[name] for name in ("units", "rates", "per", "scales", "money"))
SHORTS, BEFORE, SHORT_MONTHS, PERSONS = (DATA[name] for name in ("shorts", "before_number", "months", "persons"))
# Latin names of units that are read without a number too, as they are no words.
ALONE = {n for n in UNITS if len(n) > 2 and n.isascii()} - {"min", "day", "sec", "cal", "lit"}
MONTHS = json.loads((Path(__file__).parent / "cldr.json").read_text("utf-8"))["months"]


def either(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


# Letters of the script, and the joiner inside words.
D = r"\u0c00-\u0c65\u0c70-\u0c7f\u200c\u200d"
W = rf"A-Za-z0-9{D}"
START, END = rf"(?<![{W}])", rf"(?![{W}])"
FREE = rf"(?<![{W}.])"
NB, NE = r"(?<!\d)(?<!\d[.,:/])", r"(?!\d|[.,:/]\d)"
NUM = r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)|\d+)(?:\.\d+)?"
TO = r" ?(?:-|–|—|−|~|to) ?"

# Case endings behind a number, joined to it, after a hyphen or after a space.
_CASE = (
    r"లో(?:ని|నే|నూ|నైనా|కి|నుంచి)?|కి|కు|కే|కూ|కిపైగా|కుపైగా|న|నే|ని|ను|నీ|నూ|తో(?:నే|పాటు|నూ)?|గా(?:నే|నూ)?|పై"
    r"|ల(?:కు|కి|కే|ను|ని|లో|తో|పై|కుపైగా|కుపైబడి|లోనే|లోని)?|ల్లో(?:ని|నే)?|లు"
)
SUF = rf"(?:[ -]?(?P<suf>{_CASE}){END})?"
# In front of the full stop and the endings of a unit: "కి.మీ.లకు".
TAIL = rf"(?: ?(?P<suf>{_CASE}){END})?"

MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?"
    r"|Nov(?:ember)?|Dec(?:ember)?)\b\.?"
)
NAMED = (
    r"(?:జనవరి|ఫిబ్రవరి|మార్చి|మార్చ్|ఏప్రిల్|ఏప్రెల్|మే|జూన్|జూలై|జులై|ఆగస్టు|ఆగస్ట్|ఆగష్టు|సెప్టెంబరు?|సెప్టెంబర్|అక్టోబరు?|అక్టోబర్"
    r"|నవంబరు?|నవంబర్|డిసెంబరు?|డిసెంబర్)"
)
UNIT = rf"(?:{either(UNITS)})(?![A-Za-z\d²³])"
PERS = rf"(?: ?/ ?(?P<per>{either(PER)}){END})?"
# One letter counts as thousands or millions only right after the number: "block 6 B".
SCALE = (
    rf"(?:(?P<scale>[kKLMB](?![A-Za-z\d])|(?: ?(?:{either(s for s in SCALES if len(s) > 1)})(?![A-Za-z\d]))"
    rf"(?=$|[^{D}]|(?:{_CASE}){END}|పైగా|చొప్పున|రూపాయ|మంది)))"
)
SIGNED = rf"(?:(?<![{W}])(?P<cur>{either(set(MONEY) - {'/-'})}) ?)"
SPAN = rf"(?P<a>{NUM})(?:{TO}(?P<b>{NUM}))?"
AFTER_NUMBER = rf"(?:(?<=[.㎡])|(?![{D}])|(?=(?:{_CASE}){END}))"

HALVES = re.compile(
    r" ?(?:గంట|లక్ష|కోట|కోట్|వేలు|వేల|ఏళ్|ఏండ్|సంవత్సర|నెల|రోజు|కిలో(?!వా)|కేజీ|లీటర|ఎకర|అడుగ|కప్పు|రెట్లు|రెట్ల|టన్ను|క్వింటా"
    r"|తులా|నిమిష|మైళ్|చెంచా|స్పూన|టీ ?స్పూన|టేబుల్|ఇంచ|అంగుళ)"
)
PARTS = {
    (1, 2): "అర", (1, 4): "పావు", (3, 4): "ముప్పావు", (1, 3): "మూడింట ఒక", (2, 3): "మూడింట రెండు",
    (1, 5): "ఐదింట ఒక", (2, 5): "ఐదింట రెండు", (3, 5): "ఐదింట మూడు", (4, 5): "ఐదింట నాలుగు",
}  # fmt: skip
VULGAR = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3), "1/2": (1, 2), "1/4": (1, 4), "3/4": (3, 4)}

DAY = [("తెల్లవారుజామున", 5), ("ఉదయం", 12), ("మధ్యాహ్నం", 16), ("సాయంత్రం", 19), ("రాత్రి", 24)]
AFTER_PART = re.compile(
    r"(?:ఉదయం|ఉదయ|పొద్దున్నే?|పొద్దున|తెల్లవారుజామున|తెల్లవారుజాము|వేకువజామున|మధ్యాహ్నం|సాయంత్రం|సాయంకాలం|రాత్రి|అర్ధరాత్రి"
    r"|ఉ\.|సా\.|మ\.|రా\.|తె\.)(?: (?:సరిగ్గా|సుమారు|దాదాపు|గం\.|సమయం))? ?$"
)
ABOUT_TIME = re.compile(r"గంట|గం\.|సమయ|ఉదయ|మధ్యాహ్న|సాయంత్ర|రాత్రి|టైమ్|టైం|షో|పొద్దున")
AT_TIME = re.compile(
    r" ?(?:కల్లా|కి$|కు$|కే$|కి |కు |కే |నుంచి|నుండి|వరకు|లోపు|లోగా|తర్వాత|తరువాత|దాటాక|దాటిన|ప్రాంతంలో|సమయ|అయ్యింది|అయింది|అవుతుంది"
    r"|బస్|ట్రైన్|రైలు|ఫ్లైట్|షో|మీటింగ్|బండి)"
)
PRICED = re.compile(
    r"(?i)ధర|రేటు|రేటింగ్|శాతం|%|(?<![\u0c00-\u0c7f])రూ|₹|డాలర|(?<!అ)పాయింట|తీవ్రత|సగటు|జీపీఏ|gpa|వడ్డీ|స్కోర|స్కేల|కిలో|ఓవర|లక్ష|కోట్|వెర్షన్|విలువ|సూచీ|వృద్ధి|ఉష్ణోగ్రత"
    r"|\$|మార్క|పీహెచ్|version|బరువు|ఎత్తు|గీత|అధ్యాయం"
)
NO_TIME = re.compile(
    r" ?(?:శాతం|%|రూ|₹|డాలర|కిలో|కోట|కోట్|లక్ష|వేల|పాయింట|మిలియ|బిలియ|ఇంచ|అంగుళ|అడుగ|మీటర|కి\.|సెం|లీటర|గ్రా|రేటింగ్|తీవ్రత|ఎకర|డిగ్రీ|°)"
)
CODES = re.compile(
    r"(?i)(?:\botp|ఓటీపీ|\bpin(?: ?code)?|పిన్ ?కోడ్|పిన్(?: (?:నంబర్|నెంబర్|నెం\.?))?"
    r"|పాస్ ?వర్డ్|password|passcode|పాస్‌?కోడ్|అకౌంట్ (?:నంబర్|నెంబర్|నెం\.?)"
    r"|ఖాతా (?:నంబర్|నెంబర్|సంఖ్య|నెం\.?)|a/c(?: no\.?)?|ఆధార్(?: కార్డు?)?(?: (?:నంబర్|నెంబర్|సంఖ్య|నెం\.?))|pnr|పీఎన్‌?ఆర్|కోడ్|\bcode"
    r"|(?:రైలు|ట్రైన్) (?:నంబర్|నెంబర్|నెం\.?)|హెల్ప్ ?‌?లైన్(?: (?:నంబర్|నెంబర్|నెం\.?))?|టోల్ ?‌?ఫ్రీ(?: (?:నంబర్|నెంబర్|నెం\.?))?"
    r"|(?:meeting |మీటింగ్ )?(?:\bid|ఐడీ|ఐడి)|\butr|(?:order|ticket|tracking|ref)(?: no\.?| number| id)?"
    r"|(?:ఆర్డర్|టికెట్|టోకెన్|కస్టమర్|ఫిర్యాదు|రసీదు|బుకింగ్|ట్రాకింగ్|రిఫరెన్స్|మీటర్|కన్స్యూమర్|హాల్ టికెట్)"
    r" (?:నంబర్|నెంబర్|నెంబరు|సంఖ్య|నెం\.?|నం\.?|ఐడీ|ఐడి)"
    r"|(?:ఫోన్|మొబైల్|సెల్|వాట్సాప్|కాంటాక్ట్|సంప్రదించండి)(?: ?(?:నంబర్|నెంబర్|నెంబరు|నెం\.?|నం\.?))?)[ :.#=\-]*(?:is )?$"
)
CALLED = re.compile(r" ?(?:నంబర్‌?కు |నెంబర్‌?కు |నంబరుకు |నెంబరుకు )?(?:వెంటనే )?(?:కాల్|ఫోన్|డయల్|టోల్|హెల్ప్)")
VERSES = re.compile(
    r"(?:యోహాను?|జాన్|మత్తయి|మార్కు?|లూకా|అపొస్తలుల కార్యములు|అపొ\. ?కా\.|రోమా|రోమీయులకు|కొరిం(?:థీయులకు)?|గలతీ|గలతీయులకు|ఎఫెసీ"
    r"|ఎఫెసీయులకు|ఫిలిప్పీ|ఫిలిప్పీయులకు|కొలొస్సయులకు|థెస్స(?:లొనీకయులకు)?|తిమోతికి|తిమోతి|తీతుకు|హెబ్రీ|హెబ్రీయులకు|యాకోబు|పేతురు|ప్రకటన"
    r"|ఆదికాండము?|నిర్గమకాండము?|లేవీయకాండము?|సంఖ్యాకాండము?|ద్వితీయోపదేశకాండము?|యెహోషువ|న్యాయాధిపతులు|సమూయేలు|రాజులు|యోబు|కీర్తనలు?|కీర్త"
    r"|సామెతలు?|ప్రసంగి|యెషయా|యిర్మీయా|యెహెజ్కేలు|దానియేలు|మీకా|జెకర్యా|మలాకీ|భగవద్గీత|గీత|ఖురాన్|ఖుర్['’‘]? ?ఆన్|సూరా|అధ్యాయం)[ .,(]*$"
)
GOALS = re.compile(r"గోల్|తేడాతో|ఆధిక్యం|విజయం|గెలి|గెలుచ|ఓడ|ఓటమి|డ్రా|స్కోర|సిరీస్|మ్యాచ్|సెట్|టెన్నిస్|బ్యాడ్మింటన్")
CRICKET = re.compile(r"పరుగు|ఓవర్|వికెట్|ఇన్నింగ్స్|స్కోర|బ్యాటింగ్|క్రికెట్|\bover|score", re.IGNORECASE)
MARKS = re.compile(r"మార్కు|రేటింగ్|స్కోర్|పరీక్ష|\bmarks|\brating|\bscore|సీట్లు|స్థానాల", re.IGNORECASE)
DATED = re.compile(r"(?i)(?:చివరి ?సారి|గడువు|తేదీ|తేది|తే\.దీ|తే\.ది|తే\.|తారీఖు|తా\.|\bdate|\bdt\.?)[ :,.(\-]*$")
COLD = re.compile(r"(?:ఉష్ణోగ్రత|టెంపరేచర్|=|విలువ|సున్నా)[^\d.!?]{0,12}$")
BLOOD = re.compile(r"రక్త|బ్లడ్|గ్రూప|blood", re.IGNORECASE)
EYES = re.compile("కళ్ల|కళ్ళ|కంటి|కన్ను|లెన్స్|పవర్|సైట్")
# After these a number is a name: "పార్ట్ 1 వీడియో" is no "ఒక వీడియో".
LABEL = re.compile(
    rf"(?:పార్ట్|భాగం|గ్రూప్|గ్రూపు|ఫేజ్|దశ|పేపర్|యూనిట్|సెక్షన్|ఆర్టికల్|రూమ్|గది|గేట్|ప్లాట్‌?ఫా[ంమ]్?|నంబర్|నెంబర్|నంబరు|నెంబరు"
    rf"|నెం\.?|నం\.|చాప్టర్|పేజీ|లెవల్|లెవెల్|టాప్|సీజన్|అధ్యాయం|పాఠం|ఛాప్టర్|గ్రేడ్|కేటగిరీ|ప్రశ్న|ఆప్షన్|వార్డు|టైప్|ఎపిసోడ్|జోన్|డివిజన్|బ్లాక్|స్టెప్|క్లాస్|తరగతి"
    rf"|సెక్టార్|వెర్షన్|{NAMED}|[A-Za-z])[ :#–-]*$"
)
ONE_OF = re.compile(rf" ?(?:{'|'.join(DATA['one_of'])})")
NAMED_WORD = re.compile(rf"[{D}]{{2,}} ?$")
ENDED = re.compile(
    r"(?:కు|కి|లో|తో|గా|ను|ని|నుంచి|నుండి|వరకు|మరియు|లేదా|కేవలం|కనీసం|మొత్తం|మరో|ఇంకా|కూడా|ప్రతి|ప్రతీ|సుమారు|దాదాపు|మాత్రమే|పై|ఈ|ఆ)[,.]? ?$"
)
FILM = r"(?:అనే |మూవీ|సినిమా(?!ల|లు)|చిత్రం|చిత్రాని|చిత్రంలో|టీజర్|ట్రైలర్|సీక్వెల్)"
# Names whose number is said in English: "గ్రూప్ వన్".
NAMES = "|".join(
    rf"(?<=(?<![A-Za-z{D}]){name})"
    for name in (
        "గ్రూప్",
        "పార్ట్",
        "ఫేజ్",
        "సీజన్",
        "టాప్",
        "ఎఫ్",
        "ఐఫోన్",
        "గెలాక్సీ",
        "ఆండ్రాయిడ్",
        "విండోస్",
        "బాస్",
        "బిగ్బాస్",
        "బిగ్‌బాస్",
        "అన్ లాక్",
        "అన్‌లాక్",
        "అన్లాక్",
        "చంద్రయాన్",
        "కార్తికేయ",
        "పుష్ప",
        "ఇండియన్",
        "భారతీయుడు",
        "బాహుబలి",
        "పిక్సెల్",
        "ఫోన్ ఐ",
        "నోట్",
        "ఐడల్",
        "టైప్",
        "RC",
        "NTR",
        "NBK",
    )
)
LETTERS = "ఏ|బీ|బి|సీ|సి|డీ|డి|ఎఫ్|జీ|జి|హెచ్|ఐ|జే|కే|ఎల్|ఎం|ఎన్|ఓ|పీ|పి|క్యూ|ఆర్|ఎస్|టీ|టి|యూ|వీ|వి|ఎక్స్|వై|జెడ్"
LATIN_BEFORE, LATIN_AFTER = re.compile(r"[A-Za-z][.)'’]?[ -]$"), re.compile(r"[ -][A-Za-z]")
POST = re.compile(rf" ?(?:{either(DATA['postpositions'])}|{NAMED}){END}")
VERB = re.compile(
    rf" ?(?:(?:{'|'.join(DATA['verbs'])})|(?:{'|'.join(DATA['adverbs'])}|ఇంటూ|(?:ఫోన్|గూగుల్) ?\u200c?పే|యూపీఐ|పేటీఎం){END}"
    # The endings of verbs, on words that are long enough: "చెప్పాడు", "వచ్చాయి", "సంపాదించవచ్చు".
    rf"|(?!రూపాయి|అమ్మాయి|అబ్బాయి|వెండి|తిండి|[{D}]*గ్రాము|కుర్రాడు|[{D}]+గారు)[{D}]{{2,}}"
    rf"(?:ాడు|ాను|ాము|ింది|ిందా|ాయి|ారు|ారా|ాలి|ుంది|ుందా|తాం|చ్చాం|న్నాం|శాం|ండి|కుండా|లేదు|చ్చు|స్తే|ితే){END}"
    rf"|[{D}]+(?:ించ[{D}]*|తున్నా?){END}|(?!పై|శాతం)[{D}]{{2,}}(?<!లు)(?<!పై)(?<!మంది)గా{END})"
)
# Behind money and measures these words are no noun that the amount belongs to: "రూపాయలు బ్యాంకులో".
APART = re.compile(rf" ?(?:[A-Za-z]|(?:రూ|Rs){END}|(?!{DATA['owned']})[{D}]+(?:లో|కి|కు|నుంచి|నుండి){END})")
NOUN = re.compile(rf" ?[A-Za-z{D}]")
COUNTED = re.compile(r" ?(?:మంది|రూపాయ|రూ|డాలర|కోట|కోట్|లక్ష|కేసు|ఓట|సీట|ఎకర|కిలో|మీటర|అడుగ|గజా|లీటర|పోస్టు|ఇళ్|ఇండ్|పరుగు|గ్రామ[ాు])")
BEASTS = re.compile(r"పిల్లి|కుక్క|ఆవు|గేదె|మేక|గొర్రె|పులి|సింహ|పంది|కోడి|ఎలుక|కోతి|ఏనుగు|కుందే|చిరుత|పాము|పక్షి|పావుర|గాడిద|గుర్ర|జింక")
ADJECTIVE = r"(?:(?:చిన్న|ఆడ|మగ|కొత్త|యువ|భారత|భారతీయ|మహిళా|సీనియర్|మంచి|స్థానిక|విదేశీ|తెలుగు|పెద్ద|ప్రభుత్వ|స్టార్|టీడీపీ|వైసీపీ|బీజేపీ) )?"
SUM = {
    "+": "ప్లస్", "-": "మైనస్", "−": "మైనస్", "–": "మైనస్", "x": "ఇంటూ", "X": "ఇంటూ", "×": "ఇంటూ", "*": "ఇంటూ",
    "/": "బై", "÷": "బై", "=": "ఈక్వల్ టు",
}  # fmt: skip
KINGS = r"ఎలిజబెత్|చార్లెస్|లూయీ|లూయి|జార్జ్|హెన్రీ|జాన్ పాల్|ఎడ్వర్డ్|ఫిలిప్|నెపోలియన్|విలియం|విలియమ్|పులకేశి|రాజరాజ"
ROMAN = r"(X{0,3}(?:IX|IV|V?I{0,3}))"
PLACED = r"తేదీ|తేది|తరగతి|సారి|రోజు|స్థాన|ర్యాంక|శతాబ్ద|వార్షిక|వార్డు|డివిజన|సినిమా|అంతస్|ఓవర్|నెల|మ్యాచ్|పేజీ"


def rest(m: Match) -> str:
    return m.string[m.end() : m.end() + 60]


def before(m: Match) -> str:
    return ahead(m.string, m.start())


def always(said: str) -> Callable[[Match], Said]:
    return lambda _m: said


def bent(said: str) -> str:
    """The form in front of a noun or a case ending: "రెండు వేలు", "రెండు వేల రూపాయలు"."""
    return said[:-1] if said.endswith("లు") else said


def with_ending(said: str, suf: str | None) -> str:
    """Words with a case ending: పది + కు is "పదికి", వేలు + ని "వేలను", శాతం + కి "శాతానికి"."""
    if not suf or suf.startswith("గా"):
        return said + (suf or "")
    said = bent(said)
    if suf[0] == "ల" and suf[:2] != "లో":
        return said.removesuffix("ల") + suf.replace("ల్లో", "లలో", 1)
    if said.endswith("ం") and suf[0] in "కన" and suf != "నూ":
        stem = said[:-1] + "ా"
        if suf[0] == "క":
            return stem + "ని" + ("కి" if suf[1] == "ు" else suf[:2]) + suf[2:]
        return stem + ("న్ని" if suf in {"ని", "ను"} else suf)
    # "ఇ" and "ఐ" want "కి" and "ని", the other vowels "కు" and "ను".
    soft = said[-1] in "ిీైే"
    if soft and suf.startswith("కు"):
        suf = "కి" + suf[2:]
    elif soft and suf == "ను":
        suf = "ని"
    elif not soft and suf == "ని":
        suf = "ను"
    elif said.endswith("ల") and suf.startswith("కి"):
        suf = "కు" + suf[2:]
    joint = "\u200c" if said.endswith("్") else ""
    return said + joint + suf


def before_word(said: str, after: str, *, name: bool = False) -> str:
    """A number as the word after it wants it: "ఒక రోజు", "ఇరవై ఒక్క రోజులు", "రెండు వేల మంది", "ఒకటి నుంచి"."""
    if not NOUN.match(after) or (VERB.match(after) and not POST.match(after)):
        return said
    said = bent(said)
    if name or POST.match(after) or not said.endswith("ఒకటి") or "పాయింట్" in said:
        return said
    return "ఒక" if said == "ఒకటి" else said.removesuffix("ఒకటి") + "ఒక్క"


def amount(name: str, after: str) -> str:
    """The word of money or a measure: plain when it stands for itself, bent when the noun after it owns it."""
    return name if APART.match(after) and not POST.match(after) else before_word(name, after)


def is_year(number: str) -> bool:
    return re.fullmatch(r"(?:1[1-9]|20)\d\d", number) is not None


def month(name: str) -> str:
    return MONTHS[SHORT_MONTHS[name.lower()[:3]] - 1]


def about_time(m: Match) -> bool:
    """Whether "7.05" is a time by the words around it."""
    return ABOUT_TIME.search(before(m)[-40:] + rest(m)[:15]) is not None and not NO_TIME.match(rest(m))


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:ఉదయం|మధ్యాహ్నం|సాయంత్రం|రాత్రి)[^\\s\\d]*"
TO_WORD, HOURLY = "నుంచి|నుండి", "బస్సు|రైలు|ట్రైన్|ఫ్లైట్|విమానం"
WEEKDAYS = "సోమ|మంగళ|బుధ|గురు|శుక్ర|శని|ఆది"
MONTH_SHORTS = {
    "జన": "జనవరి",
    "ఫిబ్ర": "ఫిబ్రవరి",
    "మార్": "మార్చి",
    "ఏప్రి": "ఏప్రిల్",
    "ఆగ": "ఆగస్టు",
    "సెప్టెం": "సెప్టెంబర్",
    "సెప్టె": "సెప్టెంబర్",
    "అక్టో": "అక్టోబర్",
    "నవం": "నవంబర్",
    "డిసెం": "డిసెంబర్",
}


class Rules(Steps):
    signs = {0x0C66 + digit: str(digit) for digit in range(10)} | {0x2009: " "}

    def steps(self) -> Iterable[Step]:
        yield (
            r"(?<![^\s(:,])([+−–-])\s?(\d{1,2}\.\d\d?)(?![\d.])|(?<![\d.,/])(\d{1,2}\.\d\d?)([+−–-])(?!\s?\d|[A-Za-z\u0c00-\u0c7f])",
            self._lens,
        )
        site = r"(?<![\w@.-])[\w-]+(?:\.[\w-]+)*\.(?:com|in|org|net|gov|edu|io|co)\b(?:/\S*)?|(?<!\w)@\w+"
        yield site, lambda m: m[0]
        yield r"(?:doi: ?)?(?<![\d.])10\.\d{4,}/\S+", lambda m: m[0]
        yield rf"{NB}(?:1|(\d\d?)) ?(hrs?|mins?|days?|hours?|minutes?) ago\b", self._ago
        yield from self._phones()
        yield from self._dates()
        yield from self._times()
        yield from self._ordinals()
        yield from self._sums()
        yield from self._money()
        yield from self._people()
        yield from self._parts()
        yield from self._units()
        yield from self._labels()
        yield from self._counts()
        yield from self._shorts()

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w+])(?:\+|00)(\d{1,3})[ -]?((?:\d[ -]?){8,11}\d)(?!\d)",
            lambda m: f"ప్లస్ {self.groups(m[1])}, {self.groups(m[2])}",
        )
        yield (
            (
                r"(?<![\w.,-])(?:[6-9]\d{4}[ -]\d{5}|[6-9]\d{2}[ -]\d{3}[ -]\d{4}|[6-9]\d{3}[ -]\d{6}"
                r"|[6-9]\d{3}[ -]\d{3}[ -]\d{3}|[6-9]\d[ -]\d{4}[ -]\d{4}|[6-9]\d{9}"
                r"|\(?0\d{2,4}(?:\)[ -]?|[ -])\d{6,8}|1[89]00(?:[ -]?\d{2,4}){2,3}|0[6-9]\d{9}|\d{4}(?:[ -]\d{4}){2,3})"
                rf"(?!\d){SUF}"
            ),
            lambda m: with_ending(self.groups(m[0]), m["suf"]),
        )
        yield (
            rf"{START}([A-Z]{{2}})[ -]?(\d\d?)[ -]?([A-Z]{{1,3}})[ -]?(\d{{4}}){END}",
            lambda m: f"{m[1]} {self.count(int(m[2]))} {m[3]} {self.digits(m[4])}",
        )
        yield (
            r"(?<![\w*#])\*\d{1,4}(?:\*\d+)*#(?!\w)",
            lambda m: " ".join({"*": "స్టార్", "#": "హ్యాష్"}.get(sign) or self.digits(sign) for sign in m[0]),
        )
        yield (
            r"(?<![\w.,/-])\d{3,5}(?:[ -]\d{2,5}){1,4}(?![\w/-]|[.,]\d)",
            lambda m: self.groups(m[0]) if CODES.search(before(m)) else None,
        )
        yield r"(?:(?<=[A-Z]{2})\d{5,}|(?<=[Xx*]{2})\d{3,6})(?!\w|[.,]\d)", lambda m: self.digits(m[0])
        # "AP2026-11452", the number of a paper
        yield (
            rf"(?<![\w.,/-])((?:[A-Z]{{1,6}}[-/ ]?)?)((?:19|20)\d\d)[-/](\d{{3,}})(?![\w/-]|[.,]\d){SUF}",
            lambda m: (
                with_ending(f"{m[1].rstrip('-/ ')} {self.year(int(m[2]))}, {self.digits(m[3])}".strip(), m["suf"])
                if m[1] or (not is_year(m[3]) and (CODES.search(before(m)) or LABEL.search(before(m))))
                else None
            ),
        )
        # A postcode after the name of the town: "విజయవాడ - 520001".
        yield (
            rf"(?<=[{D}])( ?[-–] ?)(5\d\d ?\d{{3}})(?<!000)(?!\d|[.,]\d)",
            lambda m: (m[1] if " " in m[1] else " ") + self.digits(m[2]),
        )
        yield rf"(?:(?<=[{D}] )|(?<=[{D}], ))(5[0-3]\d{{4}})(?<!00)(?=$|[.,)\n])", lambda m: self.digits(m[1])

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
            rf"{START}(?P<mon>{MONTH}) (?P<d>\d\d?)(?:st|nd|rd|th)?(?![\d:.])(?:,? (?P<y>(?:19|20)\d\d)(?!\d))?{SUF}",
            self._named_date,
        )
        # "15/8న", "తేదీ 15/8"
        yield rf"{NB}(?P<d>\d\d?)[/.](?P<mo>\d\d?)(?![\d/]|[.,-]\d){SUF}", self._day_and_month

    def _times(self) -> Iterable[Step]:
        yield (
            rf"{NB}(?P<a>\d{{1,3}})(?:: ?|\.)(?P<b>\d{{1,3}})(?:{TO}(?P<c>\d{{1,3}}))?(?![\d:])",
            self._verse,
        )
        yield (
            rf"{NB}(\d\d?):([0-5]\d):([0-5]\d)(?![\d:.])",
            lambda m: (
                f"{self.hours(int(m[1]), clock=False)} {self.many(int(m[2]), 'నిమిషం', 'నిమిషాల')}"
                f" {self.many(int(m[3]), 'సెకను', 'సెకన్లు')}"
            ),
        )
        yield (
            rf"{NB}(\d\d?):([0-5]\d)\.(\d\d?)(?![\d:.]){SUF}",
            lambda m: (
                f"{self.many(int(m[1]), 'నిమిషం', 'నిమిషాల')} {self.value(f'{int(m[2])}.{m[3]}')} "
                + with_ending("సెకన్లు", m["suf"])
            ),
        )
        noon = r"(?: ?(?P<{}>[AaPp]\.?[Mm])(?:\.|(?![A-Za-z])))?"
        hour = r"గంట(?:లకు|లకి|లకే|లకూ|లలోపు|ల్లోపు|లలో|ల్లో|లను|లు|ల|కు|కి|కే)?|గం\.?(?: ?ల?(?:కు|కి)|ల|లు)?"
        yield (
            (
                rf"{NB}(?P<h>\d\d?)(?:[:.](?P<mi>[0-5]\d))?{noon.format('half')}{TO}"
                rf"(?P<h2>\d\d?)(?:[:.](?P<mi2>[0-5]\d))?{noon.format('half2')}(?![\d:]|\.\d)"
                rf"(?: ?(?P<word>{hour}){END})?{SUF}"
            ),
            self._times_between,
        )
        yield (
            rf"{NB}(\d\d?)[:.]([0-5]\d) ?(?:నిమిషా|ని\. ?)(లకు|లకి|ల|లు){END}",
            lambda m: f"{self.hours(int(m[1]))} {bent(self.count(int(m[2])))} నిమిషా{m[3]}",
        )
        yield (
            rf"{NB}(\d\d?) ?(?:గం\.?|గంటలు|గంటల|hrs?|h) ?(\d\d?) ?(?:ని\.?|నిమి\.?|mins?|m)(?![A-Za-z{D}])",
            lambda m: (
                f"{self.hours(int(m[1]), clock=False)} {before_word(self.count(int(m[2])), ' ని')}"
                f" {before_word('నిమిషాలు', rest(m))}"
            ),
        )
        # "సాయంత్రం 5-30 గంటలకు" is half past five.
        yield (
            rf"{NB}(?P<h>\d\d?)-(?P<mi>00|15|30|45)(?P<half>(?!))? ?(?P<word>{hour}){END}{SUF}",
            lambda m: self._time(m) if AFTER_PART.search(before(m)) else None,
        )
        yield (
            (
                rf"{NB}(?P<h>\d\d?)(?:[:.](?P<mi>[0-5]\d))?(?![\d:]|\.\d)"
                rf"{noon.format('half')}(?: ?(?P<word>{hour}){END})?{SUF}"
            ),
            self._time,
        )

    def _ordinals(self) -> Iterable[Step]:
        yield (
            (
                rf"{NB}(?:(?P<first>\d{{1,3}})(?P<to>{TO}|, ?| నుంచి | నుండి | లేదా | మరియు ))?(?P<n>\d{{1,4}}) ?-?"
                rf"వ(?P<form>ది(?:గా)?|దైన|దే)?(?P<glued>(?=(?:{PLACED})))?(?(glued)|{END})"
            ),
            self._ordinal,
        )
        yield rf"{NB}(?P<n>\d{{1,3}})(?:st|nd|rd|th)(?![A-Za-z])", self._english_ordinal

    def _sums(self) -> Iterable[Step]:
        yield (
            rf"(?<![{W}<>=/-])([<>]) ?({NUM})(%?)(?![{W}<>/.-])",
            lambda m: f"{bent(self.value(m[2]))}{' శాతం' * bool(m[3])} కంటే {'ఎక్కువ' if m[1] == '>' else 'తక్కువ'}",
        )
        yield r"(?<![\d/])24 ?[/xX×*] ?7(?![\d/])", always("ట్వంటీ ఫోర్ బై సెవెన్")
        # "1.8E+14"
        yield (
            rf"{NB}(\d(?:\.\d+)?)[eE]([+-])(\d{{1,3}})(?!\d)",
            lambda m: f"{self.value(m[1])} ఇంటూ టెన్ పవర్ {'మైనస్ ' * (m[2] == '-')}{self.english(int(m[3]))}",
        )
        yield rf"{NB}{NUM}(?: ?[-+−–xX×*/÷] ?{NUM}){{1,9}} ?=(?: ?{NUM})?", self._sum
        yield rf"{NB}{NUM}(?: ?[+×÷*] ?{NUM})+{NE}(?! ?[A-Za-z{D}])", self._sum

    def _money(self) -> Iterable[Step]:
        yield (
            (
                rf"{SIGNED}(?P<a>{NUM})(?:{TO}(?:₹|Rs\.?|రూ\.?)? ?(?P<b>{NUM}))?(?:{SCALE}|(?!\d))"
                rf"(?: ?(?P<cur2>/-|రూ\.|రూ{END}))?{PERS}{SUF}"
            ),
            self._price,
        )
        yield (
            rf"{NB}(?P<cur>(?!))?{SPAN}{SCALE}? ?(?P<cur2>{either(set(MONEY))})(?![A-Za-z]){AFTER_NUMBER}{PERS}{SUF}",
            self._price,
        )

    def _people(self) -> Iterable[Step]:
        case = "కి|కు|కీ|ని|ను|నీ|తో|లో|లోనే|లోని|పై|కే|కోసం"
        yield (
            rf"{NB}(?:(?P<a>\d{{1,2}}){TO})?(?P<n>[1-7]) ?మంది(?P<suf>{case})?{END}",
            self._persons,
        )
        yield (
            rf"{NB}(?P<a>(?!))?(?P<n>[1-7]) ?-?గు?(?:రు|రి(?=[కనతలప]))(?P<suf>{case})?{END}",
            self._persons,
        )
        yield (
            (
                rf"{NB}(?:(?P<a>[2-7]){TO})?(?P<n>[2-7])(?P<suf>(?!))?(?= ?{ADJECTIVE}(?:{either(DATA['people'])})"
                # The word itself must be a plural: "3 రైతులు", not "3 రైతు సంఘాలు".
                rf"(?:(?<=[లళస]్)|(?<=ల)|(?<=బాలురు)|(?<=బాలుర)|[{D}]*(?:ల|ళ్|స్)))"
            ),
            self._persons,
        )

    def _parts(self) -> Iterable[Step]:
        # "12-5-34/A", the number of a house
        yield (
            r"(?<![\w.,/-])\d{1,3}(?:(?:-\d{1,4}){2,4}(?:/(?:\d{1,4}|[A-Z]))*|-\d{1,4}(?:/(?:\d{1,4}|[A-Z]))+)(?![\w/-]|\.\d)",
            lambda m: " ".join(
                {"-": "డ్యాష్", "/": "బై"}.get(part) or (bent(self.count(int(part))) if part.isdigit() else part)
                for part in re.findall(r"\d+|\D", m[0])
            ),
        )
        yield rf"{NB}(26|9)/11{NE}(?! ?(?:తేదీ|తేది|న{END}))", lambda m: self.english(int(m[1])) + " ఎలెవెన్"
        yield rf"{NB}(\d{{1,3}})(?: (1/2|1/4|3/4)| ?([½¼¾]))(?![\d/])", self._mixed
        yield (
            rf"{NB}(1/2|1/4|3/4|[½¼¾]) ?(?P<u>{UNIT}){AFTER_NUMBER}{TAIL}",
            lambda m: f"{PARTS[VULGAR[m[1]]]} {with_ending(UNITS[m['u']][0], m['suf'])}",
        )
        yield "[½¼¾⅓⅔]", lambda m: self.part(VULGAR[m[0]], rest(m))
        yield (
            r"(?<![\d/])\d{1,3}(?:/\d{1,3}){2,}(?![\d/])",
            lambda m: ", ".join(self.count(int(n)) for n in m[0].split("/")),
        )
        yield (
            (
                rf"{NB}(?:(?P<x>\d\.\d\d?)|(?P<y>\d)(?= ?/ ?(?:5|10) ?(?:రేటింగ్|స్టార్|rating))"
                rf"|(?<=రేటింగ్ )(?P<z>\d)|(?<=రేటింగ్: )(?P<w>\d)) ?/ ?(?P<of>5|10)"
                r"(?![\d/]|\.\d)"
            ),
            lambda m: (
                f"{with_ending(self.count(int(m['of'])), 'కు')} {self.value(m['x'] or m['y'] or m['z'] or m['w'])}"
            ),
        )
        yield rf"(?<=\d)/(?=[A-Za-z{D}]{END})", always(" ")
        yield rf"{NB}(?P<a>\d{{1,4}}) ?[/\\] ?(?P<b>\d{{1,4}})(?![\d/]|[.,]\d|[A-Za-z]){SUF}", self._slash

    def _units(self) -> Iterable[Step]:
        # A run of ten kilometres.
        yield (
            rf"{NB}(\d\d?) ?[Kk](?= ?(?:రన్(?![{D}])|మారథాన్|వాక్|రేస్|[Rr]un\b|[Ww]alk\b|[Rr]ace\b))",
            lambda m: f"{self.english(int(m[1]))} కే",
        )
        yield r"(?<![\w.,])3(?= ఇడియట్స్)", always("త్రీ")
        yield (
            (
                rf"{START}([248]) ?(?:K|కే)(?={END} ?(?:ప్యానెల్|డిస్‌?ప్లే|వీడియో|టీవీ|టివి|రిజల్యూషన్|రెజల్యూషన్"
                r"|రికార్డింగ్|అల్ట్రా|కెమెరా|స్మార్ట్"
                r"|క్వాలిటీ|స్క్రీన్|మానిటర్|హెచ్|సపోర్ట్|స్ట్రీమింగ్|LED|OLED|QLED|TV|UHD|HDR|HD|Ultra|[Vv]ideo|@|\d))"
            ),
            lambda m: f"{self.english(int(m[1]))} కే",
        )
        yield (
            rf"{NB}({NUM}) ?['’′] ?[xX×*] ?({NUM}) ?(?:['’′](?!\w))?",
            lambda m: " బై ".join(
                f"{before_word(self.value(size), ' అడు')} {feet}"
                for size, feet in zip(m.groups(), ("అడుగుల", "అడుగులు"), strict=True)
            ),
        )
        yield (
            r"(?<!\d)(?<!\d[.,])(\d) ?['’′] ?(\d\d?) ?(?:\"|”|″|''|’’|'(?!\w))?(?!\d)",
            lambda m: f"{self.many(int(m[1]), 'అడుగు', 'అడుగుల')} {self.many(int(m[2]), 'అంగుళం', 'అంగుళాలు')}",
        )
        yield (
            (
                rf"{NB}({NUM})[\"”]? ?[xX×*] ?({NUM})(?: ?[xX×*] ?({NUM}))?(?!\d)(?P<inch>[\"”])?"
                rf"(?P<u> ?{UNIT}{AFTER_NUMBER})?{TAIL}"
            ),
            self._size,
        )
        yield (
            rf"{NB}{SPAN} ?/?(?P<u>{either(RATES)})(?![A-Za-z{D}/]){TAIL}",
            self._rate,
        )
        yield (
            rf"(?<![A-Za-z])(?P<minus>(?<![{W}%°])[-−–])?{NB}{SPAN} ?(?P<u>{UNIT}){AFTER_NUMBER}{PERS}{TAIL}",
            self._unit,
        )
        yield (
            rf"{NB}(?P<a>{NUM})(?:మీ{END}| మీ(?= (?:దూరం|ఎత్తు|పొడవు|వెడల్పు|లోతు)))",
            lambda m: f"{before_word(self.value(m['a']), ' మీట')} {before_word('మీటర్లు', rest(m))}",
        )
        # "45° - 90° కోణ"
        yield r"(?<=[°%kK]) ?[-–] ?(?=\d)", always(" నుంచి ")
        yield (
            (
                rf"{NB}(?P<a>\d\d(?:\.\d)?) ?(?:\"|”|''|-?inch(?:es)?)"
                rf"(?= ?(?:టీవీ|టివి|స్మార్ట్|LED|TV|స్క్రీన్|మానిటర్|డిస్‌?ప్లే))"
            ),
            lambda m: self.value(m["a"]) + " అంగుళాల",
        )
        yield (
            rf"(?<![A-Za-z\d])(?<!\d[.,]){SPAN}(?P<scale>k|K|L|M|B|Cr|cr|CR|lakhs?|lacs?|mn|bn){END}{PERS}",
            self._scaled,
        )

    def _labels(self) -> Iterable[Step]:
        yield (
            rf"{START}(\d\d?) ?([ND]) ?[/-]? ?(\d\d?) ?(?!\2)([ND]){END}",
            lambda m: " ".join(
                self.many(int(n), *{"N": ("రాత్రి", "రాత్రులు"), "D": ("పగలు", "పగళ్లు")}[name])
                for n, name in (m.group(1, 2), m.group(3, 4))
            ),
        )
        for digits, short, said in (
            ("[2-6]", "G|జీ|జి", "జీ"),
            ("[23]", "D|డీ|డి", "డీ"),
            ("[1-9]", "BHK|bhk|Bhk|బీహెచ్‌?కే|బిహెచ్‌?కే", "బీహెచ్‌కే"),
        ):
            yield rf"{START}({digits}) ?-?(?:{short}){END}", lambda m, said=said: f"{self.english(int(m[1]))} {said}"
        yield rf"(?<=[{D}])360(?![\d{D}]|[.,]\d)", always(" త్రీ సిక్స్టీ")
        # Names of Telugu letters with a number: "టీ20కి", "బీ1బీ2", "సి3".
        yield (
            rf"(?<![A-Za-z0-9{D}])(?=[{D}]+-?\d)(?:(?:{LETTERS})+-?\d{{1,3}}(?!\d))+(?<!కే\d)(?:{SUF}(?![{D}]))",
            lambda m: with_ending(
                re.sub(
                    r"-?(\d+)", lambda n: f" {self.english(int(n[1]))} ", m[0][: len(m[0]) - len(m["suf"] or "")]
                ).strip(),
                m["suf"],
            ),
        )
        yield (
            rf"{START}(T|టీ|టి|G|జీ|జి)[ -]?20(?:{END}|(?=[{D}])){SUF}",
            lambda m: f"{'జీ' if m[1] in 'Gజీజి' else 'టీ'} {with_ending('ట్వంటీ', m['suf'])}",
        )
        yield (
            rf"(?<![\d.])2\.0(?!\.?\d)(?! ?(?:{UNIT}|శాతం|తీవ్రత|లీటర|కిలో|కోట|కోట్|లక్ష)){SUF}",
            lambda m: with_ending("టూ పాయింట్ ఓ", m["suf"]),
        )
        # "సామి 2 అనే సినిమా", "బాస్-2"
        yield (
            rf"(?:(?<=[{D}] )(?P<n>[2-9]){NE}(?= {FILM})|(?<=[{D}])-(?P<n2>[1-9]){NE}(?![-{D}\d]|(?: ?[-/]))){SUF}",
            lambda m: (
                None
                if (m["n2"] and LABEL.search(before(m))) or (m["n"] and ENDED.search(before(m)))
                else ("" if m["n"] else " ") + with_ending(self.english(int(m["n"] or m["n2"])), m["suf"])
            ),
        )
        yield (
            rf"(?:(?<=కోవిడ్)|(?<=కొవిడ్)|(?<=COVID)|(?<=Covid)|(?<=covid)|(?<=CoV))[ –-]{{0,2}}19(?:{END}|(?=[{D}])){SUF}",
            lambda m: " " + with_ending("నైన్టీన్", m["suf"]),
        )
        yield rf"(?:(?<={START}ఎన్)|(?<= ఎన్)|(?<=N))[ -]?95(?!\d)", always(" నైంటీ ఫైవ్")
        yield r"(?:(?<=News)|(?<=న్యూస్)) ?18(?!\d)" + SUF, lambda m: " " + with_ending("ఎయిటీన్", m["suf"])
        yield r"(?:(?<=TV)|(?<=టీవీ)) ?9(?!\d)" + SUF, lambda m: " " + with_ending("నైన్", m["suf"])
        yield (
            rf"(?:{NAMES}) ?-? ?(?P<n>\d\d?){NE}{SUF}",
            lambda m: None if COUNTED.match(rest(m)) else self._in_english(m),
        )
        yield r"(?<![\d,.])([1-9]0)'?s(?![A-Za-z])", lambda m: self.english(int(m[1])).removesuffix("ీ") + "ీస్"
        # Endings in Latin letters: "7ki".
        latin = {"ki": "కి", "ku": "కు", "lo": "లో", "na": "న"}
        yield rf"{NB}(\d+)({'|'.join(latin)}){END}", lambda m: with_ending(self.count(int(m[1])), latin[m[2]])
        # "B2B", "HbA1c", "MP3", "H10N3": digits among Latin letters.
        yield (
            r"(?<![A-Za-z\d])(?=[A-Za-z]+-?\d)(?:[A-Za-z]+(?:-(?=\d))?\d{1,2}(?!\d))+[A-Za-z]{0,3}(?![A-Za-z\d]|[.,:]\d)",
            lambda m: re.sub(r"-?(\d+)", lambda n: f" {self.english(int(n[1]))} ", m[0]).strip(),
        )
        yield (
            rf"(?<![\w.,/-])(\d{{1,3}})-?([A-Z]{{1,3}})(?:(?=[{D}])|{END})",
            lambda m: f"{self.english(int(m[1]))} {m[2]}",
        )
        yield rf"{NB}(\d{{1,4}}){NE}{SUF}{END}", self._among_english

    def _counts(self) -> Iterable[Step]:
        yield (
            rf"(?<=[A-Za-z{D})])-(?P<a>\d+)(?![\d-]|[.,]\d){SUF}",
            lambda m: " " + self._number(m, name=True),
        )
        yield r"(?<!\d)\d+(?:\.\d+){2,}(?!\d)", lambda m: " పాయింట్ ".join(self.value(n) for n in m[0].split("."))
        yield rf"{NB}(?P<a>{NUM}){TO}(?P<b>{NUM}){NE}(?!-\d){SUF}", self._spread
        yield (
            r"(?<!\d)(\d{1,3}) ?: ?(\d{1,3})(?![\d:])",
            lambda m: f"{self.count(int(m[1]))} ఈజ్ టు {self.count(int(m[2]))}",
        )
        yield (
            rf"(?<![{W}.])[-−](?P<a>{NUM})(?![\d-]){SUF}",
            lambda m: "మైనస్ " * bool(COLD.search(before(m)) or re.match(" ?డిగ్రీ", rest(m))) + self._number(m),
        )
        yield rf"#(?=\d+(?!\w))|#(?=\d+[{D}])", always("నంబర్ ")
        yield rf"(?<!\d)(?<!\d,)(?P<a>{NUM})\+(?!\d){SUF}", lambda m: f"{self.value(m['a'])} ప్లస్{m['suf'] or ''}"
        yield rf"(?P<a>{NUM}){NE}{SUF}", self._number
        yield rf"(?P<a>\d+){SUF}", self._number

    def _shorts(self) -> Iterable[Step]:
        yield (
            rf"{START}({KINGS}) (?=[XVI]){ROMAN}{END}",
            lambda m: f"{self.ordinal(from_roman(m[2]))} {m[1]}",
        )
        yield (
            rf"{START}(?=[XVI]){ROMAN}(?= ?(?:వ )?(?:తరగతి|శతాబ్ద|ప్రపంచ|సెమిస్టర్))(?: ?వ)?",
            lambda m: self.ordinal(from_roman(m[1]), "తరగతి"),
        )
        yield (
            (
                r"(?:భాగం|పార్ట్|ఫేజ్|దశ|అధ్యాయం|పేపర్|యూనిట్|టైప్|గ్రూప్|షెడ్యూల్|తరగతి|క్లాస్|యుద్ధం|Part|Phase|Type|Paper|Unit)"
                rf"( ?-? ?)(?=[XVI]){ROMAN}{END}"
            ),
            lambda m: m[0][: len(m[0]) - len(m[2])] + self.count(from_roman(m[2])),
        )
        yield rf"{START}{MONTH}(?= ?(?:19|20)\d\d(?!\d))", lambda m: month(m[0])
        yield rf"{FREE}(?:{either(BEFORE)})(?= ?\d)", self._before_number
        yield rf"{START}డా(?= ?[{D}A-Z]{{1,}})(?![{D}])", always("డాక్టర్")
        yield rf"{FREE}(?:{either(SHORTS)})(?:(?<=\.)|{END})", self._short
        yield (
            rf"{START}(?P<u>{either(ALONE)})(?![A-Za-z\d/]){TAIL}",
            lambda m: with_ending(UNITS[m["u"]][1], m["suf"]) if not self._in_latin(m) else None,
        )
        yield (
            rf"{START}(?:కి\.మీ\.?|సెం\.మీ\.?|కి\.గ్రా\.?|చ\.కి\.మీ\.?|చ\.అ\.?|మి\.లీ\.?|మి\.మీ\.?){TAIL}(?![{D}])",
            self._unit_alone,
        )
        yield rf"%{TAIL}", lambda m: with_ending("శాతం", m["suf"])
        yield (
            rf"{START}(?:రూ\.|₹) ?(కోటి|లక్ష|వెయ్యి|వంద|కోట్లు?|కోట్ల|లక్షలు?|లక్షల|వేలు?|వేల){TAIL}(?![{D}])",
            lambda m: f"{bent(m[1])} {with_ending('రూపాయలు', m['suf']) if m['suf'] else amount('రూపాయలు', rest(m))}",
        )
        yield rf"{START}రూ\.(?= ?[{D}])", always("రూపాయలు")
        yield rf"{START}చ\. ?(?=గజా|అడుగు|మీటర|కిలో)|(?<=\d)చ\. ?(?=గజా|అడుగు|మీటర|కిలో)", always("చదరపు ")
        yield (
            rf"{START}(AB|A1?|B|O)([+-])(?!\w)",
            lambda m: (
                f"{m[1][:2].rstrip('1')} {'పాజిటివ్' if m[2] == '+' else 'నెగెటివ్'}" if BLOOD.search(before(m)) else None
            ),
        )
        yield rf"(?<=[%{D}])\+(?![{W}+])", always(" ప్లస్")
        yield r"(?<= )\+(?= )", always("ప్లస్")
        yield r"(?<= )=(?= \d)", always("ఈక్వల్ టు")
        yield r"(?<= )=(?= )", always("అంటే")
        yield r" ?× ?(?=\d)", always(" ఇంటూ ")
        yield rf"#(?=[{W}])", always("హ్యాష్‌ట్యాగ్ ")
        yield "± ?", always("ప్లస్ ఆర్ మైనస్ ")
        yield r"~ ?(?=\d)", always("సుమారు ")

    def prepare(self, text: str) -> str:
        # The zero of the script stands for the anusvara in old typing, and "గం||" for "గం.".
        text = re.sub(rf"(?<=[{D}])\u0c66(?!\d)", "ం", text)
        # "80 కి. .మీ .దూరం"
        text = re.sub(r"(?<=\d) ?(కి|సెం|మి)\. ?\.(మీ|గ్రా) ?\. ?", r" \1.\2. ", text)
        text = re.sub("  +మరియు +| +మరియు  +", " మరియు ", text)
        text = re.sub(r"(?<=\d) (?=\.\d)|(?<=\d,) (?=(?:\d{3},)?(?:\d{3},\d{3}|000)(?!\d))", "", text)
        text = re.sub(r"(?<![^\s\d(])(గం|సం|రూ|డా|మొ|ని|నెం|తా|శ్రీ) ?(?:\|\||॥|။)", r"\1.", text)
        endings = {"రం": "రం", "నికి": "రానికి", "న": "రాన"}
        text = re.sub(rf"(?<=\d) ?సం\.(రం|నికి|న){END}", lambda m: f" సంవత్స{endings[m[1]]}", text)
        return self.known_forms(re.sub(r"(?<=\d)ః(?=\d)", ":", super().prepare(text)))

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
                    r"(?<![\w.,])(\d[\d.]* ?(?:(?:అడుగు|మీ|సెం|అంగుళ)[^\s\dxX×*]*|ft|feet|inch|cm|mm|m))"
                    r" ?[xX×*] ?(?=\d[\d.]* ?(?:అడుగు|మీ|సెం|అంగుళ|ft|feet|inch|cm|mm|m\b))"
                ),
                r"\1 బై ",
            ),
            (
                (
                    r"((?:₹|\$|Rs\.?) ?\d[\d,.]*"
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?(?!అడుగు|మీ|సెం|అంగుళ|ft|feet|in|cm|mm|m\b)"
                    r"[A-Za-z\u0c00-\u0c7f]{2,}\.?(?: [\u0c00-\u0c7f]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:రూ|రు)\.?)? ?\d)"
                ),
                r"\1 ఇంటూ ",
            ),
            (r"(?<=[\d-]) ?= ?(?=₹)", " అంటే "),
            (r"(?<![\w.,])([2-8])[xX×](?!\w| ?[\d(])", lambda m: f"{self.english(int(m[1]))} ఎక్స్"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"ఎక్స్ {self.english(int(m[1]))}"),
            (r"(?<![\w.,])(\d{1,3})K(?= ?బస్)", lambda m: f"{self.english(int(m[1]))} కే"),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {self.english(int(m[2]))}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {self.english(int(m[1]))} N {self.english(int(m[2]))}"),
            (
                rf"(?<![\w.,:/-])([1-9]\d?)\.(25|50?|75)(?= ?(?:{TO_WORD}) [\d.]+ ?(?:లక్ష|కోటి|కోట్ల))",
                lambda m: m[1] + {"2": "¼", "5": "½", "7": "¾"}[m[2][0]],
            ),
            # Days without a year
            (
                r"(?<![\w.,/:₹$-])(?<![₹$] )(1[3-9]|2\d|3[01]|0[1-9])\.(0[1-9]|1[0-2])(?= ?న(?![\u0c00-\u0c7f]))",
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
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:గంటల))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|శాత|కి|లక్ష|కోట|రూ|డిగ్రీ))"
                ),
                r"\1:\2",
            ),
            (rf"(?<![\w.,:/₹$-])(?<![₹$] )(1?\d|2[0-3])\.([0-5][05])(?= (?:{HOURLY}))", r"\1:\2"),
            (r"(?<![\w.,:/-])(\d\d?)\.30(?= ?గంటలు)", r"\1½"),
            # Short names of months and weekdays
            (
                rf"(?<![\u0c00-\u0c7f.])({'|'.join(MONTH_SHORTS)})\.(?= ?\d)|(?<=\d )({'|'.join(MONTH_SHORTS)})\.",
                lambda m: MONTH_SHORTS[m[1] or m[2]],
            ),
            (
                (
                    rf"(?<![\u0c00-\u0c7f])(?!ఆది\. ?\d+:)(?:{WEEKDAYS})\.(?:(?= ?\d{{1,2}}[:.][0-5]\d)"
                    rf"|(?:(?: ?[-–/,&] ?| ?(?:{TO_WORD}) )(?:{WEEKDAYS})(?:\.|(?![\u0c00-\u0c7f])))+)"
                ),
                lambda m: (
                    re.sub(rf"({WEEKDAYS})\.?", r"\1వారం", m[0]) + "." * (m[0][-1] == "." and m.end() == len(m.string))
                ),
            ),
            (r"(?<=[a-z], )([A-Z]{2}) (\d{5})(?![\w]|[.,]\d)", lambda m: f"{m[1]} {self.digits(m[2])}"),
        ]
        for what, by in forms:
            text = re.sub(what, by, text)
        return text

    def _touch(self, first: str, second: str) -> bool:
        return super()._touch(first, second) or (first in set(".,:)%+=") and is_letter(second))

    def count(self, number: int, table: str = "%spellout-cardinal") -> str:
        """Unicode's table leaves "వేల" bent at the end, says "ఒక" in a bare lakh and knows no "వంద కోట్లు"."""
        if number == 1100:
            return "పదకొండు వందలు"
        if number in {100_000, 10_000_000}:
            return "లక్ష" if number == 100_000 else "కోటి"
        crores, left = divmod(number, 10_000_000)
        if crores > 1:
            return f"{before_word(self.count(crores), ' కోట్లు')} కోట్ల" + (f" {self.count(left)}" if left else "ు")
        said = re.sub("ఒకటి(?= (?:వే|లక్ష|కోట్))", "ఒక్క", super().count(number, table))
        return said + "ు" if said.endswith("ల") else said

    def year(self, number: int) -> str:
        """1100 to 1999 go by hundreds: "పంతొమ్మిది వందల నలభై ఏడు"."""
        if not 1100 <= number <= 1999:
            return self.count(number)
        low = number % 100
        return f"{self.count(number // 100)} వందల" + (f" {self.count(low)}" if low else "ు")

    def many(self, number: int, one: str, more: str) -> str:
        """A number and its noun, which has a form for one."""
        return f"{before_word(self.count(number), ' ' + more)} {one if number == 1 else more}"

    def digits(self, text: str) -> str:
        return " ".join(self.count(int(sign)) for sign in text if sign.isdigit())

    def groups(self, text: str) -> str:
        parts = re.findall(r"\d+", text)
        if len(parts) == 1 and len(parts[0]) == 10:
            parts = [parts[0][:5], parts[0][5:]]
        return ", ".join(self.digits(part) for part in parts)

    def value(self, text: str, *, halves: bool = False, as_year: bool = False) -> str:
        whole, _, part = text.replace(",", "").removesuffix(".00").partition(".")
        if halves and part.rstrip("0") == "5" and len(whole) < 3:
            return self.half(int(whole))
        if len(whole) > 12 or (len(whole) > 2 and whole[0] == "0"):
            said = self.digits(whole)
        else:
            said = self.year(int(whole)) if as_year and "," not in text else self.count(int(whole))
        return f"{bent(said)} పాయింట్ {self.digits(part)}" if part else said

    def half(self, number: int) -> str:
        """5.5 is "ఐదున్నర"."""
        if number == 0:
            return "అర"
        said = self.count(number)
        return said[:-1] + "ిన్నర" if said[-1] == "ి" else said[:-1] + "ున్నర" if said[-1] == "ు" else said + "న్నర"

    def part(self, pair: tuple[int, int], after: str) -> str:
        said = PARTS[pair]
        if pair[1] in {2, 4}:
            return "సగం" if said == "అర" and not NOUN.match(after) else said
        return said + ("" if re.match(" ?వంతు", after) else " వంతు" if pair[0] == 1 else " వంతులు")

    def english(self, number: int) -> str:
        """The number as it is said in names and among English words: "ఐఫోన్ థర్టీన్"."""
        ones, tens = DATA["english"], DATA["english_tens"]
        if number < 20:
            return ones[number]
        if number < 100:
            return tens[number // 10 - 2] + (f" {ones[number % 10]}" if number % 10 else "")
        if 1100 <= number < 2000 or 2010 <= number < 2100:
            low = number % 100
            return f"{self.english(number // 100)} " + (
                "హండ్రెడ్" if not low else f"{'ఓ ' * (low < 10)}{self.english(low)}"
            )
        if number < 1000 and number % 100:
            return f"{ones[number // 100]} {'ఓ ' * (number % 100 < 10)}{self.english(number % 100)}"
        size, name = (1000, "థౌజండ్") if number >= 1000 else (100, "హండ్రెడ్")
        left = number % size
        return f"{self.english(number // size)} {name}" + (f" {self.english(left)}" if left else "")

    def ordinal(self, number: int, after: str = "") -> str:
        """The place in a row: "మూడవ", "ఇరవయ్యవ"."""
        if number == 1 and not re.match(r" ?(?:తేదీ|తేది|తరగతి|వార్డు|డివిజన|నంబర|క్లాస్)", after):
            return "మొదటి"
        said = self.year(number) if re.match(r" ?(?:దశక|సంవత్సర)", after) else self.count(number)
        if said.endswith("ై"):
            return said[:-1] + "య్యవ"
        return (said[:-1] if said[-1] in "ిు" else said) + "వ"

    def hours(self, hour: int, ending: str = "ల", *, clock: bool = True) -> str:
        """An hour with its noun: "ఒంటి గంటకు", "ఐదు గంటల"; the length of time is "ఒక గంట"."""
        if hour == 1:
            return ("ఒంటి" if clock else "ఒక") + " గంట" + re.sub("^(?:లు|ల)", "", ending)
        return f"{bent(self.count(hour))} గంట{ending}"

    def clock(self, hour: int, minute: int, ending: str) -> str:
        """The time with the ending of "గంటలు" or "నిమిషాలు": లు, ల, లకు."""
        if minute == 0:
            return self.hours(hour or 12, ending)
        if minute == 30 and hour <= 12:
            return self.half(hour or 12) + (f" గంట{ending}" if ending != "లు" else "")
        minutes = f"{before_word(self.count(minute), ' ని')} నిమిషా{ending}"
        if minute == 1:
            minutes = "ఒక నిమిషానికి" if ending == "లకు" else "ఒక నిమిషం"
        return f"{self.hours(hour or 12)} {minutes}"

    def _in_latin(self, m: Match) -> bool:
        return LATIN_BEFORE.search(before(m)) is not None and LATIN_AFTER.match(rest(m)) is not None

    def _ago(self, m: Match) -> str:
        number = int(m[1] or 1)
        one, more = {"h": ("గంట", "గంటల"), "m": ("నిమిషం", "నిమిషాల"), "d": ("రోజు", "రోజుల")}[m[2][0]]
        return f"{self.many(number, one, more)} క్రితం"

    def _date(self, m: Match) -> Said:
        day, name, year = int(m["d"]), int(m["mo"]), int(m["y"])
        if day <= 12 < name < 32:
            day, name = name, day
        if not (0 < day < 32 and 0 < name < 13):
            return None
        if len(m["y"]) == 2:
            year += 2000 if year < 50 else 1900
        return with_ending(f"{MONTHS[name - 1]} {self.count(day)}, {self.year(year)}", m["suf"])

    def _named_date(self, m: Match) -> Said:
        if not 0 < int(m["d"]) < 32 or self._in_latin(m):
            return None
        year = f", {self.year(int(m['y']))}" if m["y"] else ""
        return with_ending(f"{month(m['mon'])} {self.count(int(m['d']))}{year}", m["suf"])

    def _day_and_month(self, m: Match) -> Said:
        day, name = int(m["d"]), int(m["mo"])
        if not (0 < day < 32 and 0 < name < 13):
            return None
        slash = "/" in m[0]
        if not (DATED.search(before(m)) or (slash and (m["suf"] == "న" or re.match(r" ?(?:తేదీ|తేది)", rest(m))))):
            return None
        return with_ending(f"{MONTHS[name - 1]} {self.count(day)}", m["suf"])

    def _verse(self, m: Match) -> Said:
        """A place in a holy book: "యోహాను 3:16"."""
        if not VERSES.search(before(m)):
            return None
        return f"{self.count(int(m['a']))}, {self._numbers(m['b'], m['c'])}"

    def _part_of_day(self, m: Match, half: str | None, hour: int) -> str:
        if not half or AFTER_PART.search(before(m)):
            return ""
        hour = hour % 12 + 12 * (half[0] in "Pp")
        return next(name for name, end in DAY if hour < end) + " "

    def _hour_ending(self, m: Match, *, at: bool) -> str:
        """The ending of "గంటలు": as it is written, else by what comes after it. `at` is a time to be somewhere."""
        word, suf, after = m["word"] or "", m["suf"] or "", rest(m)
        written = word.removeprefix("గంట") if word.startswith("గంట") else ""
        if word.startswith("గం") and not written and word != "గంట":
            suf = suf or ("కు" if word[-2:] in {"కు", "కి"} else "")
        if written:
            return "ల" + written if written[0] == "క" else written
        if suf in {"కు", "కి", "కే", "లకు", "లకి"}:
            return "లకే" if suf == "కే" else "లకు"
        if suf in {"న", "లో"}:
            return "ల" + suf
        if not at and re.match(" ?[A-Za-z]", after) and not before(m).endswith("+"):
            return "లు"
        if POST.match(after) or re.match(r" ?(?:ప్రాంత|సమయ|సేప|షో)", after):
            return "ల"
        return "లకు" if at else "లు" if before_word("వేలు", after) == "వేలు" else "ల"

    def _time(self, m: Match) -> Said:
        hour, minute, half, word = int(m["h"]), int(m["mi"] or 0), m["half"], m["word"]
        if hour > 24 or not (word or half or m["mi"]) or re.search(r"\d ?[-–—] ?$", before(m)):
            return None
        part = AFTER_PART.search(before(m))
        colon = m["mi"] is not None and m.string[m.end("h")] == ":"
        if not (word or half or colon) and (
            NO_TIME.match(rest(m))
            or not (
                part
                or (AT_TIME.match(m["suf"] or rest(m)) and not PRICED.search(before(m)[-40:]))
                or (about_time(m) and (m["suf"] or re.match(r" ?(?:అయ|అవు|దాట)", rest(m)) or POST.match(rest(m))))
            )
        ):
            return None
        ending = self._hour_ending(m, at=bool(half or (part and not (word or "").startswith("గంట"))))
        # "1 గంట సమయం" is how long, "మధ్యాహ్నం 1 గంటకు" when.
        length = not (part or half or m["mi"]) and (
            ending[:2] not in {"లక", "ల"} or re.match(r" \d", rest(m)) is not None
        )
        lead = self._part_of_day(m, half, hour)
        if length:
            return self.hours(hour, ending, clock=False)
        if ending == "లకు" and m["suf"] and not word and minute == 30 and hour <= 12:
            return f"{lead}{self.half(hour)}కు"
        return lead + self.clock(hour, minute, ending)

    def _times_between(self, m: Match) -> Said:
        """A stretch of time: "9:30-6:30", "10am - 5pm", "10.00-5.30 గంటల వరకు"."""
        hour, last, minute, end = (int(m[name] or 0) for name in ("h", "h2", "mi", "mi2"))
        colon = ":" in m[0]
        if max(hour, last) > 24 or not (m["half"] or m["half2"] or colon or m["word"] or (m["mi"] and m["mi2"])):
            return None
        if not (m["half"] or m["half2"] or colon) and (
            not (AFTER_PART.search(before(m)) or m["mi"]) or not (m["word"] or about_time(m))
        ):
            return None
        first = self._part_of_day(m, m["half"] or (m["half2"] if hour < last < 12 else None), hour)
        second = self._part_of_day(m, m["half2"], last) if m["half2"] and m["half"] else ""
        ending, till = self._hour_ending(m, at=False), ""
        if not (m["word"] or m["suf"] or POST.match(rest(m))):
            ending, till = "ల", " వరకు"
        return f"{first}{self.clock(hour, minute, 'ల')} నుంచి {second}{self.clock(last, end, ending)}{till}"

    def _ordinal(self, m: Match) -> str:
        after = (m.string[m.end() :] if m["glued"] is not None else rest(m))[:30]
        said = self.ordinal(int(m["n"]), after) + (m["form"] or "")
        if not m["first"]:
            return said
        to = m["to"].strip()
        first = self.count(int(m["first"]))
        return (
            f"{first}, {said}" if to == "," else f"{first} {to if is_letter(to[0]) and to != 'to' else 'నుంచి'} {said}"
        )

    def _english_ordinal(self, m: Match) -> str:
        number = int(m["n"])
        if re.match(rf" ?(?:{NAMED}|తేదీ|తేది)", rest(m)):
            return self.count(number)
        return DATA["english_ordinals"][number - 1] if 0 < number < 13 else self.ordinal(number, rest(m))

    def _sum(self, m: Match) -> str:
        return " ".join(SUM.get(part) or self.value(part) for part in re.findall(NUM + r"|[-+−–xX×*/÷=]", m[0]))

    def _price(self, m: Match) -> Said:
        one, more = MONEY[m["cur"] or m["cur2"]]
        scale, suf, after = (m["scale"] or "").strip(), m["suf"], rest(m)
        first, last = (re.sub(r"\.00$", "", part) if part else part for part in (m["a"], m["b"]))
        per = f"{PER[m['per']]} " if m["per"] else ""
        whole, _, paise = first.partition(".")
        if not (scale or last) and one == "రూపాయి" and len(paise) == 2:
            rupees = f"{self.many(int(whole.replace(',', '')), one, 'రూపాయల')} " if whole.strip("0,") else ""
            return per + rupees + with_ending(self.many(int(paise), "పైసా", "పైసలు"), suf)
        if scale and not suf and (more_of := re.match(r" (\d{1,3}) ?(వేలు?|లక్షలు?)", after)):
            head = f"{before_word(self.value(first), ' ' + scale)} {bent(SCALES[scale][first != '1'])}"
            tail = f"{before_word(self.count(int(more_of[1])), ' వేలు')} {bent(more_of[2])}"
            return f"{head} {tail} రూపాయలు", m.end() + more_of.end()
        said = self._numbers(first, last, halves=bool(scale))
        single = first == "1" and not last
        if scale:
            said = f"{before_word(said, ' ' + scale)} {SCALES[scale][not single]}"
            # "లక్షల" in front of a noun is bent already, and so is the money.
            single = False
        said = before_word(said, " " + more)
        name = one if single else more
        if re.match(r" ?(?:రూపాయ|డాలర|రూ\.|యూరో)", after) and m["cur"]:
            return said
        if suf:
            return per + said + " " + with_ending(name, suf)
        if single or (scale.endswith("లు") and not POST.match(after)):
            return f"{per}{said} {name}"
        # The writer has bent the word already: "రూ.5 కోట్ల".
        bends = scale.endswith("ల") and after[:1] in {"", " "}
        return f"{per}{said} {bent(name) if bends else amount(name, after)}"

    def _persons(self, m: Match) -> Said:
        """People from two to seven have words of their own: "ఇద్దరు", "ఐదుగురు"."""
        number, first = int(m["n"]), m["a"]
        if BEASTS.search(before(m)[-40:]) and re.match(" ?పిల్లల", rest(m)):
            return None
        said, suf = PERSONS[number - 1], m["suf"]
        if suf:
            said = said[:-1] + "ి" + suf.replace("ను", "ని").replace("కు", "కి")
        if not first:
            return said
        if int(first) >= number:
            return None
        near = int(first) == number - 1
        return f"{PERSONS[int(first) - 1]}{' ' if near else ' నుంచి '}{said}"

    def _mixed(self, m: Match) -> str:
        """2 1/2 is "రెండున్నర", 2¼ "రెండుంబావు"."""
        number, (_, part) = int(m[1]), VULGAR[m[2] or m[3]]
        if part == 2:
            return self.half(number)
        return self.count(number) + ("ంబావు" if (m[2] or m[3]) in {"1/4", "¼"} else " ముప్పావు")

    def _slash(self, m: Match) -> str:
        """3/4: a part, marks out of, wickets, school years or just two numbers."""
        first, last = int(m["a"]), int(m["b"])
        after = rest(m)
        near = before(m)[-40:] + after[:30]
        one, two = self.count(first), self.count(last)
        if is_year(m["a"]) and last in {(first + 1) % 100, first + 1}:
            return with_ending(f"{self.year(first)} {two if last < 100 else self.year(last)}", m["suf"])
        if (first, last) in PARTS and not m["suf"] and not LABEL.search(before(m)):
            return self.part((first, last), after)
        if last <= 10 and first > 20 and CRICKET.search(near):
            wickets = "ఒక వికెట్‌కు" if last == 1 else f"{two} వికెట్లకు"
            return f"{wickets} {with_ending(one, m['suf'])}"
        if 0 < first <= 10 < last and CRICKET.search(near) and not MARKS.search(near) and not re.match(" ?ఓవ", after):
            if re.match(" ?వికె", after):
                return f"{bent(two)} పరుగులకు {before_word(one, ' వికె')}"
            wickets = f"{before_word(one, ' వికె')} {'వికెట్' if first == 1 else 'వికెట్లు'}"
            return f"{bent(two)} పరుగులకు {with_ending(wickets, m['suf'])}"
        if first <= last and last >= 10 and MARKS.search(near):
            return f"{with_ending(two, 'కు')} {before_word(one, after)}"
        return with_ending(f"{bent(one)} బై {two}", m["suf"])

    def _size(self, m: Match) -> str:
        said = " బై ".join(bent(self.value(size)) for size in m.group(1, 2, 3) if size)
        if m["inch"]:
            return f"{said} {before_word('అంగుళాలు', rest(m))}"
        if not m["u"]:
            return with_ending(said, m["suf"])
        return f"{said} {self._name(UNITS[m['u'].strip()], m, one=False)}"

    def _name(self, forms: list[str], m: Match, *, one: bool) -> str:
        """The word of a unit with its ending, or bent in front of a noun."""
        name = forms[not one]
        if m["suf"]:
            return with_ending(name, m["suf"])
        after = rest(m)
        return bent(name) if re.match(r" ?[-–] ?\d", after) else name if one else amount(name, after)

    def _rate(self, m: Match) -> str:
        per, *forms = RATES[m["u"]]
        one = m["a"] == "1" and not m["b"]
        number = before_word(self._numbers(m["a"], m["b"]), " " + forms[0])
        per = "" if before(m).endswith(f"{per} ") else f"{per} "
        return f"{per}{number} {self._name(forms, m, one=one)}"

    def _unit(self, m: Match) -> Said:
        first, last, unit = m["a"], m["b"], m["u"]
        forms, after = UNITS[unit], rest(m)
        if unit in {"L", "V", "W", "m", "l", "g"} and (after[:1] == "." and after[1:2].isalpha()):
            return None
        if forms[0] == "సంవత్సరం" and is_year(first):
            years = self._years(first, last, "") if last else self.year(int(first))
            return f"{years or self._numbers(first, last)} {with_ending(forms[0], m['suf'])}"
        one = first == "1" and not last
        if one and forms[0] == "గంట" and not m["suf"] and AFTER_PART.search(before(m)):
            return "ఒంటి గంటకు"
        said = before_word(self._numbers(first, last, halves=bool(HALVES.match(forms[0]))), " " + forms[0])
        minus = m["minus"] or ""
        if minus and (unit[0] in "°℃℉డ" or COLD.search(before(m))):
            minus = "మైనస్ "
        per = f"{PER[m['per']]} " if m["per"] else ""
        stop = "." if unit.endswith(".") and unit[0] > "z" and not m["suf"] and not after.strip() else ""
        return f"{minus}{per}{said} {self._name(forms, m, one=one)}{stop}"

    def _unit_alone(self, m: Match) -> str:
        unit = m[0].removesuffix(m["suf"] or "").strip()
        return with_ending(UNITS[unit][1], m["suf"]) if m["suf"] else amount(UNITS[unit][1], rest(m))

    def _scaled(self, m: Match) -> str:
        said = before_word(self._numbers(m["a"], m["b"], halves=True), " వేల")
        more = SCALES[m["scale"]][m["a"] != "1" or m["b"] is not None]
        per = f"{PER[m['per']]} " if m["per"] else ""
        if more.endswith("ల"):
            more = more if re.match(r" ?[-–] ?\d", rest(m)) else before_word(more + "ు", rest(m))
        return f"{per}{said} {more}"

    def _numbers(self, first: str, last: str | None, **how: bool) -> str:
        """One number, or two with what stands between them: "రెండు మూడు", "ఐదు నుంచి పది"."""
        if not last:
            return self.value(first, **how)
        near = first.isdigit() and last.isdigit() and int(last) == int(first) + 1 <= 10
        return f"{bent(self.value(first, **how))}{' ' if near else ' నుంచి '}{self.value(last, **how)}"

    def _years(self, first: str, last: str, after: str) -> str | None:
        """2014-15 is one year of school, 2015-20 a stretch of years."""
        if not is_year(first) or not (len(last) == 2 or is_year(last)):
            return None
        if len(last) == 2 and int(last) == (int(first) + 1) % 100:
            return f"{self.year(int(first))} {self.count(int(last))}"
        joint = ", " if re.match(" ?మధ్య", after) else " నుంచి "
        return f"{bent(self.year(int(first)))}{joint}{self.year(int(last if len(last) == 4 else first[:2] + last))}"

    def _spread(self, m: Match) -> str:
        first, last, after = m["a"], m["b"], rest(m)
        low, high = float(first.replace(",", "")), float(last.replace(",", ""))
        near = before(m)[-45:] + after[:35]
        if years := self._years(first, last, after):
            said = years
        elif "to" in m[0]:
            said = f"{bent(self.value(first))} నుంచి {self.value(last)}"
        elif (
            (low >= high and not re.match(" ?(?:గంట|వరకు)", after))
            or (
                # One of several sets: "21-18, 19-21".
                high < 40
                and re.search(
                    r"\d-\d\d?, ?$|^, ?\d\d?-\d", before(m)[-8:] if re.search(r"\d, ?$", before(m)) else after
                )
            )
            or (
                high < 20
                and "." not in first + last
                and GOALS.search(near)
                and not COUNTED.match(after)
                and not HALVES.match(after)
            )
        ):
            return with_ending(f"{bent(self.value(first))} {self.value(last)}", m["suf"])
        else:
            said = self._numbers(first, last, halves=bool(HALVES.match(after)))
        return with_ending(said, m["suf"]) if m["suf"] else before_word(said, after, name=bool(years))

    def _in_english(self, m: Match) -> str:
        return " " + with_ending(self.english(int(m["n"])), m["suf"])

    def _among_english(self, m: Match) -> Said:
        """A number between Latin words: "iPhone 12 Pro Max", "Awards 2023"."""
        ahead_of, after = before(m), rest(m)
        if CODES.search(ahead_of) or not LATIN_BEFORE.search(ahead_of) or m[1][0] == "0" or re.match(r"[-–]\d", after):
            return None
        if LATIN_AFTER.match(after) or re.search(
            r"(?i)\b(?:iphone|galaxy|redmi|windows|android|ios|pixel|nord|note) $", ahead_of
        ):
            return with_ending(self.english(int(m[1])), m["suf"])
        if re.search(r"[A-Za-z]+ [A-Za-z]+ $", ahead_of) and not re.match(rf" ?[{D}]", after):
            return with_ending(self.english(int(m[1])), m["suf"])
        return None

    def _number(self, m: Match, *, name: bool = False) -> str:
        number, after, suf = m["a"], rest(m), m["suf"]
        plain, ahead_of = number.isdigit(), before(m)
        if plain and (
            (number in {"112", "911", "181", "139"} and CALLED.match(after))
            or (len(number) >= 4 and (CODES.search(ahead_of) or (len(number) == 4 and suf and CALLED.match(after))))
            or (len(number) == 5 and re.match(" (?:నంబర్|నెంబర్|నంబరు|నెంబరు) (?:గల )?(?:రైలు|ట్రైన్)", after))
            or (len(number) >= 9 and not number.endswith("000"))
            or (len(number) > 2 and number[0] == "0")
        ):
            return with_ending(self.groups(number), suf)
        as_year = plain and is_year(number) and not COUNTED.match(after)
        said = self.value(number, halves=bool(HALVES.match(after)), as_year=as_year)
        if suf:
            return with_ending(said, suf)
        name = name or as_year or LABEL.search(ahead_of) is not None
        if number == "1" and not ONE_OF.match(after):
            # "అన్‌లాక్ 1 నేపథ్యంలో" is a name, "ఊరికి 1 బడి" a count.
            name = name or (NAMED_WORD.search(ahead_of) is not None and not ENDED.search(ahead_of))
        return before_word(said, after, name=name)

    def _before_number(self, m: Match) -> Said:
        short, after = m[0], rest(m)
        if short == "గం.":
            return "గంటలకు" if not re.match(r" ?\d\d?[:.]\d\d", after) else ""
        if short in {"ఉ.", "సా.", "మ.", "రా.", "తె.", "ఉ", "సా"} and not re.match(r" ?\d\d?(?!\d)", after):
            return None
        return BEFORE[short]

    def _short(self, m: Match) -> str:
        last = not rest(m).strip() or rest(m).startswith("\n")
        return SHORTS[m[0]] + ("." if last and m[0].endswith(".") else "")

    def _lens(self, m: Match) -> Said:
        """The power of glasses, with its sign before or after it."""
        if not EYES.search(before(m)):
            return None
        return ("ప్లస్ " if "+" in (m[1], m[4]) else "మైనస్ ") + self.value(m[2] or m[3])
