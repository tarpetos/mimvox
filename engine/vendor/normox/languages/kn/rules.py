"""Kannada: a case ending behind the digits grows into the number word, and people have number words of their own."""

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
UNITS, PER, SCALES, MONEY, SHORTS, BEFORE = (
    DATA[name] for name in ("units", "per", "scales", "money", "shorts", "before_number")
)
MONTHS = json.loads((Path(__file__).parent / "cldr.json").read_text("utf-8"))["months"]


def either(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


# Letters of the script, without its digits.
K = r"\u0c80-\u0ce5\u0cf1-\u0cff\u200c\u200d"
W = rf"A-Za-z0-9{K}"
START, END = rf"(?<![{W}])", rf"(?![{W}])"
# A short form starts here, also right after a title or a comma: "ಶ್ರೀ.ಡಾ.".
FREE = rf"(?:(?<![{W}.])|(?<=ಡಾ\.)|(?<=ಪ್ರೊ\.)|(?<=ಶ್ರೀ\.))"
NB, NE = r"(?<!\d)(?<!\d[.,:/])", r"(?!\d|[.,:/]\d)"
# "1,077771" lacks a comma.
NUM = r"(?:\d{1,3}(?:,\d{2,3})*,\d{3}(?!\d)|\d{1,2},\d{5}(?![\d,])|\d+)(?:\.\d+)?"
TO = r" ?(?:-|–|—|−|to|ರಿಂದ) ?"

# Case endings behind a number or a unit. The first letter of most tells the kind of word they were written for:
# "ಐದರಲ್ಲಿ", "ಸಾವಿರದಲ್ಲಿ", "ಕೋಟಿಯಲ್ಲಿ", "ಮೀಟರ್‌ನಲ್ಲಿ". People do not always take the right one, so it is set anew.
LONG = (
    rf"ಲ್ಲ[ಿೂೇಾ][{K}]*|ಿಂದ(?!ನ)[{K}]*|ಷ್ಟ(?:[ುಿೂೇಾ]|ನ್ನ|ರ)[{K}]*|ೊಳಗ[{K}]*|ೊಂದಿಗ[{K}]*|ವರೆ?ಗ[{K}]*|ವರೆವಿಗೂ|ಂತೆ[{K}]*"
    rf"|ಂತಹ[{K}]*|ಂಥ[{K}]*|ಾಚೆ[{K}]*"
)
SPACED = (
    rf"(?!ನಲ್ಲಿ(?:ಗಳ|ಯ))[ರದಯನ](?:{LONG})|ರಂದ[ುೇೂ]|ರ|ವರೆಗ[{K}]*|ಕ್ಕ[{K}]*|ಗ[ೊೇ]|ಗಿಂತ[{K}]*|ಗಾಗಿ|[ರವಯ]?ನ್ನ[ುೂೇ][{K}]*"
    rf"|ಅನ್ನ[ುೂೇ]|ನೇ|ನೆ|ನೇದ[{K}]*|ನೇಯ[{K}]*|ನೆಯ(?!್)[{K}]*"
)
GLUED = rf"[ದಯನ]|ಕೆ(?!\.)|ಗಳ[{K}]*|[ೂೇ]|ಯಂದು|ದಂದು"
SUF = rf"(?:(?P<sp>\)? ?|-|\u200c)(?P<suf>(?:{SPACED}|(?<! )(?:{GLUED}))){END})?"
ENDED = SUF.removesuffix("?")
ORDINAL = re.compile("ನ[ೇೆ]")

DAY_OF_MONTH = r"(?:0?[1-9]|[12]\d|3[01])"
MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?"
    r"|Nov(?:ember)?|Dec(?:ember)?)\b\.?"
)
FULL = rf"(?:{either([*MONTHS, 'ಸೆಪ್ಟಂಬರ್', 'ಆಗಷ್ಟ್', 'ಅಗಷ್ಟ್', 'ಅಗಸ್ಟ್', 'ಎಪ್ರಿಲ್'])})(?<!ಮೇ(?=[{K}]))"
# "ಗ್ರಾ.ಪಂ." is a village council and no gram.
UNIT = rf"(?:{either(UNITS)})(?![A-Za-z\d²³]|\.? ?ಪಂ)"
PERS = rf"(?: ?/ ?(?P<per>{either(PER)}){END})?"
SCALE = rf"(?: ?(?P<scale>{either(SCALES)})(?![A-Za-z\d]))"
WORDS = rf"(?:{either(name for name in SCALES if name[0] > 'z' and name[-1] != '.')})"
AFTER = {"/-", "/=", "ರೂಪಾಯಿ", "ರುಪಾಯಿ"}
RUPEE = r"(?:ರೂಪಾಯಿ|ರುಪಾಯಿ|ರೂ\.|ರೂ|ರು\.|/-|/=)"
SIGNED = rf"(?:(?<![{W}.])(?<!\d )(?<!ಕೋಟಿ )(?<!ಲಕ್ಷ )(?<!ಸಾವಿರ )(?P<cur>{either(set(MONEY) - AFTER)})[ :]*)"
SPAN = rf"(?P<a>{NUM})(?:{TO}(?P<b>{NUM}))?"

# In front of these "2.5" is "ಎರಡೂವರೆ" and not "ಎರಡು ಪಾಯಿಂಟ್ ಐದು".
HALVES = re.compile(
    rf" ?(?:{WORDS}|ಕೆಜಿ|ಕೆ\.ಜಿ|ಕಿಲೋ(?!ಮೀ)|ಗಂಟೆ|ತಾಸು|ವರ್ಷ|ತಿಂಗಳ|ದಿನ|ಎಕರೆ|ಪಟ್ಟು|ಅಡಿ|ಇಂಚು|ಚಮಚ|ಕಪ್|ಟನ್|ಲೀಟರ್|ಕ್ವಿಂಟ|ಸೆಂಟ್ಸ್|ಗುಂಟೆ|ಮೈಲಿ)"
)
PARTS = {
    (1, 2): "ಅರ್ಧ", (1, 4): "ಕಾಲು", (3, 4): "ಮುಕ್ಕಾಲು", (1, 3): "ಮೂರನೇ ಒಂದು", (2, 3): "ಮೂರನೇ ಎರಡು",
    (1, 5): "ಐದನೇ ಒಂದು", (2, 5): "ಐದನೇ ಎರಡು", (3, 5): "ಐದನೇ ಮೂರು",
}  # fmt: skip
VULGAR = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "1/2": (1, 2), "1/4": (1, 4), "3/4": (3, 4)}

DAY = [("ರಾತ್ರಿ", 4), ("ಬೆಳಿಗ್ಗೆ", 12), ("ಮಧ್ಯಾಹ್ನ", 16), ("ಸಂಜೆ", 20), ("ರಾತ್ರಿ", 24)]
PART = (
    "(?:ಬೆಳಿಗ್ಗೆ|ಬೆಳಗ್ಗೆ|ಬೆಳಗಿನ|ಬೆಳಿಗ್ಗಿನ|ಬೆಳಗಿನ ಜಾವ|ಬೆಳಗಿನಜಾವ|ಮುಂಜಾನೆ|ನಸುಕಿನ|ನಸುಕಿನ ಜಾವ|ಪೂರ್ವಾಹ್ನ|ಮಧ್ಯಾಹ್ನ|ಮದ್ಯಾಹ್ನ|ಅಪರಾಹ್ನ|ಸಂಜೆ|ಸಾಯಂಕಾಲ"
    "|ಸಾಯಂಕಾಲದ|ರಾತ್ರಿ|ತಡರಾತ್ರಿ|ಮಧ್ಯರಾತ್ರಿ|ಮಧ್ಯಾಹ್ನದ|ಸಂಜೆಯ|ರಾತ್ರಿಯ|ಸಮಯ|ವೇಳೆ|ನಾಳೆ)"
)
AFTER_PART = re.compile(rf"(?<![{K}])(?:{PART}|(?:ಬೆ|ಮ|ಸಂ|ರಾ)\.)[ :,-]*(?:(?:ಸುಮಾರು|ಸರಿಯಾಗಿ|ಸರಿ ಸುಮಾರು|ಅಂದಾಜು|ಸಮಯ)[ :]*)?$")
ABOUT_TIME = re.compile(rf"ಗಂಟೆ|ಸಮಯ|(?<![{K}]){PART}")
NO_TIME = re.compile(
    r"^ ?(?:%|ರೂ|₹|ಡಾಲರ್|ಕೆಜಿ|ಕೆ\.ಜಿ|ಕಿಲೋ|ಕಿ\.ಮೀ|ಕಿಮೀ|ಮೀಟರ್|ಮಿ\.?ಮೀ|ಸೆಂ|ಅಡಿ|ಇಂಚು|ಲೀಟರ್|ಡಿಗ್ರಿ|°|ಪಾಯಿಂಟ್|ಅಂಕ|ಓವರ್|ಕೋಟಿ|ಲಕ್ಷ|ಸಾವಿರ"
    r"|ಮಿಲಿಯನ್|ಬಿಲಿಯನ್|ತೀವ್ರತೆ|ರಿಕ್ಟರ್|ಶತ|ಎಕರೆ|ಟನ್|km|kg)"
)
NOT_TIME = re.compile(r"(?:ತೀವ್ರತೆ|ರಿಕ್ಟರ್|ಶೇ\.?|ಶೇಕಡಾ?|ರೂ\.?|₹|Rs\.?|ಅಂಕ|ಚಿತ್ರ|ಆವೃತ್ತಿ)[ :]*$")
NUMBERED = r"(?:ಸಂಖ್ಯೆಯ?|ಸಂಖ್ಯೆಗೆ|ನಂಬರ್‌?|ನಂ\.?|ಸಂ\.?|[Nn]umber|[Nn]o\.?)"
CODES = re.compile(
    rf"(?i)(?<![{W}])(?:(?:otp|ಒಟಿಪಿ|pin(?: ?code)?|ಪಿನ್(?: ?ಕೋಡ್)?|ಪಾಸ್‌?ವರ್ಡ್|password|a/c|account|pnr|ಪಿಎನ್‌?ಆರ್|ಕೋಡ್|code"
    rf"|ಐಡಿ|id|passcode|utr|call|ಟೋಲ್ ?ಫ್ರೀ|ಸಹಾಯವಾಣಿ|ಹೆಲ್ಪ್‌?ಲೈನ್|ವಾಟ್ಸ್‌?(?:ಆ್ಯ|ಅ|ಆ)ಪ್|ಆಧಾರ್|ಖಾತೆ|ಸಂಪರ್ಕಿಸಿ)(?: ?{NUMBERED})?"
    # These are also bought, counted and priced: "ಟಿಕೆಟ್ 3300".
    r"|(?:order|ticket|tracking|ref|bill|ಆರ್ಡರ್|ಟಿಕೆಟ್|ಗ್ರಾಹಕ|ಬುಕಿಂಗ್|ದೂರು|ದೂರಿನ|ರಸೀದಿ|ಟ್ರ್ಯಾಕಿಂಗ್|ರೈಲು|ರೈಲಿನ|ಟ್ರೈನ್|ವಿಮಾನ|ಖಾತೆಯ"
    r"|ಆರ್\.? ?‌?ಆರ್\.?|R\.?R\.?|ಮೀಟರ್|ಅಕೌಂಟ್|ಕಾರ್ಡ್|ಪಾಲಿಸಿ|ನೋಂದಣಿ|ಕನ್ಸ್ಯೂಮರ್|ಅರ್ಜಿ|ಉಲ್ಲೇಖ|ಬಿಲ್|ಇನ್‌?ವಾಯ್ಸ್|ಸೀರಿಯಲ್|ರೋಲ್|ರಿಜಿಸ್ಟರ್|ಪಾಸ್‌?ಪೋರ್ಟ್"
    rf"|ಲೈಸೆನ್ಸ್|ಪರವಾನಗಿ|ಚೆಕ್|ಲೋನ್|ಗ್ಯಾಸ್|ಕನೆಕ್ಷನ್|ರೆಫರೆನ್ಸ್|ವಹಿವಾಟು|ಟ್ರಾನ್ಸಾಕ್ಷನ್|ಪ್ರವೇಶ) ?{NUMBERED})[ :.#(\-]*$"
)
PHONES = re.compile(
    rf"(?i)(?<![{W}])(?:ph|phone|mob|mobile|cell|contact|ಫೋನ್|ಪೋನ್|ಮೊಬೈಲ್|ಮೊಬೈಲ್‌|ದೂರವಾಣಿ|ಸಂಪರ್ಕ|ಮೊ|ಮೋ|ದೂ|ಫೋ)\.?"
    rf"(?: ?{NUMBERED})?[ :.#(\-]*$"
)
NUMBER_OF = re.compile(r"(?:ನಂಬರ್‌?|ನಂ\.?|(?<![A-Za-z])No\.?)[ :.#\-]*$")
RISEN = re.compile(" ?(?:ಏರಿ|ದಾಟಿ|ಇಳಿ|ಹೆಚ್ಚ|ತಲುಪಿ)")
TRAINS = re.compile(r"(?:ರೈಲು|ಟ್ರೈನ್|[Tt]rain)[ (]*$")
CALLED = re.compile(
    r" ?(?:ಸಂಖ್ಯೆಗೆ |ನಂಬರ್‌?ಗೆ |ನಂಬರ್ ?ಗೆ |ಸಹಾಯವಾಣಿ(?:ಗೆ)? |ತುರ್ತು |ತಕ್ಷಣ |ಕೂಡಲೇ )?"
    r"(?:ಕರೆ|ಕಾಲ್|ಡಯಲ್|ಫೋನ್(?!\u200c? ?ಪೇ)|ಸಂಪರ್ಕಿಸ|ಸಹಾಯವಾಣಿ|ಹೆಲ್ಪ್‌?ಲೈನ್|ಟೋಲ್)"
)
VERSES = re.compile(
    "(?:ಯೋಹಾನ|ಮತ್ತಾಯ|ಮಾರ್ಕ|ಲೂಕ|ಕೃತ್ಯ|ರೋಮಾ|ಕೊರಿಂಥ|ಗಲಾತ್ಯ|ಎಫೆಸ|ಫಿಲಿಪ್ಪಿ|ಕೊಲೊಸ್ಸ|ಥೆಸಲೊನೀಕ|ತಿಮೊಥೆಯ|ತಿಮೊಥಿ|ಇಬ್ರಿಯ|ಯಾಕೋಬ|ಪೇತ್ರ|ಪ್ರಕಟನೆ|ಆದಿಕಾಂಡ"
    rf"|ವಿಮೋಚನಕಾಂಡ|ಧರ್ಮೋಪದೇಶಕಾಂಡ|ಕೀರ್ತನೆ|ಜ್ಞಾನೋಕ್ತಿ|ಪ್ರಸಂಗಿ|ಯೆಶಾಯ|ಯೆರೆಮೀಯ|ದಾನಿಯೇಲ|ಅಧ್ಯಾಯ|ಬೈಬಲ್|ಗೀತೆ|ಗೀತಾ|ಸೂರಾ|ಶ್ಲೋಕ)[{K}]*[ .,(]*$"
)
CRICKET = re.compile(r"ರನ್|ವಿಕೆಟ್|ಓವರ್|ಇನ್ನಿಂಗ್ಸ್|ಸ್ಕೋರ್|ಆಲೌಟ್|ಬ್ಯಾಟಿಂಗ್|(?i:score|over|wicket)")
MARKS = re.compile(r"(?i)ಅಂಕ|ರೇಟಿಂಗ್|ಪರೀಕ್ಷೆ|ಮಾರ್ಕ್ಸ್|ಸ್ಟಾರ್|marks|rating|score")
GOALS = re.compile("ಗೋಲ್|ಗೋಲು|ಗೆಲು|ಗೆದ್ದ|ಜಯ|ಸೋಲ|ಸೋತ|ಮುನ್ನಡೆ|ಸಮಬಲ|ಡ್ರಾ|ಸರಣಿ|ಸೆಟ್|ಅಂತರ|ಪಂದ್ಯ|ಟೆನಿಸ್|ಮಣಿಸಿ|ಸೋಲಿಸಿ")
COUNTED = re.compile(rf" ?(?:ದಿನ|ವರ್ಷ|ಗಂಟೆ|ನಿಮಿಷ|ತಿಂಗಳ|ವಾರ|ಜನ|ಮಂದಿ|ಬಾರಿ|ಸಲ|{WORDS}|ರೂ|ಸೆಕೆಂಡ್|ಓವರ್|ಪಂದ್ಯಗಳ|ರನ್|ತರಗತಿ)")
DATED = re.compile(
    r"(?i)(?:ದಿನಾಂಕ|ದಿ\.?|ದಿ:|ತಾ\.|ತಾರೀಖು|ತಾರೀಕು|ಸೋಮವಾರ|ಮಂಗಳವಾರ|ಬುಧವಾರ|ಗುರುವಾರ|ಶುಕ್ರವಾರ|ಶನಿವಾರ|ಭಾನುವಾರ|date|dt\.?)[ :,(.]*$"
)
MEASURE = re.compile(r" ?(?:ಕಪ್|ಚಮಚ|ಟೀ|ಟೇಬಲ್|ಕೆಜಿ|ಕೆ\.ಜಿ|ಕಿಲೋ|ಲೀಟರ್|ಲೀ|ಇಂಚು|ಗಂಟೆ|ಎಕರೆ|ಭಾಗ|ಲೋಟ|ಪಾವು|ಸೇರು|tsp|tbsp|cup|kg|ltr|inch)")

# What has a day: "ಮದುವೆ 8/12", "ಪಾವತಿಸಿದ್ದು 8/12".
EVENTS = re.compile(
    "ಪಾವತಿ|ಕಟ್ಟಿದ್ದು|ಕಟ್ಟಬೇಕು|ಕೊನೆ|ಗಡುವು|ಮದುವೆ|ಎಂಗೇಜ್|ನಿಶ್ಚಿತಾರ್ಥ|ಗೃಹಪ್ರವೇಶ|ಎಕ್ಸಾಂ|ಎಕ್ಸಾಮ್|ಪರೀಕ್ಷೆ|ರಜೆ|ಡೇಟ್|ನಾಳೆ|ನಾಡಿದ್ದು|ಇವತ್ತು|ಮೀಟಿಂಗ್|ಸಭೆ|ಅಪಾಯಿಂಟ್|ಮುಂದಿನ"
    "|ಬರ್ತ್‌?ಡೇ|ಹುಟ್ಟುಹಬ್ಬ|ಹುಟ್ಟಿದ|ಫಂಕ್ಷನ್|ಪ್ರಯಾಣ|ರಿಲೀಸ್|ಬಿಡುಗಡೆ|ಡೆಲಿವರಿ|ಬೆಳಿಗ್ಗೆ|ಬೆಳಗ್ಗೆ|ಸಂಜೆ|ರಾತ್ರಿ|ಜಾತ್ರೆ|ಹಬ್ಬ|ಚೆಕ್ ?ಇನ್|ಚೆಕ್ ?ಔಟ್"
    "|ವ್ಯಾಲಿಡ್|ಅವಧಿ|ಬಿಲ್|ಇಂಟರ್ವ್ಯೂ|ಸಂದರ್ಶನ"
)
PLACES = re.compile(
    r"(?:ಮನೆ|ನಂ\.?|ನಂಬರ್‌?|ಸಂಖ್ಯೆ|ಸೈಟ್|ಪ್ಲಾಟ್|ಫ್ಲಾಟ್|ಡೋರ್|ಸರ್ವೆ|ಕ್ರಾಸ್|ಮೇನ್|ಬ್ಲಾಕ್|ವಾರ್ಡ್|ಬಿಪಿ|ಸ್ಕೋರ್|ಅಂಕ|ಸೈಜ್|ಅಳತೆ|[Nn]o\.?|#)[ :.]*$"
)
BELOW_NOUGHT = re.compile(
    r"(?i)ತಾಪ|ಉಷ್ಣಾಂಶ|ಟೆಂಪರೇಚರ್|ಚಳಿ|ಹೊರಗೆ|ಹೊರಗಡೆ|ಶೀತ|ಹಿಮ|ಫ್ರೀಜರ್|ಡಿಗ್ರಿ|°|ಶೂನ್ಯ|ಕಣ್ಣ|ಗಣ್ಣ|ಕನ್ನಡಕ|ಲೆನ್ಸ್|ಪವರ್|ಬ್ಯಾಲೆನ್ಸ್|ನೆಗೆಟಿವ್|ಋಣಾತ್ಮಕ|ಅಕ್ಷಾಂಶ|ರೇಖಾಂಶ"
    r"|temp|balance|power|=|[-−]\d[\d.]* ?(?:ರಿಂದ|ಇಂದ|to|ಮತ್ತು|,) ?$"
)
FERTILIZER = re.compile(r"(?i)ಗೊಬ್ಬರ|ಎನ್‌?\.?ಪಿ‌?\.?ಕೆ|npk|ಕಾಂಪ್ಲೆಕ್ಸ್|ಯೂರಿಯಾ|ಪೊಟ್ಯಾಷ್|ಎಕರೆ|@|ಸಿಂಪ|ಅನುಪಾತ|ಪ್ರಮಾಣದಲ್ಲಿ")
SECTIONS = re.compile(r"(?i)(?:ಸೆಕ್ಷನ್|ಕಲಂ|ಐಪಿಸಿ|ಐ\.ಪಿ\.ಸಿ\.?|section|sec\.|ipc)[ :]*(?:[\d(][\d(), ]*(?:ಮತ್ತು |ಹಾಗೂ )?)?$")
STARTS = re.compile(" ?(?:ಸರಿಯಾಗಿ )?(?:ಆರಂಭ|ಪ್ರಾರಂಭ|ಶುರು|ಹೊರಡ|ಹೊರಟ|ಬರ್ತ|ಬರುತ್ತ|ಬಂದ|ತಲುಪ|ಮುಗಿಯ|ಮುಗಿದ|ನಡೆಯ|ಪ್ರಸಾರ|ಸಭೆ|ಮೀಟಿಂಗ್|ಎದ್ದ|ಏಳ)")

PEOPLE = {1: "ಒಬ್ಬ", 2: "ಇಬ್ಬರು", 3: "ಮೂವರು", 4: "ನಾಲ್ವರು", 5: "ಐವರು"}
ADJECTIVES = rf"(?: (?:{either(DATA['adjectives'])}))?"
PERSONS = re.compile(
    rf" ?{ADJECTIVES}{ADJECTIVES} ?(?:{either(DATA['people'])}|(?!(?:{either(DATA['things_in_ru'])}){END})"
    # "ರೈತರು", "ರೈತರನ್ನು", "ರೈತರಿಗೆ": of things only those of the list end so.
    rf"(?:[{K}]{{3,}}(?<=[ಕತಯರಗಥಣಜವ])ರು{END}))"
)
PERSON = re.compile(rf"{ADJECTIVES}{ADJECTIVES} (?:{either(DATA['person'])}){END}")

LETTERS = "ಎ|ಬಿ|ಸಿ|ಡಿ|ಇ|ಎಫ್|ಜಿ|ಎಚ್|ಹೆಚ್|ಐ|ಜೆ|ಕೆ|ಎಲ್|ಎಂ|ಎನ್|ಒ|ಓ|ಪಿ|ಕ್ಯೂ|ಆರ್|ಎಸ್|ಟಿ|ಯು|ವಿ|ಡಬ್ಲ್ಯೂ|ಎಕ್ಸ್|ವೈ|ಝಡ್|ಜೆಡ್"
# Names whose number is said in English.
NAMED = (
    "ನ್ಯೂಸ್|ಕೋವಿಡ್|ಕೊವಿಡ್|ಕೋವಿಡ್‌|ಅಂಡರ್|ಅಂಡರ್‌|ಐಫೋನ್|ಐಫೋನ್‌|ಐಪ್ಯಾಡ್|ಗ್ಯಾಲಕ್ಸಿ|ವಿಂಡೋಸ್|ಆಂಡ್ರಾಯ್ಡ್|ಟಿವಿ|ಚಾಪ್ಟರ್|ಟೈಪ್"
    "|[Cc]ovid|COVID|i[Pp]hone|iPad|Galaxy|Windows|Android|TV|News|Type|Class|Unit|Chapter|Season|Under|Bigg Boss"
)
ROMAN = r"(X{0,3}(?:IX|IV|V?I{0,3}))"
SUM = {
    "+": "ಪ್ಲಸ್", "-": "ಮೈನಸ್", "−": "ಮೈನಸ್", "–": "ಮೈನಸ್", "x": "ಇಂಟು", "X": "ಇಂಟು", "×": "ಇಂಟು", "*": "ಇಂಟು",
    "/": "ಭಾಗಿಸು", "÷": "ಭಾಗಿಸು", "=": "ಸಮ",
}  # fmt: skip
EYES = re.compile("ಕಣ್ಣ|ಕನ್ನಡಕ|ಗಣ್ಣ|ಲೆನ್ಸ್|ಪವರ್|ದೃಷ್ಟಿ")
NEXT_INITIAL = re.compile(rf" ?[{K}]{{1,5}}\.(?!\d)")
# These are also the first letters of names: "ಕು. ವೆಂ. ಪುಟ್ಟಪ್ಪ".
TITLES = {"ಮಿ.", "ಪಂ.", "ಚಿ.", "ಕು.", "ಲೆ.", "ಕ್ಯಾ.", "ಲಿ.", "ಕಂ."}


def rest(m: Match) -> str:
    return m.string[m.end() : m.end() + 60]


def before(m: Match) -> str:
    return ahead(m.string, m.start())


def bend(word: str, suf: str | None) -> str:
    """The word with the case ending that belongs to its last sound, whatever kind of word it was written for."""
    if not suf:
        return word
    last = word[-1]
    kind = "u" if last == "ು" else "c" if last in "್ಂ" else "i" if "\u0cbe" <= last <= "\u0ccc" else "a"
    stem = word[:-1] if kind == "u" else word + "\u200c" * (last == "್")
    if ORDINAL.match(suf):
        return stem + "ಯ" * (kind == "i") + re.sub("^ನೇಯ", "ನೆಯ", suf)
    if suf[0] in "ೂೇ":
        return stem + {"u": "", "a": "ವ", "i": "ಯ", "c": ""}[kind] + suf if kind != "c" else word[:-1] + suf
    if suf.startswith("ಗಳ"):
        return word + "\u200c" * (last == "್") + suf
    if accusative := re.match("[ರವಯಅ]?(ನ್ನ.*)", suf):
        return {"u": stem, "a": f"{word}ವ", "i": f"{word}ಯ", "c": f"{word} ಅ"}[kind] + accusative[1]
    if dative := re.match("(?:ಕ್ಕ|ಗ|ಕ(?=ೆ$))(.*)", suf):
        return stem + ("ಕ್ಕ" if kind in "ua" else "ಗ") + dative[1]
    own = {"u": "ರ", "a": "ದ", "i": "ಯ", "c": "ನ"}[kind]
    if (until := suf.removeprefix(suf[0]) if suf[0] in "ರದಯನ" else suf).startswith("ವರ"):
        return stem + ("" if kind == "c" else own) + until
    return stem + own + suf[1:]


def tail(said: str, m: Match) -> str:
    """The words with the ending behind the digits. One behind a bracket goes into it: "(ಡಿ.4)ರಂದು"."""
    return bend(said, m["suf"]) + ")" * ((m["sp"] or "").startswith(")"))


def month(name: str) -> int:
    name = name.rstrip(".")
    return DATA["months"][name.lower()[:3]] if name[0].isascii() else DATA["own_months"][name]


def always(said: str) -> Callable[[Match], Said]:
    return lambda _m: said


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:ಬೆಳಿಗ್ಗೆ|ಬೆಳಗ್ಗೆ|ಮಧ್ಯಾಹ್ನ|ಸಂಜೆ|ರಾತ್ರಿ)[^\\s\\d]*"
TO_WORD, HOURLY = "ರಿಂದ|ಇಂದ", "ಬಸ್|ರೈಲು|ವಿಮಾನ|ಫ್ಲೈಟ್"
WEEKDAYS = "ಸೋಮ|ಮಂಗಳ|ಬುಧ|ಗುರು|ಶುಕ್ರ|ಶನಿ|ಭಾನು"


class Rules(Steps):
    signs = {0xCE6 + digit: str(digit) for digit in range(10)} | {0x2009: " "}

    def steps(self) -> Iterable[Step]:
        yield (
            r"(?<![^\s(:،,])([+−–-])\s?(\d{1,2}[.]\d\d?)(?![\d.])|(?<![\d.,/])(\d{1,2}[.]\d\d?)([+−–-])(?!\s?\d)",
            self.lens,
        )
        yield (
            r"(?<![\w@.-])[\w-]+(?:\.[\w-]+)*\.(?:com|in|org|net|gov|edu|io|co)\b(?:/\S*)?|(?<!\w)@[\w\u0c80-\u0cff\u200c\u200d]+",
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
        yield r"(?<![\w+])(?:\+|00)(\d{1,3})[ -]?((?:\d[ -]?){8,11}\d)(?!\d)", self._abroad
        yield (
            (
                r"(?<![\w,-])(?<!\d\.)(?P<a>[6-9]\d{4}[ -]\d{5}|[6-9]\d{2}[ -]\d{3}[ -]\d{4}|[6-9]\d{3}[ -]\d{6}"
                r"|[6-9]\d{3}[ -]\d{3}[ -]\d{3}"
                r"|\(?0\d{2,4}(?:\)[ -]?|[ -])(?:\d{6,8}|\d{3,4}[ -]\d{4})"
                r"|1[89]00(?:[ -]?\d{3,4}){2}|1800[ -]\d{2,4}[ -]\d{2,4}"
                r"|0[6-9]\d{9}|\d{4}(?:[ -]\d{4}){2,3})"
                rf"(?!\d){SUF}"
            ),
            lambda m: tail(self.groups(m["a"]), m),
        )
        yield (
            rf"{START}([A-Z]{{2}})[ -]?(\d\d?)[ -]?([A-Z]{{1,3}})[ -]?(\d{{4}}){END}",
            lambda m: f"{m[1]} {self.count(int(m[2]))} {m[3]} {self.digits(m[4])}",
        )
        yield (
            r"(?<![\w*#])\*\d{1,4}(?:\*\d+)*#(?!\w)",
            lambda m: " ".join({"*": "ಸ್ಟಾರ್", "#": "ಹ್ಯಾಶ್"}.get(sign) or self.digits(sign) for sign in m[0]),
        )
        yield (
            r"(?<![\w.,/-])\d{3,5}(?:[ -]\d{2,5}){1,4}(?![\w/-]|[.,]\d)",
            lambda m: self.groups(m[0]) if CODES.search(before(m)) or PHONES.search(before(m)) else None,
        )
        # "OD123456", "XX1234" and "****1234"
        yield r"(?:(?<=[A-Z]{2})\d{5,}|(?<=[Xx*]{2})\d{3,6})(?!\w|[.,]\d)", lambda m: self.digits(m[0])
        # A postcode after the name of the town.
        yield (
            rf"(?<=[{K}])( ?[-–,] ?| )(5[6-9]\d ?\d{{3}})(?<!000)(?!\d|[.,]\d| ?(?:{WORDS}|{RUPEE}|ಜನ|ಮಂದಿ)|[{K}])",
            lambda m: (m[1] if " " in m[1] else " ") + self.digits(m[2]),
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
            rf"{START}(?P<mon>{MONTH}) (?P<d>\d\d?)(?:st|nd|rd|th)?(?![\d:.])(?:,? (?P<y>(?:19|20)\d\d)(?!\d))?{SUF}",
            self._named_date,
        )
        # The month in words with a hyphen or a comma behind it: "ಏಪ್ರಿಲ್-01-2022".
        yield (
            rf"(?<=[{K}])[-,](?P<d>\d\d?)[-,](?P<y>(?:19|20)\d\d)(?![\d-]){SUF}",
            lambda m: tail(f" {self.count(int(m['d']))}, {self.count(int(m['y']))}", m),
        )
        # Where and when the news is from, at the start of a line: "ಕುಷ್ಟಗಿ ಜ 28", "ಬೆಂಗಳೂರು ಡಿ 3 :".
        yield (
            (
                rf"(?m)^(?!ವಿಟಮಿನ್)([{K}]{{3,}}[ :,]{{1,2}})(ಜ|ಫೆ|ಮಾ|ಏ|ಜೂ|ಜು|ಸೆ|ಡಿ|(?:ಆ|ಅ|ನ)(?= {DAY_OF_MONTH} ?[:–-]))"
                rf"(?= {DAY_OF_MONTH}(?!\d|[.,/]\d))"
            ),
            lambda m: f"{m[1]}{MONTHS[month(m[2]) - 1]}",
        )
        # "ಮಾರ್ಚ್.5ಕ್ಕೆ", "ಸೆ .15-"
        yield rf"{START}({FULL})\.(?={DAY_OF_MONTH}(?!\d|[.,]\d))", lambda m: m[1]
        yield (
            (
                rf"(?:(?<=[,(:] )|(?<=[,(:]))(ಜ|ಫೆ|ಮಾ|ಏ|ಮೇ|ಜೂ|ಜು|ಆ|ಸೆ|ಅ|ನ|ಡಿ)(?: \.(?={DAY_OF_MONTH} ?[-:–])"
                rf"|(?=-{DAY_OF_MONTH} ?(?:[:)–-]|ರಂದು))|(?=,{DAY_OF_MONTH} ?[:)–-])"
                rf"|(?=,{DAY_OF_MONTH},(?:19|20)\d\d(?!\d)))"
            ),
            self._short_month,
        )
        yield rf"{START}(ಜ|ಫೆ|ಮಾ|ಏ|ಜೂ|ಜು|ಆ|ಸೆ|ಅ|ನ|ಡಿ)(?=,{DAY_OF_MONTH},(?:19|20)\d\d(?!\d))", self._short_month
        # A month of one or two letters: "ಆ.15ರಂದು", "ಡಿ. 2020".
        yield (
            rf"{FREE}({either(DATA['own_months'])})\.(?= ?(?:{DAY_OF_MONTH}(?!\d|[.,]\d)|(?:19|20)\d\d(?!\d)))",
            self._short_month,
        )
        yield (
            (
                r"(?:(?<=[,(:] )|(?<=[,(])|(?<=\n)|^)(ಜ|ಫೆ|ಮಾ|ಏ|ಜೂ|ಜು|ಆ|ಸೆ|ಅ|ನ|ಡಿ)"
                rf"(?= {DAY_OF_MONTH} ?(?:[-:,)(–]|$|ರಂದು))"
            ),
            self._short_month,
        )
        yield (
            rf"{START}(?:{either(name for name in DATA['own_months'] if len(name) > 3)})\.(?=[ ,)]|$)",
            lambda m: MONTHS[month(m[0]) - 1],
        )

    def _times(self) -> Iterable[Step]:
        yield rf"{NB}(?P<a>\d{{1,3}}):(?P<b>\d{{1,3}})(?:-(?P<c>\d{{1,3}}))?(?![\d:]){SUF}", self._verse
        yield (
            r"(?<![\d.,:/])\d\d?(?::\d\d?){2,3}(?![\d:.])",
            lambda m: (
                " ".join(self.count(int(part)) for part in m[0].split(":"))
                if len(set(m[0].split(":"))) == 1 or FERTILIZER.search(before(m)[-40:] + rest(m)[:25])
                else None
            ),
        )
        yield (
            rf"{NB}(\d\d?):([0-5]\d):([0-5]\d)(?![\d:.]){SUF}",
            lambda m: tail(f"{self.count(int(m[1]))} ಗಂಟೆ {self.count(int(m[2]))} ನಿಮಿಷ {self.count(int(m[3]))} ಸೆಕೆಂಡ್", m),
        )
        yield (
            rf"{NB}(\d\d?):([0-5]\d)\.(\d\d?)(?![\d:.])(?: ನಿಮಿಷ(?:ಗಳ)?(?P<suf>ದಲ್ಲಿ|ಲ್ಲಿ)?{END})?",
            lambda m: (
                f"{self.count(int(m[1]))} ನಿಮಿಷ {self.value(f'{int(m[2])}.{m[3]}')} "
                f"{bend('ಸೆಕೆಂಡ್', 'ನಲ್ಲಿ' if m['suf'] else '')}"
            ),
        )
        yield (
            rf"{START}(?P<part>ಬೆ|ಮ|ಸಂ|ರಾ)\.(?= ?\d\d?(?:[.:]\d\d)?(?: ?ಗಂ|(?<=[.:]\d\d)|ಕ್ಕೆ|ರಿಂದ))",
            lambda m: {"ಬೆ": "ಬೆಳಿಗ್ಗೆ", "ಮ": "ಮಧ್ಯಾಹ್ನ", "ಸಂ": "ಸಂಜೆ", "ರಾ": "ರಾತ್ರಿ"}[m["part"]],
        )
        hour = r"(?: ?(?P<word>ಗಂಟೆ|ಘಂಟೆ|ಗಂ\.|ಗಂ(?=[ ,]|$)))"
        half = (
            rf"(?: ?(?P<half>[AaPp](?:\.[Mm]\.?|[Mm](?![A-Za-z]))|[ಎಪ]ಿ?[.,]? ?(?:ಎಂ|ಎಮ್?)"
            rf"(?:\.(?=\S| ?[{K}])|(?=(?:ಗೆ|ಕ್ಕೆ|[ರನ]ಿಂದ)?{END}))))"
        )
        yield rf"{NB}(?P<h>\d\d?)-(?P<mi>[0-5]\d)(?P<dot>)(?P<half>(?!))?{hour}{SUF}", self._time
        yield rf"{NB}(?P<h>\d\d?)-(?P<mi>00|15|30|45)(?P<dot>)(?P<word>(?!))?{half}{SUF}", self._time
        yield (
            (
                rf"{NB}(?P<h>\d\d?)(?:(?P<dot>[:.]) ?(?P<mi>\d\d))?(?![\d:]|\.\d)"
                rf"{half}?{hour}?{SUF}"
            ),
            self._time,
        )

    def _sums(self) -> Iterable[Step]:
        yield (
            rf"(?<![\d,.])(?P<a>\d{{2,3}}(?:,\d{{2,3}})+)(?!\d|,\d){SUF}",
            lambda m: (
                tail(", ".join(self.count(int(part)) for part in m["a"].split(",")), m)
                if SECTIONS.search(before(m))
                else None
            ),
        )
        yield (
            rf"(?<![{W}<>=/-])([<>]) ?({NUM})(%?)(?![{W}<>/.-])",
            lambda m: f"{'ಶೇಕಡಾ ' * bool(m[3])}{bend(self.value(m[2]), 'ಕ್ಕಿಂತ')} {'ಹೆಚ್ಚು' if m[1] == '>' else 'ಕಡಿಮೆ'}",
        )
        yield r"(?<![\d/])24 ?[/xX×*] ?7(?![\d/])", always("ಇಪ್ಪತ್ತನಾಲ್ಕು ಬೈ ಏಳು")
        yield rf"{NB}{NUM}(?: ?[-+−–xX×*/÷] ?{NUM}){{1,9}} ?=(?: ?{NUM})?", self._sum
        yield rf"{NB}{NUM}(?: ?[+÷] ?{NUM})+{NE}", self._sum

    def _money(self) -> Iterable[Step]:
        yield (
            rf"(?<![{W}.])[-−](?=(?:₹|ರೂ\.?|Rs\.?) ?\d)",
            lambda m: "ಮೈನಸ್ " if BELOW_NOUGHT.search(before(m)[-40:]) else None,
        )
        yield (
            (
                rf"{SIGNED}(?P<a>{NUM})(?:{TO}(?:₹|Rs\.?|ರೂ\.?)? ?(?P<b>{NUM}))?(?:{SCALE}|(?!\d))"
                rf"(?: ?(?P<cur2>{RUPEE})(?=$|[^{K}]|ಗ))?{PERS}{SUF}"
            ),
            self._price,
        )
        yield rf"{NB}(?P<cur>(?!))?{SPAN}{SCALE}? ?(?P<cur2>{either(MONEY)})(?![A-Za-z]){PERS}{ENDED}", self._price
        yield (
            (
                rf"{NB}(?P<cur>(?!))?{SPAN}{SCALE}? ?(?P<cur2>{either(MONEY)})(?![A-Za-z])"
                rf"(?:(?<=[-=.$€£])|{END}){PERS}{SUF}"
            ),
            self._price,
        )
        # Money whose number is a word: "ಐದು ಸಾವಿರ ರೂ.ಗಳ".
        yield rf"{FREE}(?:ರೂ\.|ರು\.|₹){ENDED}", lambda m: bend("ರೂಪಾಯಿ", m["suf"])
        yield rf"{FREE}(?:ರೂ\.|ರು\.)(?! ?\d)", lambda m: self._stop(m, "ರೂಪಾಯಿ")
        yield rf"(?:(?<=ಕೋಟಿ )|(?<=ಲಕ್ಷ )|(?<=ಸಾವಿರ )|(?<=ನೂರು ))ರೂ{END}", always("ರೂಪಾಯಿ")

    def _parts(self) -> Iterable[Step]:
        yield (
            rf"{START}([248]) ?(?:K|ಕೆ)(?= (?:ವಿಡಿಯೋ|ಟಿವಿ|ಡಿಸ್‌?ಪ್ಲೇ|ರೆಸ|HD|UHD|TV|[Vv]ideo))",
            lambda m: self.english(int(m[1])) + " ಕೆ",
        )
        yield rf"(?<=[Ff]orm )([1-9])([A-H]){END}", lambda m: f"{self.english(int(m[1]))} {m[2]}"
        yield r"(?<![\d-])(\d)-(\d)-(\d)(?![\d-])", lambda m: "-".join(self.count(int(n)) for n in m.groups())
        yield rf"{NB}(\d{{1,2}})(?: (1/2|1/4|3/4)| ?([½¼¾]))(?![\d/])", self._mixed
        yield "[½¼¾]", lambda m: PARTS[VULGAR[m[0]]]
        yield (
            r"(?<![\d/])\d{1,3}(?:/\d{1,3}){2,}(?![\d/])",
            lambda m: ", ".join(self.count(int(n)) for n in m[0].split("/")),
        )
        yield (
            rf"{NB}(\d\.\d) ?/ ?(5|10)(?![\d/]|\.\d)",
            lambda m: f"{bend(self.count(int(m[2])), 'ಕ್ಕೆ')} {self.value(m[1])}",
        )
        yield rf"(?<=\d)/(?=[A-Za-z{K}])", always(" ")
        yield rf"{NB}(?P<a>\d{{1,4}}) ?/ ?(?P<b>\d{{1,4}})(?![\d/]|[.,]\d|[A-Za-z]){SUF}", self._slash

    def _units(self) -> Iterable[Step]:
        yield (
            r"(?<![\d.,])(\d) ?['’′] ?(\d\d?) ?(?:\"|”|″|''|’’)?(?!\d)",
            lambda m: f"{self.count(int(m[1]))} ಅಡಿ {self.count(int(m[2]))} ಇಂಚು",
        )
        yield (
            rf"{NB}({NUM}) ?[xX×*] ?({NUM})(?: ?[xX×*] ?({NUM}))?(?!\d)",
            lambda m: " ಬೈ ".join(self.value(size) for size in m.groups() if size),
        )
        minus = rf"(?P<minus>(?<![{W}])[-−–])?"
        number = rf"(?<![A-Za-z])(?<!\d)(?<!\d[.,:/]){minus}{SPAN} ?(?P<u>{UNIT})"
        yield rf"{number}{PERS}{ENDED}", self._unit
        yield rf"{number}(?:(?<=[\"”″%٪％°º.])|{END}){PERS}{SUF}", self._unit
        latin = either(name for name in SCALES if name[0] < "z" or name[-1] == ".")
        yield rf"(?<![A-Za-z\d])(?<!\d[.,]){SPAN} ?(?P<scale>{latin})(?![A-Za-z\d]){PERS}{SUF}", self._scaled

    def _labels(self) -> Iterable[Step]:
        # "2N/3D" is a tour of so many nights and days.
        yield (
            rf"{START}(\d\d?) ?([ND]) ?[/-]? ?(\d\d?) ?(?!\2)([ND]){END}",
            lambda m: " ".join(
                f"{self.count(int(n))} {'ರಾತ್ರಿ' if name == 'N' else 'ಹಗಲು'}"
                for n, name in (m.group(1, 2), m.group(3, 4))
            ),
        )
        yield rf"{START}([2-6]) ?(?:G|ಜಿ){END}", lambda m: self.english(int(m[1])) + " ಜಿ"
        yield rf"{START}([23]) ?-?(?:D|ಡಿ){END}", lambda m: self.english(int(m[1])) + " ಡಿ"
        yield rf"{START}([1-6]) ?(?:BHK|bhk|Bhk|ಬಿಎಚ್‌?ಕೆ|ಬಿಹೆಚ್‌?ಕೆ){END}", lambda m: self.english(int(m[1])) + " ಬಿಎಚ್‌ಕೆ"
        yield (
            rf"{START}(?:T|ಟಿ|(?P<word>ಟ್ವೆಂಟಿ))[ -]?20(?!\d)(?P<more>i|I)?",
            lambda m: f"{m['word'] or 'ಟಿ'} ಟ್ವೆಂಟಿ" + " ಐ" * bool(m["more"]),
        )
        # "HbA1c", "B2B", "Mg2Si"
        yield (
            rf"{START}[A-Za-z]{{1,12}}[1-9](?=[A-Za-z])(?:[A-Za-z]+[1-9])*[A-Za-z]*{END}",
            lambda m: re.sub(r"\d", lambda digit: f" {self.english(int(digit[0]))} ", m[0]).strip(),
        )
        yield (
            rf"{START}([A-Z]|{LETTERS})-?([1-9]\d?)(?!\d|[.,]\d|[ರನಕ](?![{K}]))",
            lambda m: f"{m[1]} {self.english(int(m[2]))}",
        )
        yield (
            (
                rf"(?:{START}(?P<name>{NAMED}))[ -]?(?P<n>[1-9]\d?)"
                rf"(?![\d.,]\d|\d|%| ?(?:{WORDS}|{RUPEE}|ವರ್ಷ|ಜನ|ಮಂದಿ))"
                rf"(?!{ENDED})"
            ),
            lambda m: f"{m['name']} {self.english(int(m['n']))}",
        )
        yield rf"(?<=[A-Za-z] )({NUM})(?= [A-Za-z]{{3,}} [A-Za-z])", self._in_english

    def _counts(self) -> Iterable[Step]:
        yield rf"(?<=[A-Za-z{K}])[-–](?P<a>\d+)(?![\d-]|[.,]\d){SUF}", lambda m: " " + self._number(m)
        yield (
            rf"(?<!\d)(?P<a>\d+(?:\.\d+){{2,}})(?!\d){SUF}",
            lambda m: tail(
                (", " if VERSES.search(before(m)) else " ಪಾಯಿಂಟ್ ").join(self.value(n) for n in m["a"].split(".")), m
            ),
        )
        # "4.ಶುಲ್ಕ" in a list
        yield rf"(?<![\w.,:/-])(\d\d?)\.(?=[{K}]{{3}})", lambda m: f"{self.count(int(m[1]))}. "
        yield rf"{NB}(?P<a>{NUM})(?P<to>{TO})(?P<b>{NUM}){NE}(?!-\d){SUF}", self._spread
        yield (
            r"(?<!\d)(\d{1,2}):(\d{1,2})(?!\d)",
            lambda m: f"{bend(self.count(int(m[1])), 'ಕ್ಕೆ')} {self.count(int(m[2]))}",
        )
        yield rf"(?<![{W}.])[-−](?P<a>{NUM})(?![\d-]){SUF}", self._minus
        yield (
            rf"(?<![{W}.])\+(?=\d{{1,2}}(?!\d))",
            lambda m: "ಪ್ಲಸ್ " if BELOW_NOUGHT.search(before(m)[-40:]) else None,
        )
        yield r"#(?=\d+(?!\w))", always("ನಂಬರ್ ")
        yield rf"(?<!\d)(?<!\d,)(?P<a>{NUM})\+(?!\d){SUF}", lambda m: f"{self._number(m)} ಪ್ಲಸ್"
        yield (
            rf"{NB}(?P<n>\d{{1,3}})(?:st|nd|rd|th)(?![A-Za-z]){SUF}",
            lambda m: bend(self.count(int(m["n"])), m["suf"] or ("" if re.match(f" ?{FULL}", rest(m)) else "ನೇ")),
        )
        yield rf"(?P<a>{NUM}){NE}{SUF}", self._number
        yield rf"(?P<a>\d+){SUF}", self._number

    def _shorts(self) -> Iterable[Step]:
        yield (
            (
                r"(?:ಭಾಗ|ಸಂಪುಟ|ಅಧ್ಯಾಯ|ಹಂತ|ಘಟಕ|ಪತ್ರಿಕೆ|ಅನುಬಂಧ|ಮಹಾಯುದ್ಧ|ವಿಶ್ವಯುದ್ಧ|ಪಾರ್ಟ್|ಚಾಪ್ಟರ್|ಟೈಪ್|Part|Phase|Type|Paper|Chapter)"
                rf"( ?-? ?)(?=[XVI]){ROMAN}{END}"
            ),
            lambda m: m[0].removesuffix(m[2]) + self.count(from_roman(m[2])),
        )
        yield (
            rf"(ಚಾರ್ಲ್ಸ್|ಲೂಯಿ|ಜಾರ್ಜ್|ಹೆನ್ರಿ|ಜಾನ್ ಪಾಲ್|ಎಡ್ವರ್ಡ್|ಫಿಲಿಪ್|ನೆಪೋಲಿಯನ್|ವಿಲಿಯಂ|ಎಲಿಜಬೆತ್|ಪುಲಕೇಶಿ|ವಿಕ್ರಮಾದಿತ್ಯ) (?=[XVI]){ROMAN}{END}",
            lambda m: f"{bend(self.count(from_roman(m[2])), 'ನೇ')} {m[1]}",
        )
        yield rf"{MONTH}(?= ?(?:19|20)\d\d(?!\d))", lambda m: MONTHS[month(m[0]) - 1]
        yield rf"{FREE}(?:{either(BEFORE)})(?= ?\d)", self._before_number
        yield rf"{START}ಗಂ\.(?= ?\d)", always("ಗಂಟೆ ")
        yield "(?:(?<=ಗ್ರಾಮ )|(?<=ಜಿಲ್ಲಾ )|(?<=ತಾಲ್ಲೂಕು )|(?<=ತಾಲೂಕು )|(?<=ಪಟ್ಟಣ ))ಪಂ\\.", always("ಪಂಚಾಯಿತಿ")
        yield rf"{FREE}ದಿ\.(?= ?[{K}])", always("ದಿವಂಗತ")
        yield r"(?<=\()ತಾ\.?(?=\))", always("ತಾಲ್ಲೂಕು")
        yield r"(?<=\()ಜಿ\.?(?=\))", always("ಜಿಲ್ಲೆ")
        yield rf"{FREE}ಡಾ(?= [{K}])", always("ಡಾಕ್ಟರ್")
        yield rf"{FREE}(?:{either(short for short in SHORTS if short.count('.') > 1)}){SUF}", self._short
        alone = rf"{FREE}(?P<u>{either(DATA['units_alone'])})(?![A-Za-z\d²³/])"
        yield rf"{alone}{ENDED}", self._unit_alone
        yield rf"{alone}(?:(?<=\.)|{END})", self._unit_alone
        yield rf"{FREE}(?P<short>{either(SHORTS)})(?:(?<=[.|])|{END}){SUF}", self._short
        yield rf"{START}(?:ಉದಾ|ಮೊ|ಮೋ|ದೂ|ಫೋ|ದಿ)(?=:)", self._with_colon
        yield rf"{START}(?:ಮೊ|ಮೋ|ದೂ|ಫೋ)(?= ?[-–] ?[+(]?\d{{3}}| \d{{5}})", self._with_colon
        yield (
            rf"{START}(AB|A1?|B|O)([+-])(?!\w)",
            lambda m: (
                f"{m[1]} {'ಪಾಸಿಟಿವ್' if m[2] == '+' else 'ನೆಗೆಟಿವ್'}"
                if re.search("(?i)ಬ್ಲಡ್|ರಕ್ತ|blood", before(m)[-40:] + rest(m)[:30])
                else None
            ),
        )
        yield "[%٪]", always("ಪರ್ಸೆಂಟ್")
        yield rf"(?<=[%{K}])\+(?![{W}+])", always(" ಪ್ಲಸ್")
        yield r"(?<= )\+(?= )", always("ಪ್ಲಸ್")
        yield r"(?<= )=(?= )", always("ಅಂದರೆ")
        yield r" ?× ?(?=\d)", always(" ಇಂಟು ")
        yield rf"#(?=[{W}])", always("ಹ್ಯಾಶ್‌ಟ್ಯಾಗ್ ")
        yield "± ?", always("ಪ್ಲಸ್ ಮೈನಸ್ ")
        yield r"~ ?(?=\d)", always("ಸುಮಾರು ")

    def prepare(self, text: str) -> str:
        """The nought stands for the sign "ಂ" in many texts: "ಒ೦ದು"."""
        text = re.sub(rf"(?<=[{K}])[0೦](?=[{K}])(?!(?:ರ|ಕ್ಕ|ನೇ|ನೆ|ರಂ|ರಿಂ|ರಲ್ಲಿ|ವರ್ಷ|ಗಂಟೆ){END})", "ಂ", text)
        text = re.sub(rf"(?<=[{K}])೦(?=[\s.,)]|$)", "ಂ", text)
        # The nine stands for the sign of "ರ್", which people type behind its letter: "ಅಲಟ್೯", "ಸಕಾ೯ರ".
        text = re.sub(
            rf"(?<=[{K}])(?<!ಆಗಸ)(?<!ಆಗಸ್)(?<!ಮಾರ)([ಕ-ಯಲ-ಹ](?:್|[ಾ-ೌ]?(?=೯[{K}])))೯(?!\d|(?<!ಕಾ೯)(?:ರ|ರಂದು|ಕ್ಕೆ|ನೇ|ರಿಂದ|ರವರೆಗೆ){END})",
            r"ರ್\1",
            text,
        )
        text = re.sub(rf"(?<![{K}.])ದಿ ?[|।]+(?= ?[{K}])", "ದಿ.", text)
        text = super().prepare(text)
        text = re.sub(r"(?<=ಸುಮಾರು )(\d\d?), (?=\d{3}(?![\d,]))", r"\1,", text)
        text = re.sub(r"(?<=\d)%(?= ?[-–] ?\d[\d.]*%)", "", text)
        # "10ನೇತರಗತಿ"
        text = re.sub(r"(?<=\dನೇ)(?=ತರಗತಿ|ಶತಮಾನ|ದಿನ|ವರ್ಷ|ಬಾರಿ|ಸ್ಥಾನ|ತಾರೀ)", " ", text)
        # "20, 000" and "4,5 ಮಿಲಿಯನ್"
        text = re.sub(r"(?<![\d,.])(\d{1,3}), (?=000(?!\d))", r"\1,", text)
        return self.known_forms(re.sub(r"(?<![\d,.])(\d{1,2}),(?=\d ?(?:ಮಿಲಿಯನ್|ಬಿಲಿಯನ್))", r"\1.", text))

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
            # A quarter to one at night
            (r"(?<![\d:.,/-])00:([0-5]\d)(?![\d:])", r"12:\1"),
            # Sums with a word in them: "3 days x 2"
            (
                (
                    r"(?<![\w.,])(\d[\d.]* ?(?:(?:ಅಡಿ|ಮೀ|ಸೆಂ|ಇಂಚ)[^\s\dxX×*]*|ft|feet|inch|cm|mm|m))"
                    r" ?[xX×*] ?(?=\d[\d.]* ?(?:ಅಡಿ|ಮೀ|ಸೆಂ|ಇಂಚ|ft|feet|inch|cm|mm|m\b))"
                ),
                r"\1 ಬೈ ",
            ),
            (
                (
                    r"((?:₹|\$|Rs\.?) ?\d[\d,.]*"
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?(?!ಅಡಿ|ಮೀ|ಸೆಂ|ಇಂಚ|ft|feet|in|cm|mm|m\b)"
                    r"[A-Za-z\u0c80-\u0cff]{2,}\.?(?: [\u0c80-\u0cff]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:ರೂ|ರು)\.?)? ?\d)"
                ),
                r"\1 ಇಂಟು ",
            ),
            (r"(?<=[xX×] )(\d{2,4}) ?m(?![\w²³/'])", r"\1 ಮೀಟರ್"),
            (r"(?<![\w.,])(\d{1,3})['’′] ?([xX×]) ?(\d{1,3})['’′](?![\w'’′])", r"\1 \2 \3 ಅಡಿ"),
            (r"(?<![\w.,])([2-8])[xX×](?!\w| ?[\d(])", lambda m: f"{self.english(int(m[1]))} ಎಕ್ಸ್"),
            (r"(?<![\w.,])(\d[\d.]*) ?[\x22”″] ?[xX×] ?(\d[\d.]*) ?[\x22”″]", r"\1x\2 ಇಂಚು"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"ಎಕ್ಸ್ {self.english(int(m[1]))}"),
            (r"(?<![\w.,])(\d{1,3})K(?= ?ಬಸ್)", lambda m: f"{self.english(int(m[1]))} ಕೆ"),
            # A thing that has its hour
            (r"(?<![\w.,:])(\d\d?:[0-5]\d)(?= (?:ಶೋ|ಬಸ್|ರೈಲು|ಟ್ರೈನ್))", r"\1ರ"),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {self.english(int(m[2]))}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {self.english(int(m[1]))} N {self.english(int(m[2]))}"),
            # Days without a year
            (r"((?:ದಿನಾಂಕ|ದಿ\.)[ :-]{0,3}(?:[012]?[1-9]|[123]0|31))\.(0?[1-9]|1[0-2])(?![\d%]|[.,/-]\d)", r"\1/\2"),
            (r"(?<![\w.,/:₹$-])(?<![₹$] )(1[3-9]|2\d|3[01]|0[1-9])\.(0[1-9]|1[0-2])(?= ?ರಂದು)", r"\1/\2"),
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
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:ಗಂಟೆ(?:ಯಿಂದ)?))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|ಶೇ|ಕಿ|ಲಕ್ಷ|ಕೋಟಿ|ರೂ|ಡಿಗ್ರಿ))"
                ),
                r"\1:\2",
            ),
            (rf"(?<![\w.,:/₹$-])(?<![₹$] )(1?\d|2[0-3])\.([0-5][05])(?= (?:{HOURLY}))", r"\1:\2"),
            (
                (
                    r"(?<![\w.,:/₹$-])(?<![₹$] )(?<!ಶೇ. )(?<!ದರ )(1[0-2]|[1-9])\.(00|15|30|45)"
                    r"(?=ಕ್ಕೆ(?![\u0c80-\u0cff])(?! ?(?:ಏರ|ಇಳ|ಹೆಚ್ಚ|ಕುಸಿ|ತಲುಪ|ಸೀಮಿತ)))"
                ),
                r"\1:\2",
            ),
            # Short names of weekdays
            (
                (
                    rf"(?<![\u0c80-\u0cff])(?:{WEEKDAYS})\.(?:(?= ?\d{{1,2}}[:.][0-5]\d)"
                    rf"|(?:(?: ?[-–/,&] ?| ?(?:{TO_WORD}) )(?:{WEEKDAYS})(?:\.|(?![\u0c80-\u0cff])))+)"
                ),
                lambda m: (
                    re.sub(rf"({WEEKDAYS})\.?", r"\1ವಾರ", m[0]) + "." * (m[0][-1] == "." and m.end() == len(m.string))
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
        """Big sums are counted in crores: "ನೂರು ಕೋಟಿ", not "ಒಂದು ಅರಬ್"."""
        if number < 10**9:
            return super().count(number, table)
        crores, left = divmod(number, 10**7)
        return f"{self.count(crores)} ಕೋಟಿ" + (f"ಯ {self.count(left)}" if left else "")

    def digits(self, text: str) -> str:
        return " ".join(self.count(int(sign)) for sign in text if sign.isdigit())

    def groups(self, text: str) -> str:
        parts = re.findall(r"\d+", text)
        if len(parts) == 1 and len(parts[0]) == 10:
            parts = [parts[0][:5], parts[0][5:]]
        return ", ".join(self.digits(part) for part in parts)

    def value(self, text: str, *, halves: bool = False) -> str:
        whole, _, part = text.replace(",", "").removesuffix(".00").partition(".")
        if halves:
            part = part.rstrip("0")
        if halves and part == "5" and int(whole) < 100:
            return self.count(int(whole))[:-1] + "ೂವರೆ" if int(whole) else "ಅರ್ಧ"
        said = self.digits(whole) if len(whole) > 12 or (len(whole) > 2 and whole[0] == "0") else self.count(int(whole))
        return said + (f" ಪಾಯಿಂಟ್ {self.digits(part)}" if part else "")

    def english(self, number: int) -> str:
        """A number in a name of today: "ನ್ಯೂಸ್ 18" is "ನ್ಯೂಸ್ ಏಟೀನ್"."""
        words = DATA["english"]
        if number < 20:
            return words[number]
        if number < 100:
            return words[number // 10 + 18] + (f" {words[number % 10]}" if number % 10 else "")
        size, name = (1000, "ಥೌಸಂಡ್") if number >= 1000 else (100, "ಹಂಡ್ರೆಡ್")
        return f"{self.english(number // size)} {name}" + (f" {self.english(number % size)}" if number % size else "")

    def _in_english(self, m: Match) -> Said:
        number = m[1].replace(",", "")
        return self.english(int(number)) if number.isdigit() and len(number) < 6 else None

    def _abroad(self, m: Match) -> str:
        return f"ಪ್ಲಸ್ {self.groups(m[1])}, {self.groups(m[2])}"

    def _date(self, m: Match) -> Said:
        day, name, year = int(m["d"]), int(m["mo"]), int(m["y"])
        if not (0 < day < 32 and 0 < name < 13):
            return None
        if len(m["y"]) == 2:
            year += 2000 if year < 40 else 1900
        return tail(f"{self.count(day)} {MONTHS[name - 1]} {self.count(year)}", m)

    def _named_date(self, m: Match) -> Said:
        year = f" {self.count(int(m['y']))}" if m["y"] else ""
        if not 0 < int(m["d"]) < 32:
            return None
        day, name = self.count(int(m["d"])), MONTHS[month(m["mon"]) - 1]
        if year and m.start("d") < m.start("mon"):
            return tail(f"{day} {name}{year}", m)
        return tail(f"{name} {day}{',' * bool(year)}{year}", m)

    def _short_month(self, m: Match) -> Said:
        return MONTHS[month(m[1]) - 1]

    def _verse(self, m: Match) -> Said:
        if not VERSES.search(before(m)):
            return None
        last = f"{bend(self.count(int(m['b'])), 'ರಿಂದ')} {self.count(int(m['c']))}" if m["c"] else None
        return tail(f"{self.count(int(m['a']))}, {last or self.count(int(m['b']))}", m)

    def _time(self, m: Match) -> Said:
        """A time: "10.30ಕ್ಕೆ" is "ಹತ್ತೂವರೆಗೆ", "9.40ರ" "ಒಂಬತ್ತು ಗಂಟೆ ನಲವತ್ತು ನಿಮಿಷದ"."""
        hour, minute, suf, after = int(m["h"]), int(m["mi"] or 0), m["suf"], rest(m)
        if hour > 24 or minute > 59 or not (m["mi"] or m["half"]):
            return None
        lead = before(m)
        after_part = AFTER_PART.search(lead)
        # "7 ಪಿಎಂ ಯೋಜನೆಗಳು" are schemes of the prime minister.
        if m["half"] and m["half"][0] in "ಎಪ" and not (m["mi"] or suf or after_part):
            return None
        if not (m["word"] or m["half"] or m["dot"] == ":"):
            if NO_TIME.search(after) or NOT_TIME.search(lead):
                return None
            starts = suf in {"ಕ್ಕೆ", "ಗೆ", "ರಿಂದ"} and minute % 5 == 0 and STARTS.match(after)
            near = starts or ABOUT_TIME.search(lead[-40:] + after[:25])
            if not (after_part or re.match(" ?(?:ರ )?(?:ಸುಮಾರಿ|ಗಂಟೆ)", after) or (near and minute % 5 == 0)):
                return None
        if (
            m["dot"] == ":"
            and not (m["word"] or m["half"] or suf or after_part)
            and GOALS.search(lead[-30:] + after[:30])
        ):
            return None
        head = ""
        if m["half"] and not (after_part and not re.match("ಸಮಯ|ವೇಳೆ|ನಾಳೆ", after_part[0])):
            is_late = m["half"][0] in "Ppಪ"
            head = next(name for name, end in DAY if hour % 12 + 12 * is_late < end) + " "
        if not suf and re.match(" ?(?:ಸುಮಾರಿ|ವೇಳೆಗೆ|ಹೊತ್ತಿ)", after):
            suf = "ರ"
        if minute == 0:
            said = f"{self.count(hour)} ಗಂಟೆ"
        elif minute == 30 and 0 < hour < 13:
            said = self.value(f"{hour}.5", halves=True) + " ಗಂಟೆ" * bool(m["word"])
        else:
            said = f"{self.count(hour)} ಗಂಟೆ {self.count(minute)} ನಿಮಿಷ"
        return head + bend(said, suf) + ")" * ((m["sp"] or "").startswith(")"))

    def _sum(self, m: Match) -> str:
        return " ".join(SUM.get(part) or self.value(part) for part in re.findall(NUM + r"|[-+−–xX×*/÷=]", m[0]))

    def _price(self, m: Match) -> Said:
        name, scale = MONEY[m["cur"] or m["cur2"]], SCALES.get(m["scale"] or "")
        first, last = m["a"], m["b"]
        per = self._per(m)
        whole, _, paise = first.partition(".")
        if not scale and not last and name == "ರೂಪಾಯಿ" and len(paise) == 2 and paise != "00":
            rupees = f"{self.value(whole)} {name} " if whole.strip("0,") else ""
            return per + tail(f"{rupees}{self.count(int(paise))} ಪೈಸೆ", m)
        said = self._numbers(first, last, halves=bool(scale)) + (f" {scale}" if scale else "")
        if re.match(r" ?(?:ರೂಪಾಯಿ|ರುಪಾಯಿ|ಡಾಲರ್|ರೂ\.|ರೂ )", rest(m)) and not m["suf"]:
            return said
        return self._stop(m, per + tail(f"{said} {name}", m))

    def _stop(self, m: Match, said: str) -> str:
        """The words with the full stop of the short form when it also ends the sentence."""
        return said + "." * (m[0].rstrip().endswith(".") and not rest(m).split("\n")[0].strip())

    def _per(self, m: Match) -> str:
        """What a price or a speed is for stands ahead of it: "ಕೆಜಿಗೆ ನಲವತ್ತು ರೂಪಾಯಿ"."""
        word = PER[m["per"]] if m["per"] else ""
        return "" if not word or before(m).rstrip().endswith(word) else f"{word} "

    def _mixed(self, m: Match) -> str:
        part = VULGAR[m[2] or m[3]]
        whole = self.count(int(m[1]))
        return whole[:-1] + ("ೂವರೆ" if part == (1, 2) else f"ೂ {PARTS[part]}")

    def _slash(self, m: Match) -> str:
        """3/4: a part, a day and month, marks out of, wickets, a year or just two numbers."""
        first, last = int(m["a"]), int(m["b"])
        ahead_of, after = before(m)[-40:], rest(m)[:30]
        near = ahead_of + after
        one, two = self.count(first), self.count(last)
        if 1100 <= first < 2100 and last in {(first + 1) % 100, first + 1}:
            return tail(f"{one}-{two}", m)
        is_date = 0 < first < 32 and 0 < last < 13
        if is_date and (DATED.search(ahead_of) or (m["suf"] or "").startswith("ರಂದ")):
            return tail(f"{MONTHS[last - 1]} {one}", m)
        part = PARTS.get((first, last))
        if is_date and not part and self._has_day(m):
            return tail(f"{MONTHS[last - 1]} {one}", m)
        if part and (MEASURE.match(after) or (last < 5 and not m["suf"] and after[:1] != ",")):
            return tail(part + " ಭಾಗ" * (last in {3, 5} and not re.match(" ?(?:ಭಾಗ|ಕಪ್|ಚಮಚ)", after)), m)
        if last == first + 1 <= 10 and COUNTED.match(after):
            return f"{one}-{two}"
        if last <= 10 and first > 20 and CRICKET.search(near):
            return f"{two} ವಿಕೆಟ್‌ಗೆ {one}" + " ರನ್" * (not re.match(" ?ರನ್", after))
        if first <= last and MARKS.search(near):
            return f"{bend(two, 'ಕ್ಕೆ')} {tail(one, m)}"
        if is_date and (m["a"][0] == "0" or m["b"][0] == "0"):
            return tail(f"{MONTHS[last - 1]} {one}", m)
        return tail(f"{one} ಬೈ {two}", m)

    def _has_day(self, m: Match) -> bool:
        """Whether 8/12 is a day: by what happens then, or as one end of a span."""
        lead, after, first = before(m)[-40:], rest(m)[:30], int(m["a"])
        near = lead[-25:] + after[:18]
        if PLACES.search(lead) or CRICKET.search(near) or MEASURE.match(after) or COUNTED.match(after):
            return False
        if first <= int(m["b"]) and MARKS.search(near) and m["suf"] not in {"ಕ್ಕೆ", "ಗೆ", "ರ"}:
            return False
        is_span = (m["suf"] == "ರಿಂದ" and re.match(r" \d\d?/\d\d?(?![\d/])", after)) or re.search(
            r"(?<![\d/])\d\d?/\d\d? ?ರಿಂದ $", lead
        )
        return bool(is_span or first > 12 or EVENTS.search(near))

    def _unit(self, m: Match) -> Said:
        first, last, unit = m["a"], m["b"], m["u"]
        # "5 ಸೆ. 2020" is a month.
        if unit == "ಸೆ." and re.match(r" ?\d", rest(m)):
            return None
        # A quotation mark that closes one before it is no inch.
        line = m.string[max(0, m.start() - 300) : m.start()].rpartition("\n")[2]
        if unit in {'"', "”"} and (len(first) > 3 or "“" in line or quoted(line)):
            return None
        lead, _, name = UNITS[unit].rpartition("|")
        if m["per"]:
            lead = self._per(m).strip()
        if lead and re.search(rf"(?:{lead}|ಶೇ\.?|ಶೇಕಡ|ಪ್ರತಿಶತ) $" if not name else f"{lead} $", before(m)):
            lead = ""
        said = self._numbers(first, last, halves=HALVES.match(name) is not None)
        minus = "ಮೈನಸ್ " if m["minus"] else ""
        said = f"{lead} " * bool(lead) + minus + tail(f"{said} {name}".strip(), m)
        return self._stop(m, said)

    def _unit_alone(self, m: Match) -> str:
        lead, _, name = UNITS[m["u"]].rpartition("|")
        said = f"{lead} {name}".strip()
        return tail(said, m) if m.re.groupindex.get("suf") else self._stop(m, said)

    def _numbers(self, first: str, last: str | None, *, halves: bool = False) -> str:
        """One number, or two with what stands between them: "ಐದು-ಆರು", "ಐದರಿಂದ ಹತ್ತು"."""
        if not last:
            return self.value(first, halves=halves)
        near = first.isdigit() and last.isdigit() and int(last) == int(first) + 1 <= 20
        said = self.value(first, halves=halves)
        return (f"{said}-" if near else f"{bend(said, 'ರಿಂದ')} ") + self.value(last, halves=halves)

    def _scaled(self, m: Match) -> str:
        if m["scale"] in {"k", "K"} and m["a"].isdigit() and not m["b"]:
            return self._per(m) + tail(self.count(int(m["a"]) * 1000), m)
        return self._per(m) + tail(f"{self._numbers(m['a'], m['b'], halves=True)} {SCALES[m['scale']]}", m)

    def _spread(self, m: Match) -> str:
        first, last, after = m["a"], m["b"], rest(m)
        low, high = float(first.replace(",", "")), float(last.replace(",", ""))
        is_year = re.fullmatch(r"(?:1[1-9]|20)\d\d", first)
        halves = HALVES.match(after) is not None
        # "ಬೆಳಿಗ್ಗೆ 6-7" is an hour long.
        hours = AFTER_PART.search(before(m)) and high < 13 and not COUNTED.match(after) and not m["suf"]
        if "ರಿಂದ" in m["to"] or (hours and low < high and "." not in first + last):
            return tail(f"{bend(self.value(first, halves=halves), 'ರಿಂದ')} {self.value(last, halves=halves)}", m)
        if is_year and len(last) == 2 and int(last) == (low + 1) % 100:
            return tail(f"{self.count(int(first))}-{self.count(int(last))}", m)
        if not is_year:
            goals = max(low, high) < 31 and GOALS.search(before(m)[-45:] + after[:35]) and not COUNTED.match(after)
            if (goals and "." not in first + last) or low >= high:
                return tail(f"{self.value(first)}-{self.value(last)}", m)
        return tail(self._numbers(first, last, halves=halves), m)

    def _minus(self, m: Match) -> str:
        below = m["a"].startswith("0.") or re.search("ರೇಟ್", before(m)[-15:] + rest(m)[:12])
        below = below or BELOW_NOUGHT.search(before(m)[-40:]) or BELOW_NOUGHT.match(rest(m).lstrip())
        return ("ಮೈನಸ್ " if below else f"{m[0][0]} ") + self._number(m)

    def _number(self, m: Match) -> str:
        number, after = m["a"], rest(m)
        if number.isdigit():
            lead = before(m)
            if (
                (len(number) >= 3 and self._is_code(number, lead, after))
                or (len(number) in {3, 4} and CALLED.match(after))
                or (len(number) >= 8 and not number.endswith("000"))
                or (len(number) > 2 and number[0] == "0")
            ):
                return tail(self.groups(number), m)
            count = int(number)
            if not m["suf"] and ((1 < count < 6 and PERSONS.match(after)) or (count == 1 and PERSON.match(after))):
                return PEOPLE[count]
        return tail(self.value(number, halves=HALVES.match(after) is not None), m)

    def _is_code(self, number: str, lead: str, after: str) -> bool:
        if re.match(rf" ?(?:{WORDS}|{RUPEE}|ಜನ|ಮಂದಿ)", after) or RISEN.match(after):
            return False
        size = len(number)
        return bool(
            CODES.search(lead)
            or (size > 5 and PHONES.search(lead))
            or (size > 4 and NUMBER_OF.search(lead))
            or (size == 5 and TRAINS.search(lead))
        )

    def _before_number(self, m: Match) -> Said:
        return BEFORE[m[0]]

    def _with_colon(self, m: Match) -> Said:
        return {"ಉದಾ": "ಉದಾಹರಣೆಗೆ", "ಮೊ": "ಮೊಬೈಲ್", "ಮೋ": "ಮೊಬೈಲ್", "ದೂ": "ದೂರವಾಣಿ", "ಫೋ": "ಫೋನ್", "ದಿ": "ದಿನಾಂಕ"}[m[0]]

    def _short(self, m: Match) -> Said:
        short = m[0].removesuffix(m["suf"] or "").rstrip(" -\u200c")
        if short in TITLES and NEXT_INITIAL.match(rest(m)) and not re.match(r" ?ಲಿ\.", rest(m)):
            return None
        if short.startswith("ಪ.ಪಂ") and re.search("ಜಾತಿ|ಪ\\.ಜಾ", before(m)):
            return self._stop(m, "ಪರಿಶಿಷ್ಟ ಪಂಗಡ")
        return bend(SHORTS[short], m["suf"]) if m["suf"] else self._stop(m, SHORTS[short])

    def lens(self, m: Match) -> Said:
        """The power of glasses, with its sign before or after it."""
        if not EYES.search(before(m)):
            return None
        return ("ಪ್ಲಸ್ " if "+" in (m[1], m[4]) else "ಮೈನಸ್ ") + self.value(m[2] or m[3])
