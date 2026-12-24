"""Malay of Malaysia: nothing bends, so the words around a number tell how it is said. Everything is read here."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.rules import Found
    from mimvox_normalizer.steps import Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, BIG, MONEY, MONTHS = DATA["units"], DATA["big"], DATA["money"], DATA["months"]
SHORTS, TITLES, CAPITALS, DOUBLED = DATA["shorts"], DATA["titles"], DATA["capitals"], DATA["doubled"]
# Words that tell what a number near them is.
NEAR = DATA["near"]
DAYS = DATA["days"]
# "RM35/kg" is "sekilogram", but "RM5/pek" is "satu pek".
ONES = set(DATA["ones"])


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def after_word(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])}){rest}")


# A number: "1,200,000", "1.200.000", "126 000", "12", "7.5".
N = (
    r"(?:\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d{1,3}(?:\.\d{3}){2,}(?![.\d])|\d{1,3}(?: \d{3})+(?![\d-]| \d)"
    r"|\d+(?:\.\d+)?)"
)
START, END = r"(?<![\w.,/-])(?<![\d/]:)", r"(?![^\W_]|[.,:/-]\d)"
DASH = r"\s?[-–—]\s?"
TO = rf"(?:{DASH}|\s(?:hingga|sehingga|sampai|ke|to)\s)"
ANY_UNIT = "(?:" + longest_first(UNITS) + ")"
UNIT = ANY_UNIT + r"(?![^\W_]|[²³])"
MONEYS = "(?:" + longest_first(MONEY) + ")"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
PER = r"(?:\s?/\s?([^\W\d_]+)(?!\w))?"
FULL_MONTHS = [name for name in MONTHS if len(name) > 4 or name in {"june", "july", "ogos"}]
SHORT_MONTHS = [form for name in MONTHS if name not in FULL_MONTHS for form in (name.capitalize(), name.upper())]
MONTH = rf"(?:(?i:{longest_first(FULL_MONTHS)})|{longest_first(SHORT_MONTHS)})(?![^\W\d_])"
PART = (
    r"(?i:pagi|petang|malam|tengah ?hari|tengah malam|subuh|pg|ptg|mlm|tghari|tgh hari|tghri|[ap]m|[ap]\.m\.?)"
    r"(?![^\W_])"
)
PARTS = {"pg": "pagi", "ptg": "petang", "mlm": "malam"} | dict.fromkeys(
    ("tghari", "tghri", "tgh hari", "tengahhari"), "tengah hari"
)
CLOCK = after_word("clock", r"[ .:]*$")
ANY_MINUTE = after_word("any_minute", r"(?: (?:pada|jam|pukul|ke))?[ :,(]*$")
HOURS_NEAR = re.compile(CLOCK.pattern + r"|(?<!\d)0\d{3} ?(?:hingga|-|–) ?$")
CLOCK_NEAR = after_word("clock_near", r"(?: (?:ni|ini|tadi|esok))?[ :,(]*$")
DAY_NEAR = after_word("day", r"[ :,()]*(?:tarikh )?$")
SCORE = after_word("score", r"(?!\w)[^.!?\n]{0,60}$")
CODE = after_word("code", rf"(?:[^\w\n]|\s(?:{longest_first(NEAR['code_between'])})\b){{0,5}}$")
SECRET = re.compile(r"(?i)(?:pin|kod|otp|tac)\W*(?:\w+\W+)?$")
SECONDS = re.compile(r"(?i)(?:timer|selama|dalam|masa|tahan|rehat|tunggu|plank|video)[^.!?\n]{0,15}$")
LETTER = re.compile(r"(?i)(?:paksi|nilai|faktor|titik|huruf|pembolehubah|generasi) $")
RATIO = re.compile(r"(?i)(?:nisbah|skala|ratio)[^.!?\n]{0,40}$")
SENT = re.compile(
    rf"(?i)(?<!\w)(?:(?:hantar|taip|sms)(?!\w)[^.!?\n]* ke|(?:{longest_first(NEAR['sent'])})(?: [^\W\d]+){{0,3}}:?) $"
)
EMERGENCY = re.compile(r"(?i)polis|bomba|ambulans|kecemasan|call|telefon|talian|dail")
# A long number before one of these is a count.
COUNTED = re.compile(rf"(?i) (?:{longest_first(NEAR['counted'])})(?!\w)")
KINGS = re.compile(
    r"(?:Elizabeth|Louis|Henry|George|Edward|William|Charles|James|Philip|Paul|Napoleon|Rama|John|Benedict|Perang Dunia"
    r"|PD|Agong|Mahmud|Muhamm?ad|Mehmed|Murad|Selim|Sulaiman|Shah|Iskandar|Abdul Hamid|Sultan \w+) $"
)
ROMAN_NEAR = after_word("roman", r"[. ]+$")
ROMAN = r"(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})"
ORDERED = after_word("ordered", r"(?: \w+)? $")
ADDRESS = after_word("address", r"\.? ?(?:[A-Z]+ ?)?$")
# "Kes 3/2017" has a number and a year, and "gaji 3/2017" a month.
NUMBERED = after_word("numbered", r"[.: ]*$")
RATED = after_word("rated", r"(?!\w)[^.!?\n]{0,25}$")
PRESSURE = re.compile(r"(?i)(?:tekanan darah|darah tinggi|bp|bacaan)[^.!?\n]{0,25}$")
SHARED = re.compile(rf"(?i)\s?(?:{longest_first(NEAR['shared'])})(?!\w)")
PIECES = rf"(?:{longest_first(NEAR['pieces'])})(?!\w)"
PLATE = after_word("plate", r"[^.!?\n]{0,25}$")
HEAT = re.compile(r"(?i)(?:suhu|demam|panas|sejuk|cuaca|oven|ketuhar)[^.!?\n]{0,25}$")
MONTH_NEAR = after_word("month", r" ?$")
GRADED = after_word("graded", r"\W*$|\d[A-Z]\W*$")
VERSE = re.compile(r"(?i)(?:surah|al-|ayat|yohanes|matius|markus|lukas)[^.!?\n]{0,25}$")
FRACTIONS = {(1, 2): "setengah", (1, 4): "suku", (3, 4): "tiga suku"}
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
SUMS = (
    dict.fromkeys("-−–", "tolak")
    | dict.fromkeys("xX×*", "darab")
    | dict.fromkeys("÷/:", "bahagi")
    | {"+": "tambah", "=": "sama dengan", ">": "lebih besar daripada", "<": "lebih kecil daripada"}
    | {"≥": "lebih besar atau sama dengan", "≤": "lebih kecil atau sama dengan"}
)
VERSIONED = (
    r"(?i:versi|version|ver\.?|v|ios|android|windows|bab|bahagian|seksyen|rajah|jadual|perkara|klausa|para|perenggan"
    r"|macos|chrome|python|bluetooth|usb|wifi|lampiran)"
)
# "1442H" is a year after these, and hours after others.
ERA_NEAR = re.compile(
    rf"(?:(?i:tahun|wafat|meninggal|w\.|m\.)|{MONTH}|"
    r"Muhar+am|Safar|Rabi\w*(?: \w+)?|Jam\w+(?: \w+)?|R[ae]jab|Sya'?a?ban|Rama[dh]+an|Syawal|Zul\w+) \(?$"
)
ERAS = {"H": "Hijrah", "M": "Masihi", "SM": "Sebelum Masihi"}
# What tells an English sentence from a Malay one.
ENGLISH, IN_ENGLISH = DATA["english"], set(NEAR["english"])
IN_MALAY = (
    ({*NEAR["malay"], *SHORTS} | {word for said in SHORTS.values() for word in said.split()})
    - IN_ENGLISH
    - {*NEAR["either"]}
)
WEEKDAY = re.compile(r"(?<!\w)(?:(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day|Mon|Tue|Wed|Thu|Fri|Sat|Sun),? (?:the )?$")
ENGLISH_DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
# Towns after a postcode: "50480 Kuala Lumpur".
TOWN = re.compile(rf",? (?:{longest_first(NEAR['towns'])})")
# "Kata-2" is "kata-kata", and "fasa-2" has a number.
# "Perlahan-lahan" and "di mana-mana".
JAWI_DOUBLED = {"ڤرلاهن": "لاهن", "دمان": "مان", "دمانا": "مانا"}
KNOWN = {*NEAR["thrice"], *NEAR["twice"]}
# "Xnak" and "x boleh".
DONE = {*NEAR["not_done"], *(short for short, said in SHORTS.items() if said in NEAR["not_done"])}
NOT_DONE = rf"(?:{longest_first(DONE)})(?!\w)"
# No code: "PH 113" are seats in the parliament.
NO_CHANNEL = set(NEAR["no_channel"])
# Letters hidden behind digits to get past filters: "m4ngsa", "s3ks".
HIDDEN = {"0": "o", "1": "i", "3": "e", "4": "a"}
FILES = r"pdf|docx?|xlsx?|jpg|png|mp4|zip"
SITES = r"com|my|net|org|gov|edu|io|co|me|ly|shop|store"


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 40]


def value(digits: str) -> float:
    digits = re.sub("[, ]", "", digits)
    return float(digits.replace(".", "") if digits.count(".") > 1 else digits)


def is_english(m: re.Match[str]) -> bool:
    """Whether the sentence of a place is English: "5 things to start your day", "Sunday, 17 January 2016"."""
    ahead = before(m)
    if WEEKDAY.search(ahead):
        return True
    sentence = (
        re.split(r"[.!?|]\s|\n", ahead)[-1] + m[0] + re.split(r"[.!?|]\s|\n", m.string[m.end() : m.end() + 90])[0]
    )
    # "IT" and "WHO" are names, and ".my" is the end of a link.
    words = [
        word.lower() for word in re.findall(r"(?<![\w.@/])[^\W\d_]+", sentence) if not re.fullmatch("[A-Z]{2,3}", word)
    ]
    if any(
        word in IN_MALAY or re.fullmatch(r"\w{3,}(?:kan|nya)|(?:meng|ber)\w{4,}|(?:ke|pe)\w{3,}an", word)
        for word in words
    ):
        return False
    return sum(word in IN_ENGLISH for word in words) >= (2 if len(words) > 8 else 1)


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def part_of_day(hour: int, part: str) -> str:
    part = part.lower().replace(".", "")
    if part == "am":
        return "tengah malam" if hour == 12 else "pagi"
    if part == "pm":
        return "tengah hari" if hour in {12, 1} else "petang" if hour < 7 else "malam"
    return PARTS.get(part, part)


def doubled(word: str) -> str:
    """The second half of a word that is said twice: "berjalan-jalan", "melihat-lihat", but "menteri-menteri"."""
    if word in DOUBLED:
        return DOUBLED[word]
    if len(word) < 6 or word in NEAR["whole"]:
        return word
    if word.startswith("ber"):
        return word[3:]
    if verb := re.fullmatch(r"(?:ter|di)(\w{4,})", word):
        return verb[1]
    if word.startswith("me"):
        return re.sub(r"^me(?:ng(?=[aeioughk])|n(?=[cdjtz])|m(?=[bfp]))?", "", word)
    return word


def english(number: int, *, nth: bool = False) -> str:
    """A number in English."""
    if number < 20:
        said = ENGLISH["ones"][number]
    elif number < 100:
        said = ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")
    else:
        name, size = next(pair for pair in ENGLISH["sizes"] if number >= pair[1])
        said = f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")
    if not nth:
        return said
    last = re.split("[ -]", said)[-1]
    return said.removesuffix(last) + (ENGLISH["ordinals"].get(last) or re.sub("y$", "ie", last) + "th")


def english_number(written: str) -> str:
    whole, _, decimals = re.sub("[, ]", "", written).partition(".")
    if len(whole) > 12 or (whole[0] == "0" and len(whole) > 1):
        return " ".join(english(int(digit)) for digit in whole + decimals)
    return english(int(whole)) + (f" point {' '.join(english(int(digit)) for digit in decimals)}" if decimals else "")


def english_year(year: str) -> str:
    """The year "2016" is "twenty sixteen", and "2005" is "two thousand five"."""
    if year[1:3] == "00":
        return english(int(year))
    rest = (
        "hundred" if year[2:] == "00" else f"oh {english(int(year[3]))}" if year[2] == "0" else english(int(year[2:]))
    )
    return f"{english(int(year[:2]))} {rest}"


class Rules(Steps):
    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        # "Thu Jul 07 2022", "Mon, 5 Aug 2019".
        yield (
            rf"(?<!\w)(Mon|Tues?|Wed|Thu(?:rs?)?|Fri|Sat|Sun)\.?(?=,? (?:\d{{1,2}}(?:st|nd|rd|th)? )?{MONTH})",
            lambda m: next(name for name in ENGLISH_DAYS if name.startswith(m[1])),
        )
        yield r"(?<=\bDay )\d{1,3}(?!\w|[.,]\d)", lambda m: english(int(m[0]))
        for what, by in self._english():
            yield what, lambda m, by=by: by(m) if is_english(m) else None
        yield from self._money_steps()
        yield from self._dates()
        yield from self._times()
        yield from self._shares()
        yield from self._sums()
        yield from self._codes()
        yield from self._numbers()
        yield from self._signs()
        yield from self._words()

    def joined(self, text: str, places: list[Found]) -> list[Found]:
        """Places that touch as one: the stop of "No. 5" and "Tkt. 2" ends no sentence."""
        out: list[Found] = []
        for place in super().joined(text, places):
            if out and out[-1].end == place.start:
                out[-1] = out[-1]._replace(end=place.end, said=out[-1].said + place.said)
            else:
                out.append(place)
        return out

    def _names(self) -> Iterable[Step]:
        """Links, files and names with digits in them."""
        yield (
            (
                r"(?<![\w@])@[a-z_][\w.]*\w|"
                rf"(?<![\w.-])[\w-]+(?:\.[\w-]+)*\.(?:(?:{SITES})(?:\.my)?(?:/[^\s<>]*[^\s<>.,;:!?)])?"
                rf"|{FILES})(?!\w)"
            ),
            lambda m: m[0],
        )
        yield r"#[^\W\d]\w*", lambda m: m[0]
        yield r"(?<!\w)7[- ]?(?:Eleven|eleven|ELEVEN|11)(?!\w)", lambda _: "Seven Eleven"
        yield (r"(?<![\w.-])7[Ee](?![\w-])", lambda m: None if GRADED.search(before(m)) else "Seven E")
        yield r"(?<![\w/])24/7(?![\w/])", lambda _: "dua puluh empat jam tujuh hari seminggu"
        yield r"(?i)(?<=ragbi )7s(?!\w)|(?<=rugby )7s(?!\w)", lambda _: "sevens"
        yield r"(?<!\w)0(?=['’][A-Z])", lambda _: "O"
        # "Selama3bulan" hides no letter.
        counted = longest_first({*ONES, *PARTS.values(), "malaysia"})
        yield (
            (
                r"(?<![\w@#./-])(?=\w{4}|[a-z]\d[a-z](?!\w))(?!(?i:mp|b|w|jam|pukul|pkl|kul|umur|dalam|tahun|bulan|rm)\d)"
                rf"[A-Za-z][a-z]*(?:[0134](?!(?:{counted})(?!\w))[a-z]+)+(?![\w@])"
            ),
            lambda m: re.sub(r"\d", lambda d: HIDDEN[d[0]], m[0]),
        )
        # "Ditvduh", "bvnuh".
        yield (
            r"(?<![\w@#./-])(?=[a-z]{5})[a-z]*[b-df-hj-np-t]v[b-df-hj-np-tw-z][a-z]*(?![\w@])",
            lambda m: re.sub(r"(?<=[b-df-hj-np-t])v(?=[b-df-hj-np-tw-z])", "u", m[0]),
        )
        yield r"(?i)(?<!\w)(h[aeiou]|k[ai]h|wk)\1+[23](?!\w)", lambda m: m[0][:-1] + m[1]
        yield (
            rf"(?<![\w@#])((?i:{longest_first(NEAR['thrice'])}))3(?!\w)",
            lambda m: "-".join([m[1], m[1].lower(), m[1].lower()]),
        )

    def _phones(self) -> Iterable[Step]:
        # "*131#" and "*100*5#" of telephone companies.
        yield (
            r"(?<![\w*#])[*#]\d+(?:\*\d+)*#(?!\w)",
            lambda m: " ".join(
                {"*": "bintang", "#": "pagar"}.get(part) or self._spell(part) for part in re.findall(r"\d+|[*#]", m[0])
            ),
        )
        yield r"(ISBN(?:-1[03])?\W{1,2})(\d[\d-]{8,}[\dX])", lambda m: m[1] + self._groups(m[2])
        yield START + r"(?<!\d )\d{4}(?: \d{4}){3}(?! \d)" + END, lambda m: self._groups(m[0])
        yield START + r"\d{6}-\d{2}-\d{4}" + END, lambda m: self._groups(m[0])
        # The number of a company: "123456-X".
        yield START + r"(\d{5,8})-([A-Z])(?!\w)", lambda m: f"{self._groups(m[1])} {m[2]}"
        yield r"(?<![\w.,/+-])\+\s?(\d{1,3})[ -]?((?:\(0\))?\d[\d -]{5,12}\d)(?!\w)", self._abroad
        yield (
            (
                r"(?<![\w.,-])(?:6(?=0[1-9]))?(?:\((?=\d+\)))?(01\d\)?[- ]?\d{3,4}[- ]?\d{3,4}"
                r"|0[2-9]\d?\)?[- ]?\d{3,4}[- ]?\d{3,4}|01\d[- ]\d{2}[- ]?\d{3}[- ]?\d{2,3})(?!\w|[.,-]\d)"
            ),
            lambda m: ("enam " if m[0][0] == "6" else "") + self._groups(m[1]),
        )
        yield (
            START + r"1[- ]?[38]00[- ](?:\d{2}[- ]\d{4}|\d{2}[- ]\d{2}[- ]\d{2}|\d{3}[- ]\d{3})" + END,
            lambda m: self._groups(m[0]),
        )
        yield (
            START + r"\d{3,}(?:[- ]\d{3,}){2,}" + END,
            lambda m: self._groups(m[0]) if "-" in m[0] or CODE.search(before(m)) else None,
        )

    def _english(self) -> Iterable[Step]:
        """Numbers of English sentences, which stand on many Malay pages."""

        def date(day: str, month: str, year: str | None, last: str | None = None) -> str | None:
            if not is_date(day, month):
                return None
            days = english(int(day), nth=True) + (f" to {english(int(last), nth=True)}" if last else "")
            return f"{ENGLISH['months'][int(month) - 1]} {days}" + (f", {english_year(year)}" if year else "")

        def clock(m: re.Match[str]) -> str:
            minutes = "" if m[2] == "00" else f" {'oh ' if m[2][0] == '0' else ''}{english(int(m[2]))}"
            return english(int(m[1])) + minutes + (f" {m[3].upper()}" if m[3] else "")

        def money(m: re.Match[str]) -> str:
            said = [english_number(m[2]), m[3], ENGLISH["money"].get(MONEY[m[1]], MONEY[m[1]])]
            return " ".join(filter(None, said))

        def amount(m: re.Match[str]) -> str:
            last = f" to {english_number(m[2])}" if m[2] else ""
            return english_number(m[1]) + last + (f" {ENGLISH['units'][m[3]]}" if m[3] else "")

        year = r"(?:,? ((?:19|20)\d\d))?(?![\w:/]|[.,]\d)"
        yield (
            rf"(?<!\w)({MONTH})\.? (\d{{1,2}})(?:st|nd|rd|th)?(?:{DASH}(\d{{1,2}}))?{year}",
            lambda m: date(m[2], str(MONTHS[m[1].lower()]), m[4], m[3]) if m[1][0].isupper() or m[4] else None,
        )
        yield (
            START + rf"(\d{{1,2}})(?:st|nd|rd|th)? ({MONTH})\.?{year}",
            lambda m: (
                f"{english(int(m[1]), nth=True)} {ENGLISH['months'][MONTHS[m[2].lower()] - 1]}"
                + (f" {english_year(m[3])}" if m[3] else "")
                if is_date(m[1], "1") and (m[1][0] == "0" or WEEKDAY.search(before(m)))
                else None
            ),
        )
        yield (
            rf"(?:(?<=\d[ -])|(?<=\d(?:st|nd|rd|th) )|(?<!\w)(?=\w+\.? (?:19|20)\d\d(?!\w)))({MONTH})\.?(?!\w)",
            lambda m: ENGLISH["months"][MONTHS[m[1].lower()] - 1],
        )
        yield (START + r"(\d{1,2})/(\d{1,2})/(\d{4})" + END, lambda m: date(m[1], m[2], m[3]) or date(m[2], m[1], m[3]))
        yield START + r"(\d{1,2}):([0-5]\d)(?::[0-5]\d)?(?: ?([AaPp][Mm]))?" + END, clock
        yield rf"(?<!\w)({MONEYS})\s?({N})(?: (million|billion|trillion|thousand))?(?![\w/-]|[.,]\d)", money
        yield r"(?<=\w) ?[x×] ?(?=\d)", lambda _: " by "
        yield r"(?<!\w)[Nn]o\.? ?(?=\d)", lambda m: f"{m[0][0]}umber "
        yield START + r"(\d{1,4})(?:st|nd|rd|th)(?!\w)", lambda m: english(int(m[1]), nth=True)
        yield (
            START + r"(?:(1\d|20))?([2-9]0)['’]?s(?!\w)",
            lambda m: (english(int(m[1])) + " " if m[1] else "") + english(int(m[2]))[:-1] + "ies",
        )
        yield START + r"((?:19|20)\d\d)(?!\w|[.,]\d)", lambda m: english_year(m[1])
        units = longest_first(ENGLISH["units"])
        yield (rf"(?:{START}|(?<=[A-Za-z]/))({N})(?:{DASH}({N}))?(?:\s?({units})(?!\w))?(?![\d/]|[.,:]\d)", amount)
        yield (
            r"(?<![\w./-])([A-Za-z]+)-?(\d{1,2})(?![\w/-]|[.,:]\d)",
            lambda m: f"{m[1]} {english(int(m[2]))}" if m[1] not in MONEY else None,
        )

    def _money_steps(self) -> Iterable[Step]:
        big = rf"(?:\s?({BIGS}))?"
        # "R150-200ribu", "AS1.2 bilion", "US3 juta": the sign after the letters is left out.
        yield (
            rf"(?<!\w)(R|AS|US)({N})(?:{DASH}({N}))?(?:\s?({BIGS})|(?<=,\d{{3}})(?!\d))",
            lambda m: (
                None
                if m[4] in {"k", "K", "m", "M", "b", "B", "j"}
                else (f"{self._number(m[2])} hingga " if m[3] else "")
                + self._money(m[3] or m[2], f"{m[1]}p" if m[1] == "R" else f"{m[1]}$", m[4])
            ),
        )
        # "$ / € 4000", "Rp 1,4 trilion".
        yield (
            rf"(?<!\w)({MONEYS})\s?/\s?({MONEYS})\s?({N})(?![\d/]|[.,]\d)",
            lambda m: f"{self._money(m[3], m[1])} atau {MONEY[m[2]]}",
        )
        yield (
            rf"(?<!\w)({MONEYS})\s?(\d{{1,3}}),(\d{{1,2}})\s?({BIGS})",
            lambda m: self._money(f"{m[2]}.{m[3]}", m[1], m[4]),
        )
        # "600 orang x RM14".
        yield (
            rf"(?<=\w) ?[xX×*] ?(?={MONEYS}\s?\d)|(?<=\w) ?[×*] ?(?=\d)|(?<=[a-z]) [xX] (?=\d)",
            lambda m: " darab " if re.search(r"\d ?[^\W\d]{0,8} ?$", before(m)) else None,
        )
        yield (rf"(?<!\w)({MONEYS})\s?({N}) ?[xX×*] ?(?=\d)", lambda m: f"{self._money(m[2], m[1])} darab ")
        yield (
            rf"(?<!\w)({MONEYS})\s?({N})\s?/\s?({N})(?=(\s?{PIECES})?)(?![\d/]|[.,]\d)",
            lambda m: (
                f"{self._money(m[2], m[1])} untuk {self._number(m[3])}"
                if m[4]
                else f"{self._number(m[2])}, {self._money(m[3], m[1])}"
            ),
        )
        yield (
            rf"(?<!\w)({MONEYS})\s?({N}){big}\s?(?:[-–—]|hingga|ke|sampai)\s?(?:{MONEYS})?\s?({N}){big}{PER}(?!\d)",
            self._money_range,
        )
        yield (
            rf"(?<!\w)(-\s?)?({MONEYS})\s?(-)?({N}){big}(\+\+?)?{PER}",
            lambda m: (
                ("negatif " if m[1] or m[3] else "")
                + self._money(m[4], m[2], m[5])
                + {"+": " lebih", "++": " campur cukai", None: ""}[m[6]]
                + self._per(m[7])
            ),
        )
        yield (rf"{START}({N}){big}\s?({MONEYS})(?!\w){PER}", lambda m: self._money(m[1], m[3], m[2]) + self._per(m[4]))
        yield r"(?<!\w)RM(?!\w)", lambda _: "ringgit"

    def _dates(self) -> Iterable[Step]:
        year = r"(1\d{3}|20\d\d)(?![\w%]|[.,]\d)"
        # "Isnin - Jumaat", "Julai - Oktober".
        days = (
            "(?:Isnin|Selasa|Rabu|Khamis|Jumaat|Sabtu|Ahad|" + "|".join(name.capitalize() for name in DAYS) + r")(?!\w)"
        )
        yield (
            rf"(?<!\w)({days}){DASH}({days})",
            lambda m: " hingga ".join(DAYS.get(day.lower(), day) for day in m.groups()),
        )
        # "Isn, Rab, Jum 8 mlm"
        short = "|".join(name.capitalize() for name in DAYS)
        yield (
            rf"(?<!\w)(?:{short})(?:(?:, ?| dan | & ?|/)(?:{short}))+(?!\w)",
            lambda m: (
                re.sub(r"[A-Z]\w+", lambda day: DAYS[day[0].lower()], m[0]).replace("&", "dan").replace("/", ", ")
            ),
        )
        yield rf"(?<!\w)({short})\.?(?=:? \d\d?(?:[:.]\d\d| ?{PART}))", lambda m: DAYS[m[1].lower()]
        yield rf"(?<=\()({days})(?=\))", lambda m: DAYS.get(m[1].lower())
        yield (
            rf"(?<!\w)(?<!\d )({MONTH}){DASH}({MONTH})",
            lambda m: " hingga ".join(self._month(name) for name in m.groups()),
        )
        yield (
            START
            + rf"(\d{{1,2}})(?:[/.](\d{{1,2}}))?(?:[/.]\d{{2,4}})?{DASH}(\d{{1,2}})[/.](\d{{1,2}})[/.](\d{{4}}|\d\d)"
            + END,
            self._date_range,
        )
        yield START + rf"(\d{{1,2}})(?:/(\d{{1,2}}))?{DASH}(\d{{1,2}})/(\d{{1,2}})()" + END, self._date_range
        yield START + r"(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d\d)" + END, lambda m: self._date(m[1], m[3], m[4])
        # "Tarikh: 27.12", "sebelum 27.12." and "31.12: cuti".
        yield (
            START
            + r"(\d{1,2})\.(0[1-9]|1[0-2])(?=\s?: ?[^\W\d]|\s*(?:$|\n|[;)]|[.,](?!\d))|\s(?:hingga|nanti|ini)(?!\w))",
            lambda m: (
                self._date(m[1], m[2])
                if re.search(r"(?i)(?:tarikh(?:nya)?(?: \w+)?|tkh|bertarikh|deadline)\s?:? ?$", before(m))
                or (int(m[1]) > 24 and DAY_NEAR.search(before(m)))
                or (re.search(r"(?:^|\n)\s*$", before(m)) and re.match(r"\s?: ?[^\W\d]", after(m)))
                else None
            ),
        )
        yield START + r"(\d{1,2})( [/.-] )(\d{1,2})\2((?:19|20)\d\d)" + END, lambda m: self._date(m[1], m[3], m[4])
        yield START + r"(\d{4})( ?[/.-] ?)(\d{1,2})\2(\d{1,2})" + END, lambda m: self._date(m[4], m[3], m[1])
        # "40/50/60 tahun": one or the other.
        yield START + r"\d{1,3}(?:/\d{1,3}){2,}" + END, lambda m: ", ".join(self._say(n) for n in m[0].split("/"))
        yield (
            START + rf"(\d{{1,2}})(?:{DASH}(\d{{1,2}})|st|nd|rd|th)?(?:\s?(hb|haribulan)\.?)?[ .-]?"
            rf"({MONTH})(?:\.(?=\s?\d))?"
            r"(?:[ .-]{1,2}(1\d{3}|20\d\d|'?\d\d(?![\w:.%/-]| ?[A-Za-z]))|, ?(1\d{3}|20\d\d))?(?!\w)",
            self._named_date,
        )
        # "July 23, 2017" in the order of English.
        yield (
            rf"(?<![\w-])(?:(?<!\d )|(?<=\d{{4}} ))({MONTH})\.? (\d{{1,2}})(?:st|nd|rd|th)?,? {year}",
            lambda m: self._date(m[2], str(MONTHS[m[1].lower()]), m[3]),
        )
        # "Nov 2", but not "Mac 2 orang".
        yield (
            rf"(?<![\w-])(?<!\d )({MONTH})\.? (\d{{1,2}})(?:{DASH}(\d{{1,2}}))?(?![\w%/]|[.,:-]\d| ?[a-z])",
            lambda m: (
                f"{self._to(m[2], m[3])} {self._month(m[1])}" if m[1][0].isupper() and is_date(m[2], "1") else None
            ),
        )
        yield (
            rf"(?<!\w)(\d{{1,2}})(?:{DASH}(\d{{1,2}}))?\s?(?i:hb|haribulan|hari bulan)(?:\s?(\d{{1,2}}))?(?!\w)",
            lambda m: (
                self._to(m[1], m[2])
                + (f" {self.language.months[int(m[3]) - 1]}" if m[3] and is_date("1", m[3]) else " hari bulan")
            ),
        )
        yield (
            rf"(?<!\w)({longest_first(name.capitalize() for name in MONTHS if len(name) < 5)})\.?(?= \d)",
            lambda m: self._month(m[1]),
        )
        # "2015 9:50 AM" would sound like one number.
        yield rf"(?<=\d{{4}}) (?=\d{{1,2}}(?:[:.]\d\d)?\s?{PART})", lambda _: ", "

    def _times(self) -> Iterable[Step]:
        yield (
            START + rf"(\d{{1,2}})(?:[:.](\d\d))?\s?({PART})?{TO}(\d{{1,2}})(?:[:.](\d\d))?\s?({PART})?"
            r"(?![\d:%]|[.,]\d|\s?(?:hari|jam|minit|orang|org|kg|km|bulan|tahun|minggu))",
            self._time_range,
        )
        yield (
            START + rf"([01]?\d|2[0-3]):([0-5]\d):([0-5]\d)(?:\s?({PART})|{END})",
            lambda m: self._clock(m[1], m[2], m[4]) if m[4] else " ".join(self._two(m[n]) for n in (1, 2, 3)),
        )
        yield START + rf"(\d{{1,2}})([:.])(\d\d)\s?({PART})?(?![\d:%]|[.,]\d|[^\W_])", self._time
        yield (
            START + rf"(\d{{1,2}})\s?({PART})",
            lambda m: self._once(m, m[1], None, m[2]) if int(m[1]) <= 24 else None,
        )
        yield (
            START + r"(\d{3,4})\s?(SM|M|H)(?!\w)",
            lambda m: f"{self._say(m[1])} {ERAS[m[2]]}" if ERA_NEAR.search(before(m)) else None,
        )
        yield r"(?<=ke-\d) (SM|M|H)(?!\w)|(?<=ke-\d\d) (SM|M|H)(?!\w)", lambda m: f" {ERAS[m[1] or m[2]]}"
        # "3H2M", "4D3N": days and nights of a trip.
        yield (
            START + r"(\d{1,2}) ?[HD] ?(\d{1,2}) ?[MN](?!\w)",
            lambda m: f"{self._say(m[1])} hari {self._say(m[2])} malam",
        )
        yield START + r"(\d{4})\s?(?:hrs|HRS|H)(?!\w)", lambda m: self._four(m[1])
        yield (
            START + r"(\d{1,2})\s?(?:jam|j|h)\s?(\d{1,2})\s?(?:minit|min|mnt|m)(?!\w)",
            lambda m: f"{self._say(m[1])} jam {self._say(m[2])} minit",
        )
        yield (r"(?<!\w)(?:([1-4])[QS]|[QS]([1-4]))[ /]?(?='?20\d\d)", lambda m: f"suku {self._ordinal(m[1] or m[2])} ")
        yield START + r"(\d\d?)/((?:20|19)\d\d|\d\d)" + END, self._month_and_year

    def _shares(self) -> Iterable[Step]:
        """Fractions, ratings, ratios and what else has a slash or a colon."""
        yield (
            START + r"(\d+)[ -](\d)/(\d)" + END,
            lambda m: f"{self._say(m[1])} {self._fraction(int(m[2]), int(m[3]))}" if m[2] < m[3] else None,
        )
        yield (
            START + r"(\d+)?([½¼¾⅓⅔])",
            lambda m: (f"{self._say(m[1])} " if m[1] else "") + self._fraction(*FRACTION_SIGNS[m[2]]),
        )
        yield START + r"((?:19|20)\d\d)/((?:19|20)?\d\d)" + END, lambda m: f"{self._say(m[1])}, {self._say(m[2])}"
        yield START + r"(\d{1,3})/(\d{1,3})" + END, self._slash
        yield START + r"(\d\.\d)/(5|10)" + END, lambda m: f"{self._number(m[1])} daripada {self._say(m[2])}"
        yield START + r"(1) ?: ?(\d{1,3}(?:,\d{3})+|\d{4,})" + END, lambda m: f"satu nisbah {self._number(m[2])}"
        yield START + r"(\d{1,3})(?::| : )(\d{1,3})((?: ?: ?\d{1,3})*)" + END, self._ratio
        yield (
            r"(?<!\w)[Kk][Ee](?:([-–]?)| )(\d{1,3}(?:,\d{3})+|\d+)(?![\w.,/]*\d)(?!\w)",
            lambda m: self._ordinal(m[2]) if m[1] is not None or ORDERED.search(before(m)) else None,
        )
        yield (
            rf"(?<!\w)[Kk]e[-–]?\s?({ROMAN})(?!\w)",
            lambda m: self._ordinal(str(from_roman(m[1]))) if m[1] else None,
        )
        yield START + r"(\d+)\s?[-–]?an(?!\w)", lambda m: f"{self._say(m[1])}an"
        yield (
            # "Rock 80s", but "timer 60s".
            START + r"(\d0)['’]?s(?!\w)",
            lambda m: (
                f"{self._say(m[1])}an"
                if (int(m[1]) > 40 and not SECONDS.search(before(m)))
                or re.search(r"(?i)\b(?:the|tahun|era) $", before(m))
                else None
            ),
        )
        yield (
            START + r"(\d+)(st|nd|rd|th)(?!\w)",
            lambda m: {"1": "first", "2": "second", "3": "third"}.get(m[1]) or self._ordinal(m[1]),
        )
        yield rf"(?<![\w.])({ROMAN})(?![\w'’&]|\.\w|-\w)", self._roman

    def _sums(self) -> Iterable[Step]:
        # "Bateri x4" and "2× lebih laju", but not "x64" of a program.
        yield r"(?<!\S)[x×](?!64|86|32)(\d{1,3})(?![\w%/-]|[.,]\d)", lambda m: f"kali {self._say(m[1])}"
        yield rf"{START}({N}) ?×(?![\w/-]| ?[\d=])(?! {ANY_UNIT}(?!\w))", lambda m: f"{self._number(m[1])} kali"
        yield r"(?:\+/?-|±)\s?(?=\d)|(?<!\w)(?:\+/?-|±)(?!\w)|[~≈]\s?(?=\d|RM)", lambda _: "lebih kurang "
        yield (
            (
                r"(?<=[\w)%]) ?([=×÷≥≤]) ?(?=[\w(-])|(?<=\d) ([+*−:/<>–-]) (?=\d+(?:\.\d+)? ?[=+*×−-])"
                r"|(?<=\d) ([<>]) (?=\d)|(?<=\d) ?(\+) ?(?=\d)|(?<==\s)(-)(?=\d)"
            ),
            lambda m: "negatif " if m[5] else f" {SUMS[m[m.lastindex or 0]]} ",
        )
        yield r"(?<=\d) ?([-−–xX*/:]) ?(?=\d+(?:\.\d+)? ?=)", lambda m: f" {SUMS[m[1]]} "
        # "3 x 4 m", "120x160cm".
        yield (
            (
                rf"(?<![\w.])(\d+(?:\.\d+)?)\s?({ANY_UNIT})?\s?[xX×*]\s?(\d+(?:\.\d+)?)"
                rf"(?:\s?({ANY_UNIT})?\s?[xX×*]\s?(\d+(?:\.\d+)?))?(?:\s?({UNIT}))?(?![\d.]*\d)"
            ),
            self._size,
        )

    def _codes(self) -> Iterable[Step]:
        """Letters with numbers, and the word "nombor"."""
        yield r"(?<=[\w%°º])\s?[-–—]\s?(?=\d)", self._up_to
        yield (
            rf"{START}({N})\s?[Cc](?!\w)",
            lambda m: f"{self._number(m[1])} darjah Celsius" if HEAT.search(before(m)) else None,
        )
        # "6o saat" has a letter for a digit.
        yield START + r"(\d{1,3})[oO](?!\w)", lambda m: self._say(f"{m[1]}0")
        yield START + rf"(\d{{1,3}}), (\d{{3}})\s?({UNIT})", lambda m: f"{self._number(m[1] + m[2])} {UNITS[m[3]]}"
        yield r"(?<=pada )m-?(\d\d?)(?!\w)", lambda m: f"minit {self._ordinal(m[1])}"
        yield (
            START + r"\d{5}" + END,
            lambda m: self._spell(m[0]) if SENT.search(before(m)) and m[0][-3:] != "000" else None,
        )
        yield (
            r"(?<![\w.-])([A-Z]{1,4})(\d{2,8})-(0\d+|\d{3,8})(?![\w-])",
            lambda m: f"{m[1]} {self._groups(f'{m[2]}-{m[3]}')}",
        )
        yield (r"(?<![\w.])([A-Z]{1,4})\.(\d+(?:\.\d+)+)(?!\w)", lambda m: f"{m[1]} titik {self._points(m[2])}")
        yield r"(?<!\w)(kaki|inci|ela|batu|\w{0,5}meter)²", lambda m: f"{m[1]} persegi"
        yield (
            r"(?<!\w)([Nn])(?:o|O|om|bo?r)\.?\s?(?=\d)",
            lambda m: "Nombor " if m[1] == "N" and not re.search(r"[a-z,] *$", before(m)) else "nombor ",
        )
        yield (
            (
                rf"(?<!\w)([Nn])o(?:\.? ?(?=(?i:{longest_first(NEAR['after_no'])})(?!\w))|(?:\. ?|\s)"
                r"(?=[A-Z]{2,}[-/\d])|\. ?(?=[a-z])| (?=(?:saya|sy|aku|dia|awak|kau|ko|anda|kami)(?!\w)))"
            ),
            lambda m: f"{m[1]}ombor ",
        )
        yield r"(?<!\w)(ada|save|dail|dial) no(?= [a-z])", lambda m: f"{m[1]} nombor"
        yield r"(?<!\w)([Nn])o(?=\s?:)", lambda m: f"{m[1]}ombor"
        yield r"(?<![\w&])#\s?(?=\d)", lambda _: "nombor "
        yield r"(?<!\w)(?:([Bb])il\.|(B)il)\s?(?=\d)", lambda m: f"{m[1] or m[2]}ilangan "
        yield r"(?<![\w/])(?<!\d )([Mm])(?:/s\.?|\.s\.|s\.?) ?(?=\d)", lambda m: f"{m[1]}uka surat "
        yield (
            rf"(?<![\w.])({VERSIONED})\s?(\d+(?:\.\d+)+)(?!\w)",
            lambda m: f"{'versi' if m[1] in 'vV' else m[1]} {self._points(m[2])}",
        )
        yield START + r"\d+(?:\.\d+){2,}(?!\w)", lambda m: self._points(m[0]) if not re.fullmatch(N, m[0]) else None
        yield (
            r"(?<!\w)(?<!\d )(KM|Km|km) ?(\d+(?:\.\d+)?)(?!\w|[.,:/-]\d)",
            lambda m: "kilometer " + (self._spell(m[2]) if re.fullmatch(r"\d{3}", m[2]) else self._number(m[2])),
        )
        yield (
            r"(?<![\w.-])([A-Z]{1,3})((?:[-/]\d+[A-Z]?){2,}|-\d+-[A-Z]\d*)(?!\w)",
            lambda m: f"{m[1]} " + ", ".join(self._code_part(part) for part in re.split("[-/]", m[2][1:])),
        )
        yield (
            r"(?<![\w.])([A-Z]{1,3})[- ]?(\d{1,2})/(\d{1,3})([A-Z]?)(?![\w/])",
            lambda m: f"{m[1]} {self._say(m[2])} per {self._say(m[3])} {m[4]}".rstrip(),
        )
        yield (
            r"(?<![\w@#])(?<!\w\.(?=[a-z]))([^\W\d_]{3,}?)-?2(nya|an|lah|kan|ku|mu|la)?(?:(?!\w)|(?=[A-Z][a-z]{2}))",
            self._twice,
        )
        yield r"([\u0620-\u06d3\u0750-\u077f]{2,})\u200c?[٢۲2](?![\d²])", self._twice_jawi
        yield r"(?<![\w@#])(?<!\w\.)([^\W\d_]{2,})²(nya|an|lah|kan|ku|mu|la)?(?!\w)", self._twice
        yield (
            (
                r"(?<![\w./])([A-Za-z]{1,12})(-| (?=[A-Z\d]+\b)|)(\d{1,14})"
                r"([A-Z]{1,2}|[a-z]{1,6}| [A-Z](?!\w))?(?!\w|[.,]\d)"
            ),
            self._code,
        )
        yield (
            START + r"(\d{1,2})(D|G|P|A|B|C|E|F|S|H|N|R|(?<=(?<!\d)[248])K)(?![\w²])",
            lambda m: f"{self._say(m[1])} {m[2]}",
        )

    def _numbers(self) -> Iterable[Step]:
        # A house of 20'x70'.
        yield (
            START + r"(\d{1,3})['’′]? ?[xX×] ?(\d{1,3})['’′](?!\w)",
            lambda m: f"{self._say(m[1])} kali {self._say(m[2])} kaki",
        )
        # The height of a person: 5'7".
        yield (
            START + r"(\d)['’′] ?(\d{1,2})(?:[\"”″]|'')?(?!\w)",
            lambda m: f"{self._say(m[1])} kaki {self._say(m[2])} inci",
        )
        # "1x%" hides a digit.
        yield (
            START + r"([1-9])[xX]+ ?%",
            lambda m: "belasan peratus" if m[1] == "1" else f"{self._say(f'{m[1]}0')}an peratus",
        )
        yield r"(?<=\d )mmHg(?!\w)", lambda _: UNITS["mmHg"]
        yield (
            (
                rf"{START}({N}){DASH}({N})(?:\s?(ribu|juta|bilion|k|K)(?!\w))?"
                rf"(?:\s?({UNIT})(?:/([^\W\d_]+[23²³]?)(?!\w))?)?"
                r"(?!\d|[.,:/-]\d)"
            ),
            self._range,
        )
        yield rf"{START}({N})\+{{1,2}}(?!\w)", self._more
        # "Lima belas. Km": a stop that a careless hand left before the unit.
        yield rf"{START}({N})\. (?:km|Km|KM)(?!\w)", lambda m: f"{self._number(m[1])} kilometer"
        yield (
            START + r"(\d+),(\d{1,2})\s?(kg|km|cm|m|g|ml|%|peratus|juta|bilion|trilion)(?!\w)",
            lambda m: (
                None if int(m[2]) == int(m[1]) + 1 else f"{self._number(f'{m[1]}.{m[2]}')} {UNITS.get(m[3], m[3])}"
            ),
        )
        yield (
            (
                rf"(?:(?<![\w.,/:])(?<!\d )|(?<=[A-Za-z]/))([-−–](?=\d))?({N})"
                rf"(?:\s?(ribu|juta|bilion|k)(?= ))?(\s?)({UNIT})"
                r"(?:/(100km|[^\W\d_]+[23²³]?)(?!\w))?"
            ),
            self._unit,
        )
        yield (
            rf"(?<!\S)[-−]({N})[-–]({N})(?=\s?(?:[°º˚]|darjah))",
            lambda m: f"negatif {self._number(m[1])} hingga {self._number(m[2])}",
        )
        yield rf"(?<![\w.,/:])(?<!\d )[-−](?=\d)({N})(?!\w)", lambda m: f"negatif {self._number(m[1])}"
        yield START + r"(\d{4})s(?!\w)", lambda m: f"{self._say(m[1])}an"
        yield (rf"(?<![\w.,])({N})(?:\s?((?i:ribu|juta|bilion|trilion)(?!\w))|(k|K|jt|rb|M)(?!\w))?", self._plain)
        yield r"(?<=\d)/(?=0\d{1,2}[- ]?\d{3})", lambda _: ", "
        # "8GB/256GB", "3G/4G".
        yield r"(?<=[A-Za-z])/(?=\d)", lambda m: ", " if re.search(r"\d ?[A-Za-z]{1,3}$", before(m)) else None
        yield r"(?<=\d)/(?=\d)", lambda _: " per "
        yield r"(?<=\d),(?=\d)", lambda _: ", "
        yield r"(?<=\d)\.(?=\d)|(?<=(?<!\w)[A-Z])\.(?=\d)", lambda _: " titik "
        yield r"(?<=\d)\((?=\w)|(?<=\d[A-Z])\((?=\d)", lambda _: " ("
        # "24-jam".
        yield r"(?<=\d)-(?=[a-z]{3})", lambda _: " "
        yield r"\d+", lambda m: self._groups(m[0]) if m[0][0] == "0" or len(m[0]) > 6 else self._say(m[0])

    def _signs(self) -> Iterable[Step]:
        yield r"(?<![\w=<>-])>\s?(?=\d|RM)", lambda _: "lebih daripada "
        yield r"(?<![\w=<>-])<\s?(?=\d|RM)", lambda _: "kurang daripada "
        yield r"(?<=\s)@(?=\s?(?:RM|\d+ ?sen))", lambda _: "pada harga "
        # "Ali @ Abu" has two names.
        yield (
            r"(?<=\s)@(?=\s)",
            lambda m: (
                "alias"
                if re.search(r"[A-Z][\w']* $", before(m)) and re.match(r" (?!(?:KL|PJ|JB)\b)[A-Z]", after(m))
                else "di"
            ),
        )
        yield r"(?<=[^\W\d_])\+(?=\d)", lambda _: " tambah "
        yield r"(?<![\w+])\+(?=\d)", lambda _: "tambah "
        yield r"[≥≤]\s?(?=\d)", lambda m: f"{SUMS[m[0][0]]} "
        yield r"(?<![\w.])s\. ?(?=\d)", lambda _: "seksyen "
        yield r"(?<=\s)\+(?=\s\w)", lambda _: "tambah"
        yield r"(?<=[a-z])/min(?:it)?(?!\w)", lambda _: " seminit"
        yield r"(?<=sudu )([bt])\.(?= ?[a-z])", lambda m: "besar" if m[1] == "b" else "teh"
        yield r"(?<=[a-z])/(?=(?:kg|bln|hr|org|pax|jam|bulan|hari|tahun)(?!\w))", lambda _: " per "

    def _words(self) -> Iterable[Step]:
        yield rf"(?<![\w./-])({longest_first(CAPITALS)})(?![\w/])", self._capitals
        titles = longest_first(TITLES)
        yield rf"(?<![\w.@/&'’-])({titles})(?:(\.)(?=[A-Z])|(\. ?)(?=\d)|(\.)?(?![\w@&'’]|[-/]\w))", self._title
        # "dr. Aminah" is a doctor, and "dr Johor" is "dari Johor".
        yield (r"(?<![\w.@/&'’-])(dr|pn|en|hj)\. ?(?=[A-Z])", lambda m: f"{TITLES[m[1].capitalize()]} ")
        yield (
            rf"(?<=\d)\s?[xX] (?=[a-z]{{2}})(?!{NOT_DONE})",
            # "Honor 5X" has a letter.
            lambda m: (
                f" {m[0].strip()} "
                if "X" in m[0]
                and re.search(r"[A-Z][a-z]+ \d+$", before(m))
                and not re.match("se|lebih|ganda", after(m))
                else " kali "
            ),
        )
        # "Paksi x dan y" and "Malcolm X dan" have a letter.
        yield (
            r"(?<![\w'’-])(?:(x)|(?<![^\s.!?] )X)(?= (?!(?:dan|atau|ialah|adalah|dengan)(?!\w))[a-z]{2})",
            lambda m: "tak" if m[1] else "Tak",
        )
        yield (
            rf"(?<![\w@/'’-])(?<!\w\.)(?!(?:{longest_first(NEAR['with_x'])})(?!\w))x(?=[b-df-hj-np-tv-z][a-z]{{3,}}(?![\w@.]\w))",
            self._not,
        )
        yield (
            r"(?<=\w )x(?=\s*\?)|(?<=[a-z] )x(?=\s*(?:[!.,]|$))",
            lambda m: None if LETTER.search(before(m)) else "tak",
        )
        yield rf"(?<![\w.@/'’-])[Xx](?={NOT_DONE})", self._not
        yield r"(?<=\b(?:nak|jom|dah|tak|aku) )g(?= [a-z]{2})|(?<=\b(?:nk|dh|sy) )g(?= [a-z]{2})", lambda _: "pergi"
        yield r"(?<=[a-z] )(b|bt|bte|bn)\.(?= ?[A-Z][a-z])", lambda m: "bin" if m[1] in {"b", "bn"} else "binti"
        yield r"(?i)(?<!\w)ari(?= (?:ni|tu|ini|itu)(?!\w))", lambda m: self._like(m[0], "hari")
        # "Murah rezeki n sihat".
        yield (
            r"(?<=[a-z] )n(?= (?!ialah|adalah|ini)[a-z])",
            lambda m: None if re.search(r"(?i)(?:nilai|jika|bila|biar|nombor) $", before(m)) else "dan",
        )
        yield (
            r"(?<![\w.@&'’<-])(?<!\w/)([A-Za-z]{2,11})(?:(\. ?)(?=\d)|(?![\w@&'’]|[.-]\w))|(?<=[Ss]dr/)([Ss]dri)(?!\w)",
            self._short,
        )

    # ---- numbers in words ----

    def _say(self, digits: str | int) -> str:
        number = int(digits)
        # The table has "sejuta", which nobody says before "ringgit" or more digits.
        return self._spell(str(number)) if number >= 10**15 else re.sub(r"^sejuta", "satu juta", self.count(number))

    def _spell(self, digits: str) -> str:
        return " ".join(self.count(int(digit)) for digit in digits)

    def _two(self, digits: str) -> str:
        """Minutes and seconds: "05" is "kosong lima"."""
        return self._spell(digits) if digits[0] == "0" and len(digits) > 1 else self._say(digits)

    def _groups(self, written: str) -> str:
        """Digits one by one, with a short stop between the groups of the writer or after every three or four."""
        parts = re.findall(r"\d+", written)
        if len(parts) == 1 and len(parts[0]) > 5:
            digits = parts[0]
            if re.fullmatch(r"01\d{8,9}|0[3-9]\d{7,8}", digits):
                cut = 3 if digits[1] == "1" else 2
                parts = [digits[:cut], digits[cut:-4], digits[-4:]]
            else:
                size = 4 if len(digits) % 4 == 0 else 3
                parts = [digits[at : at + size] for at in range(0, len(digits), size)]
                if len(parts[-1]) == 1:
                    parts[-2:] = [parts[-2] + parts[-1]]
        return ", ".join(self._spell(part) for part in parts)

    def _number(self, written: str) -> str:
        digits = re.sub("[, ]", "", written)
        if re.fullmatch(r"\d{1,3}(?:\.\d{3}){2,}|[1-9]\d{0,2}\.000", digits):
            digits = digits.replace(".", "")
        whole, _, decimals = digits.partition(".")
        if whole[0] == "0" and not decimals and (len(whole) > 2 or whole == "00"):
            return self._spell(whole)
        return self._say(whole) + (f" perpuluhan {self._spell(decimals)}" if decimals else "")

    def _ordinal(self, digits: str) -> str:
        return self.count(int(digits.replace(",", "")), "%spellout-ordinal")

    def _points(self, version: str) -> str:
        return " titik ".join(self._say(part) for part in version.split("."))

    def _to(self, one: str, two: str | None) -> str:
        return self._say(one) + (f" hingga {self._say(two)}" if two else "")

    def _money(self, written: str, money: str, big: str | None = None) -> str:
        word = MONEY[money]
        digits = re.sub("[, ]", "", written)
        if word == "rupiah":
            digits = re.sub(r"\.(?=\d{3}(?!\d))", "", digits)
        whole, _, decimals = digits.partition(".")
        if big:
            return f"{self._number(digits)} {BIG[big]} {word}"
        if len(decimals) not in {1, 2} or word in {"rupiah", "yen"}:
            return f"{self._number(digits)} {word}"
        cents = int(decimals.ljust(2, "0"))
        coin = {"paun": "peni", "baht": "satang"}.get(word, "sen")
        said = [f"{self._say(whole)} {word}"] if int(whole) or not cents else []
        return " ".join([*said, *([f"{self._say(cents)} {coin}"] if cents else [])])

    def _money_range(self, m: re.Match[str]) -> str:
        money, one, big_one, two, big_two, per = m.groups()
        # "RM2-3 juta" has millions on both sides.
        big_one = big_one or (big_two if value(one) < 1000 else None)
        first = self._money(one, money, big_one).removesuffix(f" {MONEY[money]}")
        return f"{first} hingga {self._money(two, money, big_two)}{self._per(per)}"

    @staticmethod
    def _per(what: str | None) -> str:
        if not what:
            return ""
        said = UNITS.get(what) or SHORTS.get(what.lower()) or what
        return f" se{said}" if said in ONES else f" setiap {said}" if len(said) > 12 else f" satu {said}"

    # ---- dates and times ----

    def _month(self, name: str) -> str:
        return self.language.months[MONTHS[name.lower()] - 1]

    def _date(self, day: str, month: str, year: str = "") -> str | None:
        if not is_date(day, month):
            return None
        if len(year) == 2:
            year = str(int(year) + (2000 if int(year) < 50 else 1900))
        return f"{self._say(day)} {self.language.months[int(month) - 1]}" + (f" {self._say(year)}" if year else "")

    def _date_range(self, m: re.Match[str]) -> str | None:
        day, month, last_day, last_month, year = m.groups()
        first, last = self._date(day, month or last_month), self._date(last_day, last_month, year)
        if not first or not last or not (month or year or DAY_NEAR.search(before(m)) or int(day) < int(last_day)):
            return None
        return f"{first if month else self._say(day)} hingga {last}"

    def _named_date(self, m: re.Match[str]) -> str | None:
        day, last_day, day_word, month, year, year_after_comma = m.groups()
        if int(day) > 31:
            return None
        year = (year or year_after_comma or "").strip("'")
        if len(year) == 2:
            year = f"20{year}"
        return (
            self._to(day, last_day)
            + (" hari bulan" if day_word else "")
            + f" {self._month(month)}"
            + (f" {self._say(year)}" if year else "")
        )

    def _month_and_year(self, m: re.Match[str]) -> str | None:
        month, year = m.groups()
        known = month[0] == "0" or MONTH_NEAR.search(before(m))
        if not is_date("1", month) or NUMBERED.search(before(m)) or (len(year) == 2 and not (known and int(year) > 12)):
            return None
        return f"{self.language.months[int(month) - 1]} {self._say(year if len(year) == 4 else f'20{year}')}"

    def _clock(self, hour: str, minutes: str | None, part: str | None = None) -> str:
        said = self._say(hour)
        if minutes and int(minutes):
            said += f" {self._two(minutes)}"
        elif minutes and not part and not 0 < int(hour) <= 12:
            said += " kosong kosong"
        return said + (f" {part_of_day(int(hour), part)}" if part else "")

    def _four(self, digits: str) -> str:
        """Hours as "0830"."""
        minutes = "kosong kosong" if digits[2:] == "00" else self._two(digits[2:])
        return f"{self._two(digits[:2]) if digits[0] != '0' else f'kosong {self._say(digits[1])}'} {minutes}"

    def _once(self, m: re.Match[str], hour: str, minutes: str | None, part: str | None) -> str:
        """The part of the day once: "11.45pm malam ni"."""
        twice = part and re.match(rf"\s(?:{part_of_day(int(hour), part)}|pagi|petang|malam|tengah)(?!\w)", after(m))
        return self._clock(hour, minutes, None if twice else part)

    def _time(self, m: re.Match[str]) -> str | None:
        hour, sign, minutes, part = m.groups()
        if int(hour) > 24 or int(minutes) > 59 or VERSE.search(before(m)) or RATIO.search(before(m)):
            return None
        if sign == "." and not part:
            near = CLOCK_NEAR.search(before(m)) and minutes in {"00", "15", "30", "45"}
            if not near and not ANY_MINUTE.search(before(m)) and not CLOCK.search(before(m)):
                return None
            if re.match(rf"\s?(?:{UNIT}|juta|ribu|bilion|peratus|mata)", after(m)) or re.search(
                r"\d\.\d\d? ?[-–]$", before(m)
            ):
                return None
        said = self._once(m, hour, minutes, part)
        # "Keluar sebelum 12:00" is "sebelum pukul dua belas".
        bare = sign == ":" and not part and not re.match(rf"\s?(?:{TO}|{PART})", after(m))
        return f"pukul {said}" if bare and re.search(r"(?i)(?<!\w)(?:sebelum|selepas|pada) $", before(m)) else said

    def _time_range(self, m: re.Match[str]) -> str | None:
        hour, minutes, part, last_hour, last_minutes, last_part = m.groups()
        if max(int(hour), int(last_hour)) > 24 or max(int(minutes or 0), int(last_minutes or 0)) > 59:
            return None
        ahead = before(m)
        quarters = {minutes, last_minutes} <= {"00", "15", "30", "45"}
        if not (":" in m[0] or part or last_part or CLOCK.search(ahead)) and not (
            quarters and (CLOCK_NEAR.search(ahead) or DAY_NEAR.search(ahead))
        ):
            return None
        to = "sehingga" if " sehingga " in m[0] else "hingga"
        return f"{self._clock(hour, minutes, part)} {to} {self._clock(last_hour, last_minutes, last_part)}"

    # ---- slashes, ratios and ranges ----

    def _fraction(self, part: int, whole: int) -> str:
        return FRACTIONS.get((part, whole)) or f"{self._say(part)} per{self._say(whole)}"

    def _slash(self, m: re.Match[str]) -> str:
        part, whole = int(m[1]), int(m[2])
        ahead, rest = before(m), after(m)
        if ADDRESS.search(ahead):
            return f"{self._number(m[1])} per {self._number(m[2])}"
        if RATED.search(ahead) and part <= whole and whole in {5, 10, 20, 25, 30, 40, 50, 60, 100}:
            return f"{self._say(part)} daripada {self._say(whole)}"
        if PRESSURE.search(ahead) or (90 <= part <= 220 and 50 <= whole <= 130):
            return f"{self._say(part)} per {self._say(whole)}"
        shared = SHARED.match(rest)
        # "2/3 hari lagi" is two or three days, and "20/30 orang" twenty or thirty people.
        near = whole - part == 1 < part or (whole - part == 10 and part % 10 == 0 and whole < 100)
        if (
            near
            and re.match(r" (?:hari|minggu|bulan|orang|org|kali|tahun|minit)(?!\w)", rest)
            and not re.search(r"(?i)pada\s$", ahead)
        ):
            return f"{self._say(part)}, {self._say(whole)}"
        date = self._date(m[1], m[2])
        if date and DAY_NEAR.search(ahead) and (not shared or re.search(r"(?i)pada\s$", ahead)):
            return date
        if 0 < part < whole and (shared or (whole in {2, 3, 4, 5, 8} and "0" not in {m[1][0], m[2][0]})):
            return self._fraction(part, whole)
        return date or f"{self._say(part)} {'daripada' if part <= whole else 'per'} {self._say(whole)}"

    def _ratio(self, m: re.Match[str]) -> str:
        ahead = before(m)
        if VERSE.search(ahead):
            return f"{self._say(m[1])}{',' if ahead.endswith('ayat ') else ' ayat'} {self._say(m[2])}"
        if m[3]:
            return " ".join(self._say(number) for number in re.findall(r"\d+", m[0]))
        if SCORE.search(ahead) and max(int(m[1]), int(m[2])) < 30:
            return f"{self._say(m[1])} {self._say(m[2])}"
        named = re.search(r"(?i)(?:nisbah|ن(?:ي)?سبه)\W*$", ahead)
        return f"{self._say(m[1])} {'kepada' if named else 'nisbah'} {self._say(m[2])}"

    def _range(self, m: re.Match[str]) -> str | None:
        one, two, big, unit, per = m.groups()
        ahead, low, high = before(m), value(one), value(two)
        if re.fullmatch(r"0\d{3}", one) and re.fullmatch(r"[012]\d{3}", two):
            return f"{self._four(one)} hingga {self._four(two)}"
        first, second = self._number(one), self._number(two)
        if re.search(r"(?:Boeing|Airbus) $", ahead):
            return f"{self._spell(one)} {second}"
        # "21-17, 15-21": who loses the one set wins the other.
        others = re.search(r"(?:\d+-\d+,? )*$", ahead)[0] + re.match(r"(?:,? \d+-\d+)*", after(m))[0]
        sets = any(int(won) > int(lost) for won, lost in re.findall(r"(\d+)-(\d+)", others))
        if (not unit and max(low, high) < 100 and (sets or SCORE.search(ahead) or not low)) or low == high == 50:
            return f"{first} {second}"
        if re.search(r"(?i)(?<!\w)(?:no|lot|unit|blok|rumah|alamat)[.:]? ?$", ahead) and low > high:
            return f"{first}, {second}"
        # "Shift 10-6", "1957-63".
        hours = (
            max(low, high) <= 12
            and low != high
            and re.search(r"(?i)(?:shift|syif|pukul|jam|kerja|kelas|buka)[^.!?\n]{0,25}$", ahead)
        )
        years = re.fullmatch(r"1[5-9]\d\d|20\d\d", one) and len(two) == 2 and low % 100 < high
        if low >= high and not (unit or hours or years):
            return f"{first}{' ' if low < 100 else ', '}{second}"
        return (
            f"{first} hingga {second}"
            + (f" {BIG[big]}" if big else "")
            + (f" {UNITS[unit]}" if unit else "")
            + (" sejam" if per in {"j", "h"} else self._per(per))
        )

    @staticmethod
    def _up_to(m: re.Match[str]) -> str | None:
        """Two whole ends: "5 kg - 10 kg", "1hb Januari - 5hb Mac", but not "SEREMBAN 5 Mei - 3 lelaki"."""
        ahead = before(m)
        if ahead[-1].isdigit():
            if not re.search(r"(?<!\d)\d{4}$", ahead):
                return None
            same = rf"[ ./-]?(?:{MONTH}|\d+[./-]\d)"
        elif word := re.search(r"\d ?([°º˚]?[^\W\d]+|[%°º])$", ahead):
            same = MONTH if re.fullmatch(MONTH, word[1]) else rf"{word[1]}(?!\w)"
        else:
            return None
        return " hingga " if re.match(rf"[\d.,]+ ?(?:hb|haribulan)? ?{same}", after(m)) else None

    def _size(self, m: re.Match[str]) -> str:
        one, one_unit, two, two_unit, three, unit = m.groups()
        times = " darab " if re.match(r"\s?=", after(m)) else " kali "
        sides = (
            [(one, one_unit), (two, two_unit), (three, unit)] if three else [(one, one_unit), (two, two_unit or unit)]
        )
        return times.join(self._number(side) + (f" {UNITS[its]}" if its else "") for side, its in sides)

    # ---- numbers with something after or before them ----

    def _abroad(self, m: re.Match[str]) -> str:
        country, rest = m[1], m[2].replace("(0)", "")
        if country[:2] != "60":
            spaced = re.search(r"[ -]", m[0].strip("+ "))
            return f"tambah {self._spell(country)}, {self._groups(rest)}" if spaced else f"tambah {self._groups(m[0])}"
        digits = re.sub(r"\D", "", country[2:] + rest)
        if country == "60" and re.search(r"[ -]", rest):
            return f"tambah enam kosong, {self._groups(rest)}"
        cut = 2 if digits[0] == "1" else 1
        parts = (digits[:cut], digits[cut:-4], digits[-4:])
        return f"tambah enam kosong, {', '.join(self._spell(part) for part in parts)}"

    def _more(self, m: re.Match[str]) -> str | None:
        if re.match(r"\s?\d", after(m)):
            return None
        ages = m[1] in {"12", "13", "16", "18", "21"} and not re.match(r"\s?(?:orang|org|jenis)", after(m))
        return self._number(m[1]) + (" ke atas" if ages else " lebih")

    def _unit(self, m: re.Match[str]) -> str | None:
        minus, digits, big, space, unit, per = m.groups()
        ahead = before(m)
        if space and unit in {"v", "kt", "x", "j", "s", "l", "th", "pt", "mp"}:
            return None
        if unit in {'"', "”"} and (rules.quoted(ahead) or "“" in ahead):
            return None
        if (unit == "s" and re.fullmatch(r"\d{4}", digits)) or (not space and len(unit) == 1 and DEVICE.search(ahead)):
            return None
        word = UNITS[unit]
        if word == "jam" and re.fullmatch(r"[012]\d{3}", digits):
            return f"{self._four(digits)} jam"
        said = ("negatif " if minus else "") + self._number(digits) + (f" {BIG[big]}" if big else "") + f" {word}"
        if per in {"h", "j", "hr", "jam", "s", "H", "J"}:
            return f"{said} {'sesaat' if per == 's' else 'sejam'}"
        if per in {"dL", "L", "l", "ml", "100km", "m3", "m³", "V"}:
            return f"{said} per {UNITS.get(per, 'seratus kilometer')}"
        return said + self._per(per)

    def _plain(self, m: re.Match[str]) -> str:
        digits, ahead, rest = m[1], before(m), after(m)
        # "3M" are "membaca, menulis, mengira".
        if m[0] == "3M" and re.search(r"(?i)(?<!\w)(?:menguasai|kemahiran|asas|program) $", ahead):
            return "tiga M"
        if big := m[2] or m[3]:
            return f"{self._number(digits)} {BIG[big.lower() if m[2] else big]}"
        if not digits.isdigit():
            return self._number(digits)
        size = len(digits)
        year = size == 4 and digits[:2] in {"19", "20"}
        counted = digits.endswith("000") and re.match(r" [a-z]", rest)
        if size >= 3 and not counted and CODE.search(ahead) and (not year or SECRET.search(ahead)):
            return self._groups(digits) if size > 4 else self._spell(digits)
        if size >= 5 and ahead.endswith("#"):
            return self._groups(digits) if size > 5 else self._spell(digits)
        postcode = size == 5 and (
            TOWN.match(rest) or (re.match(r",? [A-Z][a-z]+", rest) and re.search(r"[,\n] ?$", ahead))
        )
        # Who counts so far puts commas between.
        code = size > 6 and not digits.endswith("000") and not COUNTED.match(rest)
        if postcode or code or size > 12 or (digits[0] == "0" and size > 4):
            return self._groups(digits)
        # "Kul 830".
        if size == 3 and digits[0] != "0" and int(digits[1:]) < 60 and CLOCK.search(ahead):
            return self._clock(digits[0], digits[1:])
        minutes = size == 4 and int(digits[2:]) < 60
        if minutes and (digits[0] == "0" or (int(digits[:2]) < 25 and HOURS_NEAR.search(ahead))):
            return self._four(digits)
        if digits in {"999", "911", "991", "994", "112"} and EMERGENCY.search(ahead + rest):
            return self._spell(digits)
        return self._number(digits)

    def _code_part(self, part: str) -> str:
        letter = part[-1] if part[-1].isalpha() else ""
        digits = part.removesuffix(letter)
        if not digits.isdigit():
            return part
        return f"{self._two(digits)} {letter}".rstrip()

    def _code(self, m: re.Match[str]) -> str | None:
        letters, joint, digits, ending = m[1], m[2], m[3], (m[4] or "").strip()
        if (
            letters in MONEY
            or letters.lower() in {"no", "ke", "x"}
            or letters + digits in UNITS
            or ((ending in UNITS or ending in {"GB", "TB"}) and not (m[4] or " ").startswith(" ") and joint != "-")
        ):
            return None
        if joint == " " and not (letters.isupper() and PLATE.search(before(m))):
            channel = re.fullmatch(r"[A-Z]{2,3}|AWANI", letters) and letters not in NO_CHANNEL
            if not channel or len(digits) not in {3, 4} or digits[:2] in {"19", "20"}:
                return None
        size = len(digits)
        if (digits[0] == "0" and size > 1) or not (size < 3 or int(digits) % 100 == 0 or not letters.isupper()):
            said = self._groups(digits)
        else:
            said = self._groups(digits) if size > 5 else self._say(digits)
        return f"{letters} {said} {ending}".rstrip()

    @staticmethod
    def _twice_jawi(m: re.Match[str]) -> str:
        """The same sign in Arabic letters. "Berjalan-jalan" leaves out its beginning the second time."""
        word = m[1]
        if word in JAWI_DOUBLED:
            return f"{word}-{JAWI_DOUBLED[word]}"
        return f"{word}-{word[2:] if len(word) > 5 and word.startswith('بر') else word}"

    def _twice(self, m: re.Match[str]) -> str | None:
        word, ending = m[1], m[2] or ""
        low = word.lower()
        if word.isupper() and "²" not in m[0] and not (len(word) > 3 and (low in IN_MALAY or low.endswith("nya"))):
            return None
        # "Rupanya2" is "rupa-rupanya", but "bertanya2" is "bertanya-tanya".
        if not ending and (stem := re.fullmatch(r"(?!(?:ber|ter|di|me)\w?\w?anya)(\w{3,})(nya)", word, re.IGNORECASE)):
            return f"{stem[1]}-{word.lower() if word.islower() or word.istitle() else word}"
        named = low in NEAR["numbered_names"] and word != low
        if (
            named
            or low in NEAR["never_doubled"]
            or ("-2" in m[0] and (word != low or low not in KNOWN))
            or ("²" in m[0] and word in UNITS)
        ):
            return None
        long = low if low in {"sek", "tel", "msg"} else SHORTS.get(low, low)
        first = word if long == low else self._like(word, long)
        second = doubled(long)
        return f"{first}-{second.upper() if word.isupper() else second}{ending}"

    def _roman(self, m: re.Match[str]) -> str | None:
        digits, ahead = m[1], before(m)
        if not digits:
            return None
        if KINGS.search(ahead):
            return self._ordinal(str(from_roman(digits))).capitalize()
        named = len(digits) > 1 and digits not in {"XX", "XXX"} and re.search(r"[A-Z][a-z]+ $", ahead)
        return self._say(from_roman(digits)) if named or ROMAN_NEAR.search(ahead) else None

    # ---- short forms ----

    @staticmethod
    def _like(written: str, said: str) -> str:
        return said[0].upper() + said[1:] if written[0].isupper() else said

    def _short(self, m: re.Match[str]) -> str | None:
        word = m[1] or m[3]
        low, ahead = word.lower(), before(m)
        said = SHORTS.get(low)
        # "Tgkkan", "rmhku", "xdtg".
        if not said and (parts := re.fullmatch(r"(x?)([a-z]{2,}?)(kan|ny[ae]|lah|ku|mu|la|an|)", low)):
            _, stem, ending = parts.groups()
            whole = len(stem) > 3 or (len(stem) == 3 and not re.search("[aeiou]", stem))
            if stem in SHORTS and (whole or ending in {"kan", "nya", "nye", "lah", ""}):
                said = ("tak " if parts[1] else "") + SHORTS[stem] + ending
        if not said:
            return None
        if word[0].isupper():
            # "Skrang" within a sentence is a river, and "SMA" a school.
            shouted = word.isupper() and (
                low in {"yg", "utk", "dgn", "sblm", "dlm"} or re.search(r"[A-Z]{3,} $", ahead)
            )
            starts = not re.search(r"[^\s.!?…:\"“'‘(*•|-][\s\"“'‘(*-]*$", ahead)
            if not starts and not word.isupper() and low in NEAR["anywhere"]:
                return said
            if not shouted and (not starts or word.isupper() or low in {"dr", "sek", "tel", "bg", "pn"}):
                return None
        if low in {"bp", "tgl"} and re.search(r"\d", after(m)[:9]):
            return None
        return self._like(word, said) + (" " if m[2] else "")

    def _not(self, m: re.Match[str]) -> tuple[str, int]:
        """What is not: "xsedap", and "xdpt" with a short form after the letter."""
        word = re.match(r"[a-z]+", after(m))[0]
        return f"{self._like(m[0], 'tak')} {SHORTS.get(word, word)}", m.end() + len(word)

    @staticmethod
    def _title(m: re.Match[str]) -> str | None:
        word, stop, rest = m[1], m[2] or m[3] or m[4], after(m)
        name = re.match(r"\s?[A-Z(@]", rest)
        if word in {"Kg", "Sg", "En", "Tg", "Lt", "Kol", "Ust"} and not name:
            return None
        if word == "Pt" and not (stop and name):
            return None
        if word == "Jen" and not stop and not re.search(r"(?:Mej|Lt|Brig|Kol)\.? $", before(m)):
            return None
        if word == "Tel" and rest.startswith(" Aviv"):
            return None
        ends = word == "Bhd" and stop and not re.match(r"\s*[^\sA-Z]", rest)
        return TITLES[word] + ("." if ends else " " if stop and re.match(r"[^\W_]", rest) else "")

    @staticmethod
    def _capitals(m: re.Match[str]) -> str | None:
        prophet = m[1] != "SAW" or re.search("Nabi|Muhammad|Rasul", before(m))
        return CAPITALS[m[1]] if prophet else None
