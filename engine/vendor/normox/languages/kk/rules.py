"""Kazakh of Kazakhstan: endings after digits join the number word, and years, dates and classes are ordinals."""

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
UNITS, BIG, MONEY, PER = DATA["units"], DATA["big"], DATA["money"], DATA["per"]
MONTHS, SHORT_MONTHS, DAYS = DATA["months"], DATA["short_months"], DATA["days"]
RUSSIAN, ENGLISH = DATA["russian"], DATA["english"]
# Words that tell what a number near them is.
NEAR = DATA["near"]
MONTH_NAMES = list(MONTHS)


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])}){rest}")


# A number: "12 500", "1.200.000", "200,000", "12", "7,5", "7.5".
N = (
    r"(?:[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+)?|[1-9]\d{0,2}(?:\.\d{3}){2,}(?!\d)|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)"
    r"|[1-9]\d{0,2}, 000(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w.,/:])(?<!\d[-–—])", r"(?![\w/]|[.,:]\d)"
# A number of a chain may stand after another one: "3-5", "10-20-30".
LOOSE = r"(?<![\w.,/:])"
DASH = r"\s?[-–—‑−]\s?"
LETTERS = "[а-яёәғқңөұүһіəi]"
MONTH = rf"(?i:{longest_first(MONTHS)})(?:{LETTERS}*)(?!\w)"
SHORT_MONTH = rf"({longest_first(SHORT_MONTHS)})(?:\.|(?=,? (?:19|20)\d\d(?!\d)| [—–]|,? \d\d?:\d\d))"
# "Макарова Ольга, 16 ақп": the short names that are words too ("қаз", "жел") need a comma ahead.
SURE_MONTH = r"(?i:ақп|қаңт?|наур?|сәу|шіл|қырк|желт)(?=\s*$|\n|,)"
OTHER_MONTH = r"(?i:мам|маус?|там|қыр|қа[зр]|жел)(?=\s*$)"
LAST_MONTH = rf"({SURE_MONTH}|(?<=, \d ){OTHER_MONTH}|(?<=, \d\d ){OTHER_MONTH})"
# "жыл" with its endings, without "жылдам", "жылқы" and "жылдығы".
YEAR_WORD = r"жыл(?=\W|$|[дғым])(?!д[аы]м|дық|дығ)[а-яғқңі]*(?!\w)"
# "2000 жыл бұрын" counts years, and "500 жылдан кейін" does too, but "2020 жылдан кейін" is a date.
LASTS = re.compile(r" ?жыл(?:дан (?:астам|аса|артық|көп)|ға (?:жуық|созыл)| (?:бұрын|бойы|өт|тол|мерзім))")
LASTS_OR_DATE = re.compile(r" ?жыл(?:дан (?:кейін|соң)| (?:кейін|болды|ішінде)|\W*$)")
YEAR = r"(?:1\d{3}|20\d\d)"
# What may stand between a number and the word that all numbers of a list belong to: "8-11 сынып", "3, 5 және 7 сәуір".
CHAIN = (
    r"\)?(?:(?:\s?[-–—‑,/]\s?| (?:және|мен|бен|пен|немесе|әлде) | ?\()\d{1,4}\)?(?:-?(?:ші|шы|нші|ншы|інші|ыншы))?)*"
)
UNIT = "(?:" + longest_first(UNITS) + r")(?![^\W_]|[²³·*/]\w?(?<=[²³·*]))"
MONEYS = "(?:" + longest_first(MONEY) + ")"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
PER_UNIT = rf"\s?/\s?(?:{longest_first(PER)})(?![^\W_]|[²³])"
# Words after a number that make it an ordinal also without a hyphen.
NTH = re.compile(
    CHAIN + r"[ -]?(?i:"
    r"сынып(?!т[аы]с|тық|ты[қғ])\w*|сыныб\w*|ғасыр(?!лық|лар бойы)\w*|мыңжылды\w*|жартыжылды\w*"
    r"|баб\w+|бап(?!\w)|бапт\w+"
    r"|тармағ\w+|тармақ(?!ты)\w*|тармақша\w*|бөліг\w+|курс(?!тық|тан тұр)\w*|кабинет\w*|аудитория\w*|бөлмесі\w*"
    r"|(?:шағын|ықшам|мөлтек) ?аудан\w*|жұлдызы\w*|қабат(?:та|тағы|тың|қа|тан|ы\w+)|разряд(?!ты)\w*|маусымы\w*"
    r"|беттер\w*|бетінде\w*|тоқсан\w*|кезекте(?:гі)?|орын(?:ды)?(?= (?:ал|иелен|жеңіп|бөліс))"
    r"|лига\w*|маршрут\w*|дәрежелі|дәрежесі\w*|санатты?|санатын\w*"
    r"|ауысым(?:да|ға|ның)|топ(?:тағы)?(?= мүгед)|аят(?:ы\w*|та)"
    r"|(?:кезең|тур|бөлім|тарау|серия|тоқсан)(?:с?[іы]н(?:де|да|дегі|дағы|ен|ан|е|а))"
    r"|орындар\w*|орын(?:ға|ды) (?:ие|көтер|иелен|қой)|мкр|каб\.|пәт\.)"
    r"(?!\w)"
)
# "1 топ:", "2 бөлім." and "3 сабақ" as headings.
HEADING = re.compile(
    r"[ -](?:топ|бөлім|тарау|сабақ|кезең|тур|нұсқа|деңгей|модуль|тапсырма|сұрақ|есеп|том|дәріс)\s?(?:[:.–—-]|$)",
    re.IGNORECASE,
)
# A floor or a room in an address: "«SAT» орталығы, 6 қабат, 602 кеңсе".
ROOM = re.compile(
    r"[ -](?:қабат|кеңсе|офис|бөлме|кабинет|бутик|корпус|блок|подъезд|секция)(?=\s?(?:[,.;)\n]|$|\d|тел))"
)
OFFICE = re.compile(
    r"(?i)(?<!\w)(?:көш|көшесі|к-сі|даңғылы|даңғ|орталығы|орталық|ғимараты|\d+[ -]?үй|мкр|ауданы|БО|СО|ТО|ТД|СОО)(?!\w)"
    r"[^!?\n]{0,45}$"
)
LISTED = re.compile(
    r"(?:(?:,| және| мен| бен| пен) (?:№ ?)?\d{1,3})* (?:мектеп|мектеб|гимназия|лицей|балабақша"
    r"|емхана|учаске|автобус|маршрут"
    r"|үй(?!де)|бағдар|ауысым|сұрақ|есеп|жаттығу|тапсырма|бөлме|пәтер)\w*"
)
QUOTED_CLASS = re.compile(r" ?[«\"][А-ЯӘҒҚҢӨҰҮІ][»\"]")
CLASS = re.compile(CHAIN + r"\s?[-–]?\s?([«\"“]?[А-ЯӘҒҚҢӨҰҮІа-г][»\"”]?)(?= ?-? ?(?:сынып|сыныб))")
# The same after the start of a sentence or a comma, and with a colon everywhere: "Энциклопедия, 6 том".
PARTS = re.compile(r"[ -](?:топ|бөлім|сабақ|кезең|тур|тапсырма|нұсқа|орын)\s?:", re.IGNORECASE)
SENTENCE_START = re.compile(r"(?:^|\n|[.!?…,])\s*$")
HOUSE = re.compile(r"[ -](?:үй|пәтер|корпус|подъезд|кіреберіс|офис)(?:ге|де|ден|дің|і|інде|інен|сі)?(?!\w)")
ADDRESS = after_word("address", r"\.?,?(?: \d+[а-яА-Я]?(?:[-/]\d+)?(?: ?[- ](?:үй|корпус|подъезд))?,?){0,3} ?$")
CLOCK = after_word("clock", r"(?:[ :]*|[^.!?\n]{0,12}\d[^\d\n]{0,8})$")
CLOCK_WORD = after_word("clock", "[ :]*$")
SCORE_AHEAD, SCORE_AFTER = after_word("score", r"(?!\w)[^.!?\n]{0,40}$"), after_word("score", r"(?!\w)")
PHONE = after_word("phone", r"(?:[^\w\n]|\d|\s(?:бойынша|арқылы|және)\b){0,40}$")
CODE = after_word("code", r"[^\w\n]{0,4}$")
COLD = after_word("cold", r"(?!\w)[^.!?\n]{0,30}$")
PRESSURE = after_word("pressure", r"(?!\w)[^.!?\n]{0,20}$")
KINGS = after_word("kings", " $")
LINE_START = re.compile(r"(?:^|\n)\s*$")
SAFE_AFTER_SPACE = "ден|дан|тен|нен|ге|ға|ке|қа|нің|ның|дің|дың|тің|тың|ші|шы|нші|ншы|інші|ыншы|дегі|дағы|тегі"
# Endings that are words too when a space stands between.
WORDS_TOO = {"мен", "бен", "пен", "де", "да", "не", "на", "деп", "тап", "теп", "дай", "тай", "ау", "у", "та"}
# "Қарашаның 20-нан" is "жиырмасынан".
MORE = re.compile(" (?:астам|аса|артық|ас[тқ]|көп|кем)")
OF_WHOM = re.compile(r"(?:[ндт](?:ың|ің)|\w{4}дан|ішінен) \d+$")
SEPARATED = re.compile(
    rf"([-–—‑]|(?<=[\d%]))({LETTERS}+)(?!\w)(?![-/]\w)|( [-–—] ?|[-–—] )({LETTERS}+)(?!\w)| ({SAFE_AFTER_SPACE})(?!\w)"
)
ENDING = re.compile(
    r"(?P<ord>(?:[іы]?н)?ш[іы])?(?P<col>[ае]?у(?=$|[іыдгмнлт]))?(?P<pl>[лдт][ае]р)?(?P<adj>[лдт](?:ы[қғ]|і[кг]))?"
    r"(?P<poss>[іы]?с?[іы](?=$|н|м[еі]))?"
    r"(?P<we>м[іы]з)?(?P<case>н|н[ае]|[ғқ]а|[гк]е|н?[дт][ае]|[дтн][ае]н|[дтн][ыі]|[дтн](?:ың|ің)|[мбп]ен|н?[дт](?:ағы|егі)|[дт][ае]й"
    r"|[ғқ]ы|[гк]і|[лдт][ае]п|[лдт](?:аған|еген)|[лдт]ы|[лдт]і)?"
)
NOUN = re.compile(rf"[-–—‑](?=({LETTERS}{{3,}}|үй{LETTERS}*|ай(?!\w)|[А-ЯӘҒҚҢӨҰҮІ]{{2,}}))")
CARDINAL_NOUN = re.compile(
    rf"(?:жылды[қғ]|жастағы|{longest_first(DATA['adjectives'])}|(?:{longest_first(DATA['counted'])})[лдт](?:ық|ік)"
    r"|пайыз|теңге|адам|мың|млн|млрд|миллион|миллиард)\w*$"
)
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "алу")
    | dict.fromkeys("xXхХ×*", "көбейту")
    | dict.fromkeys("÷/:", "бөлу")
    | {"+": "қосу", "=": "тең"}
)
VOICELESS, NASAL, VOWELS = "кқпстфхцчшщбвгд", "мнң", "аәеоөұүыіэяёю"
R = "[IVXІХ]"
CYRILLIC_ROMAN = str.maketrans("ІХ", "IX")
ROMAN = rf"(?<![\w])(?={R})[XХ]{{0,3}}(?:[IІ][XХ]|[IІ]V|V?[IІ]{{0,3}})(?!\w)"
ROMAN_NOUN = re.compile(
    rf"(?:{DASH}{R}+)?[ -](?i:курс|сынып|топ|тоқсан|жартыжылд|бөлім|тарау|ғасыр|ғ\.|дәреже|орын|тур|кезең|разряд|кезек"
    r"|дүниежүз"
    r"|халықаралық|республикалық|облыстық|съез|том|кітап|бап|санат|мыңжылд|қысқы|жазғы|сатыл|деңгей)"
)
SHORT_PARTS = {
    "сур": "сурет",
    "кест": "кесте",
    "б": "бет",
    "сын": "сынып",
    "каб": "кабинет",
    "қаб": "қабат",
    "пәт": "пәтер",
}
FILES = r"pdf|docx?|xlsx?|jpg|png|mp4|mp3|zip"
SITES = r"com|org|net|kz|ru|info|tv|edu|gov|biz|io|me|es|uz|kg|online|site"


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def is_back(word: str) -> bool:
    """Whether a word takes the endings with "а" and "ы". "У" and "и" go with both."""
    if word in DATA["back_words"]:
        return True
    return next((sign in "аоұыяёю" for sign in reversed(word.lower()) if sign in VOWELS), False)


def ordinal(words: str) -> str:
    head, _, last = words.rpartition(" ")
    head = f"{head} " if head else ""
    if last == "жиырма":
        return f"{head}жиырмасыншы"
    if last == "қырық":
        return f"{head}қырқыншы"
    if last[-1] in VOWELS:
        return head + last + ("ншы" if is_back(last) else "нші")
    return head + last + ("ыншы" if is_back(last) else "інші")


def with_case(words: str, case: str, *, owned: bool = False) -> str:
    """The words with "ға", "де" and so on in the shape for their end. `owned`: after "сы" and "і" of a possessive."""
    last = words.rpartition(" ")[2]
    a, y = ("а", "ы") if is_back(last) else ("е", "і")
    end = last[-1]
    hard, nasal, vowel = end in VOICELESS, end in NASAL, end in VOWELS
    d = "т" if hard else "д"
    low = {"to": "қк" if hard else "ғг"}.get(case, "  ")[0 if a == "а" else 1]
    shapes = {
        "to": f"н{a}" if owned else f"{low}{a}",
        "at": f"{'нд' if owned else d}{a}",
        "from": f"н{a}н" if owned or nasal else f"{d}{a}н",
        "object": "н" if owned else f"{'н' if vowel else d}{y}",
        "of": f"{'н' if vowel or nasal else d}{y}ң",
        "with": f"{'п' if hard else 'б' if end in 'зж' else 'м'}ен",
        "being": f"{'нд' if owned else d}{'ағы' if a == 'а' else 'егі'}",
        "like": f"{d}{a}й",
        "by": f"{'т' if hard else 'д' if nasal or end in 'зжл' else 'л'}{a}п",
        "many": f"{'т' if hard else 'д' if nasal or end in 'зжл' else 'л'}{'аған' if a == 'а' else 'еген'}",
    }
    return words + shapes[case]


def many(words: str) -> str:
    last = words.rpartition(" ")[2]
    first = "т" if last[-1] in VOICELESS else "д" if last[-1] in "мнңзжл" else "л"
    return words + first + ("ар" if is_back(last) else "ер")


def owned(words: str) -> str:
    """The words with the ending of "its": "бесі", "алтысы", "қырқы"."""
    if words.endswith("қырық"):
        return words.removesuffix("қырық") + "қырқы"
    return words + ("с" if words[-1] in VOWELS else "") + ("ы" if is_back(words.rpartition(" ")[2]) else "і")


def case_of(written: str) -> tuple[str, bool]:
    """Which case an ending is, and whether it can stand only after the ending of a possessive: "на", "нда"."""
    flat = written.translate(str.maketrans("ыіегкқптб", "іііґґґддд")).replace("а", "і").replace("ғ", "ґ")
    names = {"н": "object", "ні": "to", "ґі": "to", "ді": "at", "нді": "at", "дін": "from", "нін": "from"}
    if written in ("ғы", "гі", "қы", "кі"):
        return "being", False
    if written[-1:] in "ыі" and written[1:] in ("ы", "і"):
        return "object", False
    if written[-1:] == "ң":
        return "of", False
    if written in ("мен", "бен", "пен"):
        return "with", False
    if written.endswith(("ағы", "егі")):
        return "being", written[0] == "н"
    if written[-1:] == "й":
        return "like", False
    if written[-1:] == "п":
        return "by", False
    if written.endswith(("аған", "еген")):
        return "many", False
    return names[flat], written in ("н", "на", "не", "нда", "нде")


def bent(words: str, written: str) -> str | None:
    """The words with the ending that somebody wrote after the digits, in the shape that is right for the words."""
    if am := re.fullmatch(r"([дт][ае])(м[іы]н|с[іы]ң)", written):
        at = with_case(words, "at")
        return at + am[2][0] + ("ы" if is_back(at) else "і") + am[2][2]
    if written in ("дікі", "тікі", "нікі"):
        return f"{words}{'т' if words[-1] in VOICELESS else 'н' if words[-1] in VOWELS else 'д'}ікі"
    m = ENDING.fullmatch(written.replace("i", "і").replace("ə", "ә"))
    if not m or not written:
        return None
    if m["ord"]:
        words = ordinal(words)
    head, _, last = words.rpartition(" ")
    if m["col"]:
        if (head and not m["poss"]) or (not head and last not in DATA["collective"]):
            return None
        words = words if head else DATA["collective"][last]
        if m["we"]:
            words += "мыз" if is_back(words) else "міз"
    elif m["we"]:
        return None
    if m["pl"]:
        words = many(words)
    if m["adj"]:
        words = many(words)[:-2] + ("ық" if is_back(words.rpartition(" ")[2]) else "ік")
    case, needs_owner = case_of(m["case"]) if m["case"] else ("", False)
    is_owned = bool(m["poss"]) or needs_owner
    if is_owned:
        words = owned(words[:-1] + {"қ": "ғ", "к": "г"}[words[-1]] if m["adj"] else words)
    return with_case(words, case, owned=is_owned) if case else words


def tail(text: str, end: int, words: str) -> tuple[str, int]:
    """The words and the place together with an ending after it: "5-ке", "30%-ға", "112 ден", "2017 –ның"."""
    if m := SEPARATED.match(text, end):
        written = m[2] or m[4] or m[5]
        if written in ("нан", "нен") and OF_WHOM.search(rules.ahead(text, end)) and not MORE.match(text, m.end()):
            written = "і" + written
        if not (m[4] and written in WORDS_TOO) and (said := bent(words, written)):
            return said, m.end()
    return words, end


def value(written: str) -> tuple[int, str]:
    """The whole number and the decimals of what is written."""
    written = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3}){2,}|[1-9]\d{0,2}(?:,\d{3}){2,}|[1-9]\d{0,2}(?:\.\d{3}|,\d00)", written):
        return int(re.sub("[.,]", "", written)), ""
    whole, _, decimals = written.replace(",", ".").partition(".")
    return int(whole), decimals


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def clause(m: re.Match[str]) -> str:
    """The words around a place, up to the ends of its sentence."""
    ahead = re.split(r"[.!?|;]\s(?=[^\W\d_]{3})|\n", before(m))[-1]
    return ahead + " " + re.split(r"(?<=\w{3})[.!?|;]\s|\n", m.string[m.end() : m.end() + 80])[0]


def foreign(m: re.Match[str]) -> str:
    """Give "ru" or "en" when the words around a place are not Kazakh."""
    text = clause(m)
    if len(re.findall(r"[^\W\d_]{2,}", text)) < 3:
        text = before(m) + " " + after(m)
    if re.search(r"[әғқңөұүһі]", text.lower()):
        return ""
    words = re.findall(r"(?<!\w)[^\W\d_]+(?!\w)", text.lower())
    if set(words) & set(DATA["kazakh"]):
        return ""
    russian = [
        word
        for word in words
        if word in RUSSIAN["words"]
        or word in RUSSIAN["months"]
        or re.fullmatch(
            r"[а-яё]{2,}(?:ый|ий|ая|ое|ые|ется|ются|ого|его|ому|ой|ов|ами|ями|ах|ях|ть|ться|ение|ания|ция|ции|ла|ло|ости|ость|ство)",
            word,
        )
    ]
    if len(set(russian)) >= 2 or set(words) & set(RUSSIAN["sure"]):
        return "ru"
    if len([word for word in words if word in ENGLISH["words"]]) >= 2 and not re.search("[а-я]", text.lower()):
        return "en"
    return ""


def russian(number: int) -> str:
    """A number in Russian, as it stands before a masculine noun."""
    for size, one, few, rest in (
        (10**9, "миллиард", "миллиарда", "миллиардов"),
        (10**6, "миллион", "миллиона", "миллионов"),
        (1000, "тысяча", "тысячи", "тысяч"),
    ):
        if number >= size:
            times, left = divmod(number, size)
            last = 0 if 10 < times % 100 < 20 else times % 10
            said = "" if times == 1 else russian(times) + " "
            if size == 1000:
                said = re.sub("один $", "одна ", re.sub("два $", "две ", said))
            said += one if last == 1 else few if 1 < last < 5 else rest
            return said + (f" {russian(left)}" if left else "")
    if number < 20:
        return RUSSIAN["ones"][number]
    size, names = (100, RUSSIAN["hundreds"]) if number >= 100 else (10, ["", *RUSSIAN["tens"]])
    return names[number // size - 1] + (f" {russian(number % size)}" if number % size else "")


def russian_nth(number: int, end: str) -> str:
    """An ordinal in Russian: "пятнадцатого" with the end "ого"."""
    head, _, last = russian(number).rpartition(" ")
    if last in ("треть", "три"):
        said = "треть" + {"ого": "его", "ом": "ем", "ый": "ий", "ая": "я", "ое": "е"}[end]
    elif last in RUSSIAN["nth"]:
        said = RUSSIAN["nth"][last] + end
    elif last.endswith("десят"):
        said = {"пять": "пяти", "шесть": "шести", "семь": "семи", "восемь": "восьми"}[last[:-5]] + "десят" + end
    elif last == "девяносто":
        said = "девяност" + end
    elif last == "тысяч":
        return {"две тысячи": "двухтысячн"}.get(f"{head} {last}", f"{head} тысячн") + end
    else:
        said = last.removesuffix("ь") + end
    if head == "две" and last == "тысячи":
        return "двухтысячн" + end
    return f"{head} {said}" if head else said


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


class Rules(Steps):
    def prepare(self, text: str) -> str:
        text = re.sub(r"(?<!\w)(?<!\d )([Сс])а[ғг]\.? ?(?=\d)", r"\1ағат ", super().prepare(text))
        # "тағы2,5 миллиард" and "атады20 Желтоқсан" have lost a space.
        return re.sub(r"(?<=[а-яәғқңөұүһі]{3})(?=\d)", " ", text)

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        for what, by in self._phones():
            yield what, lambda m, by=by: self._in_russian(by(m)) if foreign(m) == "ru" else by(m)
        yield from self._foreign()
        yield from self._short_forms()
        yield from self._dates()
        yield from self._times()
        yield from self._sums()
        yield from self._romans()
        yield from self._amounts()
        yield from self._numbers()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places apart by a space are one after a short form's stop: "4 млн. 647 мың" has no new sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            last = out[-1] if out else None
            gap = text[last.end : place.start] if last else "-"
            if last and gap.strip() == "" and "\n" not in gap and text[last.end - 1] == "." and last.said[-1:] != ".":
                out[-1] = last._replace(end=place.end, said=last.said + gap + place.said)
            else:
                out.append(place)
        return out

    # The words of numbers.

    def _whole(self, number: int) -> str:
        if number >= 10**15:
            return self._digits(str(number))
        said = self.count(number)
        return f"бір {said}" if re.match("милли|трилл", said) else said

    def _digits(self, written: str) -> str:
        return " ".join(self.count(int(digit)) for digit in written if digit.isdigit())

    def _say(self, written: str) -> str:
        """A number as written. One with a zero ahead is said digit by digit, and "2,5" is "екі жарым"."""
        if written[0] == "0" and written.isdigit() and len(written) > 1:
            return self._digits(written)
        whole, decimals = value(written)
        if not decimals or not decimals.strip("0"):
            return self._whole(whole)
        if whole and decimals.rstrip("0") == "5":
            return f"{self._whole(whole)} жарым"
        if len(decimals) > 6:
            return f"{self._whole(whole)} бүтін {self._digits(decimals)}"
        names = ("оннан", "жүзден", "мыңнан", "он мыңнан", "жүз мыңнан", "миллионнан")
        return f"{self._whole(whole)} бүтін {names[len(decimals) - 1]} {self._whole(int(decimals))}"

    def _nth(self, number: int | str) -> str:
        return ordinal(self._whole(int(number)))

    def _groups(self, written: str) -> str:
        """Digits in the groups in which they are written, and eleven at once as people write a telephone number."""
        groups: list[str] = []
        for group in re.findall(r"\d+", written):
            if len(group) == 11:
                groups += re.findall(r"(\d)(\d{3})(\d{3})(\d\d)(\d\d)", group)[0]
            elif len(group) in (7, 10):
                groups += re.findall(r"\d{3}(?=\d{4})|\d\d", group)
            else:
                groups += re.findall(r"\d{3}(?!\d(?!\d))|\d{1,2}", group) if len(group) > 5 else [group]
        return ", ".join(self._digits(group) for group in groups)

    # Steps.

    def _names(self) -> Iterable[Step]:
        yield (
            rf"(?<![\w@])@[a-z_][\w.]*\w|(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?|{FILES})(?![^\W_])",
            lambda m: m[0],
        )
        yield r"#[^\W\d]\w*", lambda m: m[0]
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "жиырма төрт сағат, жеті күн"
        yield (
            (
                rf"(?<!\d)({YEAR})-(0\d|1[0-2])-([0-3]\d)[T ]([012]\d):([0-5]\d)(?::([0-5]\d))?"
                r"(?:\.\d+)?(?:Z|[+-]\d\d:?\d\d)?"
            ),
            lambda m: (
                f"{self._date(m[3], m[2], m[1])}, сағат {self._whole(int(m[4]))} {self._minutes(m[5])}".rstrip()
                + (f" {self._whole(int(m[6]))} секунд" if m[6] and int(m[6]) else "")
            ),
        )
        # "7 (жеті)" says the number twice.
        yield (
            rf"{START}(\d{{1,7}}) ?\(([а-яәғқңөұүһі ]+)\)",
            lambda m: self._whole(int(m[1])) if m[2].strip() == self._whole(int(m[1])) else None,
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*])\*(\d{1,4}(?:\*\d+)*)#",
            lambda m: "жұлдызша " + " жұлдызша ".join(self._digits(part) for part in m[1].split("*")) + " тор",
        )
        gap, free = r"[\s().–-]{0,4}", r"(?<![\w,/])(?<!\d\.)"
        yield (
            rf"{free}(\+\s?)(7(?:{gap}\d){{10}}|[1-689]\d(?:{gap}\d){{7,11}})(?!\d)",
            lambda m: f"плюс {self._groups(m[2])}",
        )
        yield rf"{free}[87](?:{gap}[678])(?:{gap}\d){{9}}(?!\d)", lambda m: self._groups(m[0])
        yield r"(?<![\w])\(\d{3,5}\)\s?\d{1,3}(?:[- ]\d\d){1,2}(?!\d)", lambda m: self._groups(m[0])
        yield rf"{free}7\d\d([- ])\d{{3}}[- ]?\d\d[- ]?\d\d(?![\w-]|[.,]\d)", lambda m: self._groups(m[0])
        yield (
            rf"{free}(?<![\d-])\d{{1,3}}[- ]\d\d[- ]\d\d(?![\w-]|[.,]\d)",
            lambda m: (
                self._groups(m[0])
                if PHONE.search(before(m)) or (m[0].count("-") == 2 and not self._rises(m[0]))
                else None
            ),
        )
        yield (
            rf"{free}(?<![\d-])\d{{5,7}}(?![\w-]|[.,]\d)",
            lambda m: self._groups(m[0]) if re.search(r"(?i)(?:тел|факс|телефон\w*)[.: ]*$", before(m)) else None,
        )
        yield (
            r"(?<![\w.,/-])(?!19|20)\d{4}(?![\w-]|[.,]\d| жыл)",
            lambda m: (
                f"{self._pair(m[0][:2])} {self._pair(m[0][2:])}"
                if re.match(" (?:қысқа )?(?:нөмірі|телефоны|байланыс орталығы)", after(m))
                or re.search(r"(?i)(?:центрі?|орталығы|қысқа нөмірі?|\W1\d{2,3},) $", before(m))
                else None
            ),
        )
        yield r"(?<=ISBN) ?:? ?[\d-]{10,17}(?!\w)", lambda m: f" {self._groups(m[0])}"
        # The number of a bank account.
        yield (
            r"(?<![\w-])[A-Z]{2}(?=\d)[\dA-Z]{12,}(?!\w)",
            lambda m: ", ".join(
                part if part.isalpha() else self._groups(part) for part in re.findall("[A-Z]+|\\d+", m[0])
            ),
        )
        yield (
            r"(?<![\w.,/-])\d{4,}(?: \d{4,})*(?![\w-]|[.,]\d)",
            lambda m: (
                self._groups(m[0])
                if (CODE.search(before(m)) and not re.match(rf" ?(?:{MONEYS}|жыл)", after(m)))
                or (len(m[0]) > 9 and m[0][-3:] != "000")
                else None
            ),
        )

    def _named(self, m: re.Match[str]) -> Said:
        if m[1][0] == "0" and len(m[1]) > 3:
            return None
        if len(m[1]) > 5:
            return f" {self._groups(m[1])}"
        said, end = tail(m.string, m.end(), self._pair(m[1]))
        return f" {said}", end

    def _pair(self, written: str) -> str:
        return self._digits(written) if written[0] == "0" else self._whole(int(written))

    def _rises(self, written: str) -> bool:
        numbers = [int(part) for part in re.findall(r"\d+", written)]
        return numbers == sorted(set(numbers))

    def _foreign(self) -> Iterable[Step]:
        """Numbers in Russian and English sentences, in their own language."""
        months = "|".join(RUSSIAN["months"])

        yield (
            rf"{START}(\d{{1,2}})(?= (?:{months})(?!\w))",
            lambda m: russian_nth(int(m[1]), "ого") if 0 < int(m[1]) < 32 else None,
        )
        yield (
            rf"(?<!\w)({months}) ({YEAR})(?! г)(?:, (\d\d?):(\d\d))?(?![\w:])",
            lambda m: (
                f"{m[1]} {russian_nth(int(m[2]), 'ого')} года"
                + (f", {russian(int(m[3]))} {'ноль ' * (m[4][0] == '0')}{russian(int(m[4]))}" if m[3] else "")
            ),
        )
        yield (
            r"(?<![\w.,/-])(\d\d?)\.(\d\d)\.((?:19|20)\d\d)(?![\w-]|\.\d)(?: г(?:ода|\.))?",
            lambda m: (
                f"{russian_nth(int(m[1]), 'ого')} {[*RUSSIAN['months']][int(m[2]) - 1]} "
                f"{russian_nth(int(m[3]), 'ого')} года"
                if is_date(m[1], m[2]) and foreign(m) == "ru"
                else None
            ),
        )
        yield rf"{LOOSE}({YEAR})(?= года(?!\w))", lambda m: russian_nth(int(m[1]), "ого")
        yield (
            rf"{LOOSE}(\d\d?):(\d\d)(?!\w|[:.,]\d)",
            lambda m: (
                f"{russian(int(m[1]))} {'ноль ' * (m[2][0] == '0')}{russian(int(m[2]))}" if foreign(m) == "ru" else None
            ),
        )
        # "в 2017/2018 учебном году"
        yield (
            rf"{START}({YEAR})([/–-])({YEAR}|\d\d)(?= (?:учебн(ый|ом|ого)|год(а|у|)(?!\w)))",
            lambda m: (
                f"{russian_nth(int(m[1]), end)}-{russian_nth(int(m[3]), end)}"
                if int(m[3]) % 100 == (int(m[1]) + 1) % 100 and (end := m[4] or {"": "ый", "а": "ого", "у": "ом"}[m[5]])
                else None
            ),
        )
        yield rf"{LOOSE}({YEAR})(?= году(?!\w))", lambda m: russian_nth(int(m[1]), "ом")
        yield (
            rf"{LOOSE}({YEAR}) г\.",
            lambda m: (
                None
                if foreign(m) != "ru"
                else f"{russian_nth(int(m[1]), 'ого')} года"
                if re.search(rf"(?:{months}) $", before(m))
                else f"{russian_nth(int(m[1]), 'ый')} год"
            ),
        )
        # "3-й этаж", "2-х комнатная".
        yield (
            rf"{LOOSE}(\d{{1,4}})-(й|го|м|я|е|х)(?!\w)",
            lambda m: (
                None
                if m[2] in "мяе" and foreign(m) != "ru"
                else {"2": "двух", "3": "трёх", "4": "четырёх"}.get(m[1])
                if m[2] == "х"
                else russian_nth(int(m[1]), {"й": "ый", "го": "ого", "м": "ом", "я": "ая", "е": "ое"}[m[2]])
            ),
        )
        yield (
            rf"{LOOSE}(\d{{1,9}})( ?%| (?:{longest_first(RUSSIAN['units'])})(?!\w))?{END}",
            lambda m: (
                russian(int(m[1])) + (self._russian_unit(int(m[1]), m[2].strip()) if m[2] else "")
                if (kind := foreign(m)) == "ru"
                else english(int(m[1])) + (" percent" if m[2] == "%" else m[2] or "")
                if kind == "en"
                else None
            ),
        )

    def _in_russian(self, said: Said) -> Said:
        """Digits of a telephone number in a Russian sentence."""
        digits = {self.count(digit): RUSSIAN["ones"][digit] for digit in range(10)}
        return re.sub(r"\w+", lambda m: digits.get(m[0], m[0]), said) if isinstance(said, str) else said

    def _russian_unit(self, number: int, unit: str) -> str:
        said, last = RUSSIAN["units"][unit], 0 if 10 < number % 100 < 20 else number % 10
        return " " + re.sub("ов$", "" if last == 1 else "а" if 1 < last < 5 else "ов", said)

    def _short_forms(self) -> Iterable[Step]:
        # "б.з.-дың": the words have this ending already.
        yield r"(?<![\w.])б\. ?з\.?-[дн]ың(?!\w)", lambda _: DATA["phrases"]["б.з"]
        yield (
            rf"(?<![\w.])({longest_first(DATA['phrases'])})(?:\.|(?!\w))(?!\w)",
            lambda m: self._stop(m, DATA["phrases"][m[1]]),
        )
        yield r"(?<![\w.])([тТжЖ])\. ?б(?:\.|(?!\w))(-\w+)?", self._others
        yield (
            rf"(?i)(?<![\w./-])({longest_first(DATA['slashed'])})(?![\w/-])\.?",
            lambda m: self._stop(m, self._same_size(m[0], DATA["slashed"][m[1].lower()])),
        )
        yield (
            rf"(?<=[^\W\d_]{{3}} )({longest_first(DATA['places'])})(?:\.|(?=,))(?!\w)",
            lambda m: self._place(m) if re.search(r"[А-ЯӘҒҚҢӨҰҮІ][\w-]+(?: [а-яәғқңөұүһі]+)? $", before(m)) else None,
        )
        yield (
            rf"(?i)(?<![\w./-])({longest_first(DATA['stops'])})\.(?![^\W\d_]|\.)",
            lambda m: None if foreign(m) == "ru" else self._stop(m, self._same_size(m[0], DATA["stops"][m[1].lower()])),
        )
        yield (
            rf"(?i)(?<![\w./@-])({longest_first(DATA['chat'])})(?![\w/-]|\.\w)",
            lambda m: self._same_size(m[0], DATA["chat"][m[1].lower()]),
        )
        names = longest_first({*DAYS, *(day.capitalize() for day in DAYS)})
        yield (
            rf"(?<![\w.-])({names})\.?{DASH}({names})(?!\w)",
            lambda m: f"{with_case(DAYS[m[1].lower()], 'from')} {with_case(DAYS[m[2].lower()], 'to')} дейін",
        )
        yield (
            (
                rf"(?<![\w.-])(?<!\d )({names})(?=(?:,? ?(?:және )?(?:{names}))*"
                r"\.?(?:\s?:|,? ?\d\d?[:.]\d\d| [–—-] | күн| сағат| демалыс|, жұма))\.?"
            ),
            lambda m: DAYS[m[1].lower()],
        )
        yield r"(?<!\w)([Тт])ел(?=\s?[:+\d])", lambda m: f"{m[1]}елефон"
        yield rf"{LOOSE}(?<![^\W\d_]-)(\d{{1,2}})[- ]?мкр\.?(?!\w)", lambda m: f"{self._nth(m[1])} шағын аудан"
        yield r"(?<=\d) ?мкр\.?(?!\w)", lambda _: " шағын ауданы"
        yield (
            rf"{LOOSE}(\d{{1,3}})(?:-| (?=сын|каб|қаб|пәт))(сур|кест|б|сын|каб|қаб|пәт)\.(?!\w)(?! үй)",
            # "6-сын." may be "алтысын" at the end of a sentence.
            lambda m: (
                None
                if m[2] == "сын" and self._whole(int(m[1]))[-1] in VOWELS and not re.match(rf" {LETTERS}", after(m))
                else self._stop(m, f"{self._nth(m[1])} {SHORT_PARTS[m[2]]}")
            ),
        )
        # A long number of a contract is no amount.
        yield r"№\s?(\d{7,})(?![\w/.-])", lambda m: f"нөмірі {self._groups(m[1])}"
        yield r"[№#]\s?(?=\d)|№\s?(?=[^\W\d_])", lambda _: "нөмірі "
        yield r"(?<![\w.])(бб?)\. ?(?=\d)", lambda m: "беттер " if m[1] == "бб" else "бет "
        yield rf"{LOOSE}(\d{{1,4}}) ?(бб?)\.", lambda m: self._stop(m, f"{self._whole(int(m[1]))} бет")

    def _same_size(self, written: str, said: str) -> str:
        return said.capitalize() if written[0].isupper() else said

    def _stop(self, m: re.Match[str], said: str) -> str:
        """A short form's words, with a full stop again when its stop ends the sentence too."""
        rest = after(m)
        ends = m[0].endswith(".") and re.match(rf"[\"»”)]*\s*(?:$|\n|\s[«\"]?(?!{R}+(?!\w))[А-ЯӘҒҚҢӨҰҮІA-Z][^.])", rest)
        if said.lower() in DATA["titles"] and rest.strip():
            return said + " " * rest[:1].isalnum()
        gap = " " if m[0].endswith(".") and (rest[:1].isalnum() or rest[:1] == "+") else ""
        return said + ("." if ends else gap)

    def _others(self, m: re.Match[str]) -> str:
        said = {"т": "тағы", "Т": "Тағы", "ж": "және", "Ж": "Және"}[m[1]]
        if m[2]:
            return bent(f"{said} басқалар", m[2][1:].removeprefix("лар")) or f"{said} басқалар"
        return (
            f"{said} басқа"
            if re.match(rf" {LETTERS}+(?:[лдт][ае]р){LETTERS}*(?!\w)", after(m))
            else self._stop(m, f"{said} басқалар")
        )

    def _place(self, m: re.Match[str]) -> str | None:
        """Say "Алматы қаласы" for "Алматы қ." and keep the stop only at the end of a text."""
        if len(m[1]) == 1 and not re.match(r"\s*(?:,|$|\n|[А-ЯӘҒҚҢӨҰҮІ]\w+ (?:көш|даң|ауд)|\d)", after(m)):
            return None
        return DATA["places"][m[1]] + ("." if m[0].endswith(".") and not after(m).strip() else "")

    def _date(self, day: str, month: str, year: str) -> str:
        return f"{self._nth(year)} жылғы {self._nth(day)} {MONTH_NAMES[int(month) - 1]}"

    def _day(self, day: str, month: str) -> str:
        return f"{self._nth(day)} {MONTH_NAMES[int(month) - 1]}"

    def _until(self, said: str, rest: str) -> str:
        """The date with the ending that "дейін" and "бастап" ask for, where the writer left it out."""
        limit = re.match(" (дейін|бастап)", rest)
        return with_case(said, "to" if limit[1] == "дейін" else "from") if limit else said

    def _dates(self) -> Iterable[Step]:
        ends = r"(?!\d|[./]\d)(?:\s?(?P<word>ж\.?(?!\w)|жыл[а-яғқңі]*(?!\w)))?"

        def full(m: re.Match[str]) -> Said:
            day, month, year = m["day"], m["month"], m["year"]
            if not is_date(day, month):
                return None
            if len(year) == 2:
                year = f"20{year}" if int(year) < 60 else f"19{year}"
            word = m["word"] or ""
            days = f"{self._nth(m['first'])}-{self._nth(day)}" if m["first"] else self._nth(day)
            name = MONTH_NAMES[int(month) - 1]
            if word.startswith("жыл") and word != "жыл":
                return f"{days} {name} {self._nth(year)} {word}"
            said = f"{self._nth(year)} жылғы {days} {name}"
            if word.endswith(".") and not after(m).strip():
                said += "."
            return tail(m.string, m.end(), self._until(said, after(m)))

        yield (
            r"(?<![\w.,/:])(?<!\d-)(?:(?P<first>\d{1,2})[-–](?=\d{1,2}\.))?"
            r"(?P<day>\d{1,2})(?P<sign>[./-])(?P<month>\d{1,2})(?P=sign)(?P<year>\d{4}|(?<!-)\d\d)" + ends,
            full,
        )
        yield (
            rf"{START}({YEAR})-(0\d|1[0-2])-([0-3]\d)(?![\w-])",
            lambda m: tail(m.string, m.end(), self._date(m[3], m[2], m[1])) if is_date(m[3], m[2]) else None,
        )
        # "20.12-31.12 аралығында", "1.03-нан 15.03-ке дейін" and "27.12-де": a decimal has a comma in Kazakh.
        days = r"(\d\d?)\.(0[1-9]|1[0-2])"
        yield (
            rf"{START}{days}( ?[-–—] ?){days}(?![\w%]|[.,:]\d)(?! ?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                f"{self._day(m[1], m[2])}{m[3]}{self._day(m[4], m[5])}"
                if is_date(m[1], m[2])
                and is_date(m[4], m[5])
                and not CLOCK.search(before(m))
                and (max(int(m[1]), int(m[4])) > 24 or re.match(" (?:аралығ|арасын|күн|дейін)", after(m)))
                else None
            ),
        )
        yield (
            rf"{LOOSE}{days}(?=-(?:[дт][ае]|[дт][ае]н|нан|нен|[гк]е|[ғқ]а)(?!\w))",
            lambda m: (
                tail(m.string, m.end(), self._day(m[1], m[2]))
                if is_date(m[1], m[2])
                and not CLOCK.search(before(m))
                and (int(m[1]) > 24 or re.search(rf"(?<![\d.,]){days}(?![\d%])", before(m) + "|" + after(m)))
                else None
            ),
        )
        yield (
            rf"{LOOSE}{days}(?=\s?: ?[^\W\d]|\. [а-яәғқңөұүһі]| [–—] [^\W\d])",
            lambda m: self._day(m[1], m[2]) if is_date(m[1], m[2]) and LINE_START.search(before(m)) else None,
        )
        # "05.09 күні", "01.02-ге дейін".
        yield (
            (
                rf"{LOOSE}(\d\d?)\.(\d\d)(?![\w%]|[.,:]\d)"
                r"(?=(?:-\d\d\.\d\d)?(?: күн| туған|(?: ?-? ?(?:[гк]е|[ғқ]а|[дт][ае]н|нан))? (?:дейін|бастап)))"
            ),
            lambda m: (
                tail(m.string, m.end(), self._until(self._day(m[1], m[2]), after(m)))
                if is_date(m[1], m[2]) and not CLOCK.search(before(m))
                else None
            ),
        )
        # "3, 5 және 7 сәуірде", "19-21 қараша", "5-мамыр".
        yield (
            (
                rf"{LOOSE}(\d{{1,2}})(?:-?[ыі]?н?ш[ыі])?(?:(?={CHAIN}\s?{MONTH})|-(?={MONTH})"
                rf"|(?={CHAIN} (?:{longest_first(SHORT_MONTHS)})(?:\.|,? {YEAR}| [—–]|,? \d\d?:\d\d))"
                rf"|(?={CHAIN} {SURE_MONTH})|(?<=, \d)(?= {LAST_MONTH})|(?<=, \d\d)(?= {LAST_MONTH}))"
            ),
            lambda m: self._nth(m[1]) + " " * m[0].endswith("-") if 0 < int(m[1]) < 32 else None,
        )
        yield rf"(?<=\d )(?i:{SHORT_MONTH})", lambda m: SHORT_MONTHS[m[1].lower()]
        yield rf"(?<=\d ){LAST_MONTH}", lambda m: SHORT_MONTHS[m[1].lower()]
        month_ahead = re.compile(rf"(?i)(?:{longest_first(MONTHS)}|{longest_first(SHORT_MONTHS)}){LETTERS}*[.,]? $")
        yield (
            rf"{LOOSE}({YEAR})(?![\w-]|[.,:/]\d| ?(?:жыл|ж(?!\w)))(?:(?=, \d{{1,2}} {MONTH}))?",
            lambda m: (
                f"{self._nth(m[1])} жыл"
                if (re.search(r"\d", before(m)[-20:]) and month_ahead.search(before(m)))
                or re.match(rf", \d{{1,2}} {MONTH}", after(m))
                else None
            ),
        )
        # "2022/23" and "2022-23" are the two years of a season or of a school year.
        yield (
            rf"{START}({YEAR})[-/–]({YEAR}|\d\d)(?![\w-]|[.,:/]\d| ?ж)",
            lambda m: f"{self._nth(m[1])}-{self._nth(m[2])}" if int(m[2]) % 100 == (int(m[1]) + 1) % 100 else None,
        )
        # "(1845-1904)" is a life.
        yield (
            rf"(?<=\()({YEAR})( ?[-–—] ?)({YEAR})(?=\))",
            lambda m: f"{self._nth(m[1])}{m[2]}{self._nth(m[3])} жылдар" if int(m[1]) < int(m[3]) else None,
        )
        yield rf"{LOOSE}(\d{{3,4}}|\d\d(?=(?:-?ш[ыі])? ?жж))(?:-?ш[ыі])? ?(ж\. ?ж|жж?)(?:\.|(?!\w))", self._year
        yield rf"(?<={R}|\d) ?(ғ\.ғ|ғғ?)\.", self._century

    def _year(self, m: re.Match[str]) -> Said:
        """Say a year: "2022 ж." is "жыл", "жылы", "жылғы" or "жылдан" by what comes next."""
        said, rest = self._nth(m[1]), after(m).lstrip()
        if len(m[2]) > 1:
            return f"{said} {'жылдары' if re.match(f'(?!аралығ|арасын){LETTERS}', rest.lower()) else 'жылдар'}"
        if re.match(r"-[а-яғқңі]", rest):
            return tail(m.string, m.end(), f"{said} жыл")
        if re.match(r"(?:басы|соңы|аяғы|ортасы|көктем|жазы|күзі|қысы|\d-(?:тоқсан|жарты))", rest) or re.match(
            rf"(?:{longest_first(MONTHS)})(?:ын|ін|ы |і )", rest
        ):
            word = "жылдың"
        elif re.match("(?:бастап|бері|кейін)", rest):
            word = "жылдан"
        elif re.match("(?:дейін|қарай)", rest):
            word = "жылға"
        elif re.match(rf"\d{{1,2}}(?:-?[ыі]?н?ш[ыі])?[- ]{MONTH}", rest):
            word = "жылғы"
        elif re.match(r"[^\W\d_]", rest) and "\n" not in after(m)[:2]:
            word = "жылы"
        else:
            return f"{said} жыл" + ("." if m[0].endswith(".") and not rest else "")
        return f"{said} {word}"

    def _century(self, m: re.Match[str]) -> str:
        rest = after(m).lstrip()
        end = "." if not rest else ""
        of = "дың" if re.match("(?:басы|соңы|аяғы|ортасы|екінші|бірінші|[IІ]+ )", rest) else ""
        return f" ғасыр{'лар' if len(m[1]) > 1 else ''}{of}{end}"

    def _minutes(self, written: str) -> str:
        minutes = int(written)
        return "" if not minutes else f"нөл {self._whole(minutes)}" if minutes < 10 else self._whole(minutes)

    def _clock(self, hours: str, minutes: str) -> str:
        """Say a time: "9:30" is "тоғыз жарым", and after noon "жиырма бір отыз"."""
        if minutes == "30" and 0 < int(hours) < 13:
            return f"{self._whole(int(hours))} жарым"
        return f"{self._whole(int(hours))} {self._minutes(minutes)}".strip()

    def _times(self) -> Iterable[Step]:
        hour, minute = r"([01]?\d|2[0-4])", r"([0-5]\d)"
        yield (
            rf"{START}(\d{{1,2}}):([0-5]\d):([0-5]\d)(?![\w:]|[.,]\d)",
            lambda m: f"{self._whole(int(m[1]))} сағат {self._whole(int(m[2]))} минут {self._whole(int(m[3]))} секунд",
        )
        yield (
            rf"{START}(\d{{1,2}}):([0-5]\d[.,]\d{{1,3}})(?![\w:])",
            lambda m: (
                f"{self._whole(int(m[1]))} минут {self._say(m[2].lstrip('0') if m[2][1] != '.' else m[2])} секунд"
            ),
        )
        yield (
            (
                rf"{START}{hour}[:.-]{minute}{DASH}{hour}[:.-]{minute}(?![\w:%-]|[.,/]\d)"
                rf"(?! ?(?:дейін|{BIGS}|{UNIT}|{MONEYS}|есе|пайыз))"
            ),
            self._hours,
        )
        yield (
            rf"{LOOSE}{hour}:{minute}(?!\d|[:/]\d|[.,]\d| 000)",
            lambda m: None if self._is_score(m) else self._at(m),
        )
        yield (
            rf"{LOOSE}{hour}\.{minute}(?!\d|[:/]\d|[.,]\d)(?! ?(?:{BIGS}|{UNIT}|{MONEYS}|%|есе|пайыз))",
            lambda m: (
                self._at(m)
                if CLOCK.search(before(m))
                or (
                    re.match(r"-(?:[дт][ае]|[дтн][ае]н|[гғкқ][ае])(?!\w)", after(m))
                    and (m[2] in ("00", "30") or m[1][0] == "0")
                )
                else None
            ),
        )
        yield (
            rf"{LOOSE}{hour}-(00|30|45)(?![\w:]|[.,]\d)(?! аралығ)",
            lambda m: self._at(m) if CLOCK.search(before(m)) else None,
        )
        yield (
            rf"{LOOSE}(\d{{1,2}}) (?:д[ае]|т[ае])(?= [^\W\d_]|[.,!?]|$)",
            lambda m: with_case(self._whole(int(m[1])), "at") if CLOCK_WORD.search(before(m)) else None,
        )
        yield (
            rf"{LOOSE}(\d{{1,3}}) ?: ?([1-9]\d{{0,2}}(?: \d{{3}})+|\d{{4,7}})(?![\w:]|[.,]\d)",
            lambda m: f"{with_case(self._whole(int(m[1])), 'to')} {self._say(m[2])}",
        )
        yield (
            rf"{LOOSE}(\d{{1,3}})(?: : |:)(\d{{1,3}})(?![\w:]|[.,]\d)(?!\s?=)",
            lambda m: f"{self._whole(int(m[1]))} {self._whole(int(m[2]))}",
        )

    def _at(self, m: re.Match[str]) -> Said:
        said = self._clock(m[1], m[2])
        if loose := re.compile(r" [дт][ае](?!\w)").match(m.string, m.end()):
            return with_case(said, "at"), loose.end()
        return tail(m.string, m.end(), said)

    def _is_score(self, m: re.Match[str]) -> bool:
        if CLOCK_WORD.search(before(m)):
            return False
        return bool(SCORE_AHEAD.search(before(m)) or SCORE_AFTER.match(after(m).lstrip()))

    def _hours(self, m: re.Match[str]) -> str | None:
        """Say opening hours: "9:00-18:00" is "тоғыздан он сегізге дейін"."""
        dotted = ":" not in m[0]
        if (
            dotted
            and not CLOCK.search(before(m))
            and not (m[2][1] in "05" and m[4] in ("00", "30") and len(m[1] + m[3]) > 2)
        ):
            return None
        first, last = self._clock(m[1], m[2]), self._clock(m[3], m[4])
        if re.match(r"\s?(?:аралығ|арасын)", after(m)):
            return f"{first} {with_case(first, 'with')[-3:]} {last}"
        return f"{with_case(first, 'from')} {with_case(last, 'to')} дейін"

    def _sums(self) -> Iterable[Step]:
        signs = r"(?:\s?[-−–+*×xXхХ÷/]\s?|:| : )"
        yield (
            rf"{START}{N}(?:{signs}{N})+\s?=(?:\s?[-−]?{N}|\s?\?)?(?!\w)",
            lambda m: " ".join(
                SUMS.get(part) or ("неше" if part == "?" else self._say(part))
                for part in re.findall(rf"{N}|[^\s\d]", m[0])
            ),
        )
        yield (
            rf"{START}{N}(?: ?[+×*÷] ?{N})+{END}",
            lambda m: (
                " ".join(SUMS.get(part) or self._say(part) for part in re.findall(rf"{N}|[+×*÷]", m[0]))
                if "×" not in m[0] and "*" not in m[0]
                else None
            ),
        )
        yield (
            rf"{START}({N}) ?[xXхХ×*] ?({N})(?: ?[xXхХ×*] ?({N}))?(?![\d])",
            self._sizes,
        )
        # "x4" and "2x", but not "x64" of a program.
        yield r"(?<!\S)[xх×](?!64|86|32)(\d{1,3})(?![\w%/-]|[.,]\d)", lambda m: f"көбейту {self._whole(int(m[1]))}"
        yield rf"{LOOSE}(\d{{1,3}}(?:[.,]\d)?)(?:[xх]| ?×)(?![\w/-]| ?\d)", lambda m: f"{self._say(m[1])} есе"
        yield r"(?<=[\w)₸$€₽%]) ?= ?(?=[\w(₸$€₽-])", lambda _: " тең "

    def _sizes(self, m: re.Match[str]) -> Said:
        """A size: "60x90 см" is "алпысқа тоқсан сантиметр"."""
        parts = [self._say(part) for part in m.groups() if part]
        said = " ".join([*(with_case(part, "to") for part in parts[:-1]), parts[-1]])
        return self._with_unit(m, said)

    def _romans(self) -> Iterable[Step]:
        def say(m: re.Match[str]) -> Said:
            digits, rest, ahead = m[0].translate(CYRILLIC_ROMAN), after(m), before(m)
            if not digits or roman(number := from_roman(digits)) != digits:
                return None
            if re.search(r"\d-$", ahead):
                return self._whole(number)
            is_long = len(digits) > 1 and not foreign(m)
            in_range = re.search(rf"(?<!\w){R}+\s?[-–—]\s?$", ahead) and is_long
            listed = re.match(rf"(?:,| және| мен) {R}{{2,}}(?!\w)", rest) and not foreign(m)
            named = (
                listed
                or ROMAN_NOUN.match(rest)
                or KINGS.search(ahead)
                or (rest[:2] == ". " and LINE_START.search(ahead))
            )
            if not named and not (
                len(digits) > 1 and (in_range or re.match(rf"{DASH}{R}", rest) or not re.match(r"[ -]?[A-Za-z]", rest))
            ):
                return None
            said, end = tail(m.string, m.end(), self._whole(number))
            if "нші" in said[-8:] or "ншы" in said[-8:]:
                return said, end
            said, end = tail(m.string, m.end(), self._nth(number))
            hyphen = re.compile(rf"-(?=[^\W\d_]{{3}})(?!{R}+(?!\w))").match(m.string, end)
            return (f"{said} ", hyphen.end()) if hyphen else (said, end)

        yield ROMAN, say

    def _amounts(self) -> Iterable[Step]:
        """Numbers with money, thousands, units, percent and degrees."""
        minus = r"(?:(?<![^\s(«\".…])([-−–+±~≈<>≤≥]\s?))?"
        big = rf"(?:\s?({BIGS})\.?)?"
        yield (
            rf"{minus}(?<![\w.,/:])([$€₸₽£¥]) ?({N})(?:([-–])({N}))?{big}",
            lambda m: self._amount(m, m[1], m[3], m[5], m[6], MONEY[m[2]]),
        )
        yield (
            rf"{LOOSE}({N}) ?[-–] ?({N})(?: ?({BIGS}))? ?(?:({MONEYS})|({UNIT}))(?P<per>{PER_UNIT})",
            lambda m: self._amount(m, None, m[1], m[2], m[3], MONEY.get(m[4] or "") or UNITS[m[5]]),
        )
        yield (
            (
                rf"{minus}(?:{LOOSE}|(?<=[БB]/))({N})(?:\s?({BIGS})\.?)?(\+)?"
                rf"(?: ?(?:({MONEYS})(?![^\W_])\.?|(%)|(°) ?([CСFФ])?(?!\w)"
                rf"|-?({UNIT})(?:\.(?=\s?[а-яәғқңөұүһі\d(,)]))?))(?P<per>{PER_UNIT})?"
            ),
            self._measured,
        )
        yield (
            rf"{minus}{LOOSE}({N})\s?({BIGS})(?:\.(?=\s?[а-яәғқңөұүһі\d$€₸])|\.(?=\w))?(?P<per>{PER_UNIT})?",
            lambda m: self._amount(m, m[1], m[2], None, m[3], ""),
        )

    def _measured(self, m: re.Match[str]) -> Said:
        sign, written, big, plus, money, percent, degree, scale, unit = m.groups()[:9]
        ahead = before(m)
        if unit:
            glued = m.string[m.end(2) : m.start(9)]
            if len(unit) == 1 and ("-" in glued or unit in "ВV") and re.match(r" ?-?(?:сын|кл)", after(m)):
                return None
            if "-" in glued and len(unit) == 1:
                return None
            if unit == "г" and re.fullmatch(YEAR, written) and re.match(r"\.", after(m)):
                return f"{self._nth(written)} жыл", m.end()
            if unit in ("В", "с", "т", "г", "м", "m", "V", "W", "g", "Н") and (
                DEVICE.search(ahead + written) or ADDRESS.search(ahead)
            ):
                return None
            if re.fullmatch(r"[а-я]{1,2}m?", unit) and re.match(r"\. ?[а-яғқә]\.", after(m)):
                return None
            # "180 см 2" has lost the small figure.
            if unit in ("м", "см", "км", "мм", "дм") and (small := re.match(r" ([23])(?=[.,;)]|$)", after(m))):
                word = {"2": "шаршы", "3": "текше"}[small[1]]
                return f"{self._say(written)} {word} {UNITS[unit]}", m.end() + 2
        name = MONEY.get(money or "") or (percent and "пайыз") or (degree and "градус") or UNITS.get(unit or "", "")
        if degree and scale in ("F", "Ф"):
            name = "градус Фаренгейт"
        if unit == "м" and not (big or m["per"]) and (tall := re.fullmatch(r"([12])[.,]([1-9]\d)", written)):
            # "1,90 м" is how tall somebody is.
            return tail(m.string, m.end(), f"{self._whole(int(tall[1]))} метр {self._whole(int(tall[2]))} сантиметр")
        said = self._amount(m, sign, written, None, big, name)
        if plus and isinstance(said, tuple):
            return said[0].replace(f" {name}", f" плюс {name}"), said[1]
        return said

    def _amount(
        self, m: re.Match[str], sign: str | None, first: str, last: str | None, big: str | None, name: str
    ) -> Said:
        said = self._say(first) + (f"-{self._say(last)}" if last else "")
        said += (f" {BIG[big]}" if big else "") + (f" {name}" if name else "")
        if big == "К" and first in ("2", "4", "8"):
            return None
        if per := m.groupdict().get("per"):
            said = f"{PER[per.strip(' /')]} {said}"
        end = m.end()
        if m[0].endswith(".") and not after(m).strip(' )»"\n'):
            end -= 1
        said, end = tail(m.string, end, said)
        return self._signed(m, sign, said), end

    def _signed(self, m: re.Match[str], sign: str | None, said: str) -> str:
        """The words with a minus only where one is meant: a dash in front of a number is mostly a dash."""
        if not sign:
            return said
        mark, gap = sign[0], sign[1:]
        if mark in "-−–":
            is_minus = (
                not gap
                and not re.search(r"(?:\d|ж\.?|%)\s*$", before(m))
                and (
                    re.search("градус|пайыз", said)
                    or mark == "−"
                    # "-3, күндіз +6"
                    or re.search(r"(?<!\w)\+\d\d?(?![\w(-]| ?[\d(])[^.!?\n]{0,20}$", before(m))
                    or re.match(r"[^.!?\n]{0,20}\s\+\d\d?(?![\w(-]| ?[\d(])", after(m))
                    or COLD.search(before(m))
                    or re.search("градус|°", after(m))
                    or before(m)[-1:] == "("
                    or "жарым" in said
                    or "бүтін" in said
                )
            )
            return f"минус {said}" if is_minus else f"{sign}{said}"
        if mark in "<>≤≥":
            words = {"<": "аз", ">": "көп", "≤": "аспайтын", "≥": "кем емес"}
            return f"{with_case(said, 'from')} {words[mark]}"
        if mark in "~≈" and before(m).lower().endswith("шамамен "):
            return said
        return {"+": "плюс ", "±": "плюс-минус ", "~": "шамамен ", "≈": "шамамен "}[mark] + said

    def _numbers(self) -> Iterable[Step]:
        yield (
            rf"{LOOSE}(\d{{1,3}})/(\d{{1,3}})(?![\w/]|[.,]\d)",
            self._slash,
        )
        yield (
            r"(\d*)([½¼¾⅓⅔])",
            lambda m: self._with_unit(
                m, (f"{self._whole(int(m[1]))} бүтін " if m[1] else "") + self._share(*FRACTION_SIGNS[m[2]])
            ),
        )
        yield (
            r"(?<![\w.,/:-])\d{1,4}(?:\.\d{1,4}){2,}(?![\w]|[.,]\d)",
            lambda m: " нүкте ".join(self._whole(int(part)) for part in m[0].split(".")),
        )
        # "Заңның 299-1-бабы": the second number is a part of the name of the first.
        yield (
            rf"{START}(\d{{1,4}})-(\d{{1,2}})(?=[- ]?(?:баб|бап|тармақ|тармағ))",
            lambda m: (f"{self._whole(int(m[1]))} {self._nth(m[2])} ", m.end() + 1) if int(m[2]) < int(m[1]) else None,
        )
        # "1-2 орынды бөлісті": both share a place.
        yield (
            rf"{START}(\d{{1,2}})[-–](\d{{1,2}})(?= орын(?:ды|дарды) (?:ал|иелен|бөліс|жеңіп))",
            lambda m: f"{self._nth(m[1])}-{self._nth(m[2])}" if int(m[1]) < int(m[2]) else None,
        )
        # "2-, 3- және 4-сыныптар"
        yield (
            rf"{START}(\d{{1,3}})-(?=(?:(?:,|,? (?:және|мен|бен|пен|немесе)) ?\d{{1,3}}-)+({LETTERS}{{3,}}))",
            lambda m: None if CARDINAL_NOUN.match(m[2]) else self._nth(m[1]),
        )
        # "Лексус-570", "ЖЭО-2-ні", "SO2", "Экспо 2017" and "A4".
        yield (
            r"(?<=[^\W\d_])[-–]?(\d+)(?![\w]|[.,:/]\d|-\d)",
            self._named,
        )
        yield (
            r"(?<=[^\W\d_])-?(\d+)(?=[^\W\d_])",
            lambda m: f" {self._digits(m[1]) if len(m[1]) > 4 else self._pair(m[1])} ",
        )
        # "ВВП-6.4" is a model, "1,2,3" and "16,0,0,235" are lists, and "1,2-ші" is two ordinals.
        yield (
            r"(?<=[^\W\d_])[-–](\d{1,3})\.(\d{1,3})(?!\w|[.,]\d)",
            lambda m: f" {self._whole(int(m[1]))} нүкте {self._pair(m[2])}",
        )
        yield (
            rf"{START}(?!\d+(?:,\d{{3}})+{END})\d{{1,3}}(?:,\d{{1,3}}){{2,}}{END}",
            lambda m: ", ".join(self._whole(int(part)) for part in m[0].split(",")),
        )
        yield (
            rf"{START}(\d{{1,2}}),(\d{{1,2}})(?=(-?[іы]?н?ш[іы]|[- ](?:сынып|сыныб|курс|қабатт))(?!\w*ты)\w*)",
            lambda m: (
                f"{self._nth(m[1])}, {self._nth(m[2])}" + " " * (m[3][0] == "-" and "ш" not in m[3]),
                m.end() + (len(m[3]) if "ш" in m[3] else m[3][0] == "-"),
            ),
        )
        # "3.1 Негізгі ұғымдар" and "Кесте 3.1" are no decimals.
        yield (
            rf"{START}(\d{{1,2}})\.(\d{{1,2}})(?=\.? [А-ЯӘҒҚҢӨҰҮІ]|$|[\s,;)])(?!\.\d)",
            lambda m: (
                f"{self._whole(int(m[1]))} нүкте {self._whole(int(m[2]))}"
                if re.search(r"(?i)(?:сурет|кесте|тарау|бөлім|тармақ)\w* $", before(m))
                or (LINE_START.search(before(m)) and re.match(r"\.? [А-ЯӘҒҚҢӨҰҮІ]", after(m)))
                else None
            ),
        )
        yield rf"{START}(0\d)\.(\d\d){END}", lambda m: f"{self._digits(m[1])} {self._pair(m[2])}"
        yield (
            rf"{LOOSE}(\d{{1,4}})(?:st|nd|rd|th)(?!\w)",
            lambda m: english_nth(int(m[1])) if re.match(" [A-Za-z]", after(m)) else self._nth(m[1]),
        )
        yield rf"(?:(?<![^\s(«\".…])([-−–+±~≈<>≤≥]))?{LOOSE}({N})(\+)?(?![\d])", self._plain
        yield r"\d+", lambda m: self._digits(m[0]) if m[0][0] == "0" or len(m[0]) > 9 else self._whole(int(m[0]))

    def _share(self, part: int, whole: int) -> str:
        return "жарты" if (part, whole) == (1, 2) else f"{with_case(self._whole(whole), 'from')} {self._whole(part)}"

    def _slash(self, m: re.Match[str]) -> Said:
        """What a slash means: "1/3" is a share, "120/80" a pressure, "45/2" a house and "20/20" a name."""
        first, last = int(m[1]), int(m[2])
        if re.match("[ -](?:сынып|сыныб|курс)", after(m)):
            return f"{self._nth(first)} {self._nth(last)}"
        if PRESSURE.search(before(m)) or (90 <= first <= 220 and 50 <= last <= 130 and last < first):
            return f"{with_case(self._whole(first), 'to')} {self._whole(last)}"
        if m[1][0] == "0" or (first >= last and m[0] != "10/10") or last > 100 or self._is_place(m):
            sign = " бөлшек " if self._is_place(m) else " "
            return tail(m.string, m.end(), f"{self._whole(first)}{sign}{self._whole(last)}")
        return self._with_unit(m, self._share(first, last))

    def _is_place(self, m: re.Match[str]) -> bool:
        return bool(ADDRESS.search(before(m)) or re.match(" ?-?қабат", after(m)))

    def _with_unit(self, m: re.Match[str], said: str) -> tuple[str, int]:
        if unit := re.compile(rf"\s?({UNIT})").match(m.string, m.end()):
            return tail(m.string, unit.end(), f"{said} {UNITS[unit[1]]}")
        return tail(m.string, m.end(), said)

    def _plain(self, m: re.Match[str]) -> Said:
        sign, written, plus = m.groups()
        end, rest, ahead = m.end(), after(m), before(m)
        said = f"{self._say(written)} плюс" if plus else self._say(written)
        if "," in written and ADDRESS.search(ahead):
            return ", ".join(self._whole(int(part)) for part in written.split(","))
        if not plus and written.isdigit() and written[0] != "0":
            number = int(written)
            if self._is_nth(number, ahead, rest):
                nth = self._nth(number)
                if bent(said, (SEPARATED.match(m.string, end) or ["", "", ""])[2] or ""):
                    said, end = tail(m.string, end, said)
                else:
                    said = nth
                    if re.match(r"[-–—] ?(?:үй|[^\W\d_](?:[^\W\d_]{2}|(?!\w)))", rest):
                        said, end = f"{nth} ", end + 1 + (rest[1] == " ")
                return self._signed(m, sign, said), end
        said, end = tail(m.string, end, said)
        if end == m.end() and (noun := NOUN.match(m.string, end)) and written.isdigit():
            said = f"{said if CARDINAL_NOUN.match(noun[1]) else self._nth(int(written))} "
            end = noun.end()
        elif end == m.end() and written.isdigit() and (gap := re.match(r"- (?=[а-яәғқңөұүһі])", rest)):
            # "Тәуелсіздіктің 25- жылдығы", and "оның 11- қолдау алды" where the ending is lost.
            if re.match("- жылды[қғ]", rest):
                said, end = f"{said} ", end + gap.end()
            elif re.match("- (?:орын|қабат|үй|пәтер|мектеп)", rest) or NTH.match(rest[1:]):
                said, end = f"{self._nth(int(written))} ", end + gap.end()
            elif re.search(r"(?i)(?<!\w)(?:оның|олардың|соның)(?: ішінде)? $", ahead):
                said, end = f"{owned(said)} ", end + gap.end()
        elif end == m.end() and written.isdigit() and re.match(r"-[А-Е](?![\w-])", rest) and int(written) < 13:
            said, end = f"{self._nth(int(written))} ", end + 1
        elif (step := re.compile(r"\.(?=[^\W\d_])").match(m.string, end)) and LINE_START.search(ahead):
            said, end = f"{said}. ", step.end()
        return self._signed(m, sign, said), end

    def _is_nth(self, number: int, ahead: str, rest: str) -> bool:
        """Whether the words after a number make it an ordinal without a hyphen: "2024 жылы", "9 «А» сыныбы"."""
        if (rest[:1] == "," and ADDRESS.search(ahead)) or re.match(r"[ -]\w+[дтн][ае]н (?:тұр|құрал)", rest):
            return False
        if re.search(rf"(?<!\d){YEAR}[-–—]$", ahead) and re.match(r" ?(?:оқу )?ж(?:ыл|ж?(?!\w))", rest):
            return True
        if number > 99 and re.match(rf"{CHAIN} ?ж(?:ж|\. ?ж|\.т)?(?!\w)", rest):
            return True
        if year := re.match(
            rf"{CHAIN}(?:[ -]| [-–—] ?|[–—] ?| ?(?=ж))(?:оқу |қаржы |күнтізбелік )?({YEAR_WORD})", rest
        ):
            word = year[1]
            if number >= 1000:
                return number < 2200 and not (LASTS.match(rest) or (number < 1700 and LASTS_OR_DATE.match(rest)))
            if number > 99 and re.match("жыл(?:дан баст|ға дейін|дың)", rest.lstrip(" -")):
                # "988 жылдан бастап" is a date, and "120 жылдан кейін" may not be.
                return not LASTS.match(rest)
            return bool(re.match("жылы$|жылғы|жылдары|жылында", word)) and (
                number > 99 or (number % 10 == 0 and "дар" in word)
            )
        if re.match(rf"{CHAIN} (?:оқу|қаржы) жыл", rest):
            return True
        if NTH.match(rest) or CLASS.match(rest) or (number < 13 and QUOTED_CLASS.match(rest)):
            return True
        if number > 99 and re.match(r"[ -](?:бөлме(?!лі)|кеңсе|офис|бутик|каб)", rest):
            return True
        if ROOM.match(rest) and OFFICE.search(ahead):
            return True
        if number < 4 and re.match(r" орын(?=\s?(?:[:;,.)–—-]|$))", rest):
            return True
        # "21, 24 және 27 мектептің" are the names of schools, and "24 мектептің" may count them.
        if LISTED.match(rest) and (
            re.match(r",| (?:және|мен|бен|пен) (?:№ ?)?\d", rest)
            or re.search(r"\d(?:,| және| мен| бен| пен) (?:№ ?)?$", ahead)
        ):
            return True
        if LINE_START.search(ahead) and re.match(" (?:Дәріс|Сабақ|Тарау|Бөлім|Тақырып|Тапсырма)(?!\\w)", rest):
            return True
        if PARTS.match(rest) or (HEADING.match(rest) and SENTENCE_START.search(ahead)):
            return True
        if HOUSE.match(rest) and ADDRESS.search(ahead):
            return True
        # "№ 5 мектеп" is said as "бесінші мектеп".
        return bool(
            re.search(r"№\s?$", ahead)
            and re.match(r" (?!және|мен|бен|пен|бойынша|арқылы|туралы)(?:[а-яәғқңөұүһі]{3}|үй)", rest)
        )

    def _words(self) -> Iterable[Step]:
        yield (
            rf"(?<=[^\W\d_] )({longest_first(DATA['free_units'])})(?![\w/.²³])",
            lambda m: tail(m.string, m.end(), UNITS.get(m[1]) or MONEY.get(m[1]) or BIG[m[1]]),
        )
        yield r"(?<![\w%])%(?!\w)", lambda m: tail(m.string, m.end(), "пайыз")
        yield r"[₸€₽£]", lambda m: tail(m.string, m.end(), MONEY[m[0]])
