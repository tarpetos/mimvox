"""Georgian: the number word takes the case of its noun, and endings after digits join it."""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from mimvox_normalizer import rules
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import DEVICE, from_roman, roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, BIG, MONEY, PER = DATA["units"], DATA["big"], DATA["money"], DATA["per"]
MONTHS, SHORT_MONTHS, SYNCOPE, NEAR = DATA["months"], DATA["short_months"], DATA["syncope"], DATA["near"]
ENGLISH, KINGS = DATA["english"], DATA["kings"]


def longest_first(words: Iterable[str]) -> str:
    return "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True))


def near(kind: str, rest: str) -> re.Pattern[str]:
    return re.compile(rf"(?i)(?<!\w)(?:{longest_first(NEAR[kind])}){rest}")


G = "[ა-ჰ]"
# A number: "12 500", "1.200.000", "200,000", "12", "7,5", "7.5".
N = (
    r"(?:[1-9]\d{0,2}(?:\.\d{3})+,\d\d?(?!\d)|[1-9]\d{0,2}(?:,\d{3})+\.\d\d?(?!\d)"
    r"|[1-9]\d{0,2}(?: \d{3})+(?!\d)(?:,\d+|\.\d\d?(?!\d))?"
    r"|[1-9]\d{0,2}(?:\.\d{3}){2,}(?!\d)|[1-9]\d{0,2}(?:,\d{3}){2,}(?!\d)"
    r"|[1-9]\d{0,2}, 000(?!\d)|\d+(?:[.,]\d+)?)"
)
START, END = r"(?<![\w.,/:])(?<!\d[-–—])", r"(?![\w/]|[.,:]\d)"
# A number may also stand after a hyphen, or after a Georgian word that has lost its space.
LOOSE = rf"(?:(?<![\w.,/:])|(?<={G}{G}{G}))"
DASH = r"\s?[-–—‑−]\s?"
STEMS = [month[:-1] for month in MONTHS]
MONTH_FORMS = longest_first({*STEMS, *(SYNCOPE[stem] for stem in STEMS if stem in SYNCOPE)})
MONTH = rf"(?:{MONTH_FORMS}){G}*(?!\w)"
SHORT_MONTH = rf"(?:{longest_first(SHORT_MONTHS)})(?!\w)"
YEAR = r"(?:1\d{3}|20\d\d)"
UNIT = "(?:" + longest_first(UNITS) + r")(?![^\W_]|[²³·*/]\w?(?<=[²³·*]))"
MONEYS = "(?:[$₾€£₽₺₴¥₿]|(?:" + longest_first(word for word in MONEY if word.isalpha()) + r")(?![^\W_]))"
BIGS = "(?:" + longest_first(BIG) + r")(?![^\W_])"
PER_UNIT = rf"\s?/\s?(?:{longest_first(PER)})(?![^\W_]|[²³])"
CHAINED = re.compile(rf"(?:(?:,| და| ან| თუ) \d{{1,3}}(?:[-–]\d{{1,3}})?)+(?= {G})")
NEXT_WORD = re.compile(rf"(?:\s|[-–](?={G}))?[\s«„“\"‘(]*(?:აშშ(?:-ის)?\s+)?({G}+)")
VERB = re.compile(r"(?:[ეოა]ბს|ავს|ევს|ენს|ამს|[ეო]ბენ|ავენ|[დრგ]ნენ)$")
# What these reach or spend is in the dative: "500 ლარს ვხარჯავ".
REACHED = re.compile(r" (?:აღწევ[სდ]ა?|(?:ვ|ა)?ხარჯავ(?:ს|თ|ენ)?|იხდის|ვიხდით?)(?!\w)")
# Words after "5 ევროს" that make it a genitive.
GENITIVE_BEFORE = re.compile(
    rf"\s?(?:ანუ )?{G}+(?:ბა|ბის|ბით|ბას|ბაზე|(?:ბის|ხდის)(?:კენ|თვის|გან|ას)"
    r"|ხდა|ხდის|ხდით|ხდას|ლად|ფარგლებში|სანაცვლოდ|ოდენობით)(?!\w)"
)
# "15-წლიანი", "7-კაცა", "80-იანი": number and word are one.
DERIVED = (
    rf"(?!ადამიან)(?:{G}*იან(?:ი|ს|მა|ის|ით|ად|ში|ზე|თან|ები{G}*|ებ{G}*)?"
    rf"|(?:კაცა|წევრა|ჯერად|თვიურ|წლიურ|დღიურ|ნიშნა|ნაირ|მაგ|ეულ|ფეხა|წილად){G}*)(?!\w)"
)
GLUED = re.compile(
    rf"\s?[-–—‑]\s?({DERIVED})|({DERIVED})"
    rf"| ((?:{longest_first(DATA['derived_roots'])})(?=იან|იურ|ელ){DERIVED}|ნიშნა(?!\w))"
)
CASES = {
    "nom": "ი",
    "erg": "მა|მ",
    "dat": "სა|ს",
    "gen": "ისა|ის",
    "ins": "ითა|ით|თი",
    "adv": "ად|დ",
    "in": "ში",
    "on": "ზე",
    "with": "თან",
    "from": "იდან|დან",
    "to": "ამდე|მდე",
    "for": "ისთვის|სთვის|თვის",
    "off": "ისგან|სგან|გან",
    "toward": "ისკენ|სკენ|კენ",
    "is": "ია|ა",
    "times": "ჯერ",
    "each": "ობით",
    "many": "ნი",
    "of": "თა",
    "all": "ვე",
}
# Endings that leave the stem as it is, and those before which a vowel falls out.
FIRM = {"nom": "", "erg": "მ", "dat": "ს", "is": "ა", "in": "ში", "on": "ზე", "with": "თან", "times": "ჯერ"}
FIRM |= {"many": "ნი", "of": "თა", "all": "ვე"}
WEAK = {"gen": "ის", "ins": "ით", "from": "იდან", "for": "ისთვის", "off": "ისგან", "toward": "ისკენ", "each": "ობით"}
CASE_OF = {written: case for case, forms in CASES.items() for written in forms.split("|")}
ENDING = rf"({longest_first(CASE_OF)})(აც|ც|ვე|ა)?(?!\w)"
TAIL = re.compile(
    rf"(?P<quote>[\"”“»’']?)(?:(?P<gap>\s?[-–—‑]\s?)|)(?P<end>{ENDING})| (?P<apart>მდე|დან|ზე|ში|ჯერ)(?!\w)"
)
# How a modifier looks in front of a noun in a case: "ხუთი კაცის", "ხუთ კაცს", "ხუთმა კაცმა".
FULL = {"nom", "gen", "ins", "from", "for", "off", "toward", "is"}
# Words that have a number of their own in front of them: "ხუთ ათას კაცს".
MULTIPLES = {"ათასი", "მილიონი", "მილიარდი", "ტრილიონი", "მეათედი", "მეასედი", "მეათასედი"}
# The words of a sign and the case of the number after it.
SUMS = (
    dict.fromkeys("-−–", ("მინუს", "nom"))
    | dict.fromkeys("xXхХ×*", ("გამრავლებული", "on"))
    | dict.fromkeys("÷/:", ("გაყოფილი", "on"))
    | {"+": ("პლუს", "nom"), "=": ("უდრის", "dat")}
)
FRACTION_SIGNS = {"½": (1, 2), "¼": (1, 4), "¾": (3, 4), "⅓": (1, 3), "⅔": (2, 3)}
CLOCK = near("clock", rf"{G}*(?:[ :,-]*|[^.!?\n]{{0,14}}\d[^\d\n]{{0,8}})$")
SCORE_AHEAD, SCORE_AFTER = near("score", r"[^.!?\n]{0,40}$"), near("score", "")
VERSE = near("verse", rf"{G}* $")
RATIO = near("ratio", r"[^.!?\n]{0,40}$")
PHONE = near("phone", rf"{G}*\.?(?:[^\w\n]|\d){{0,40}}$")
CODE = near("code", rf"{G}*[^\w\n]{{0,4}}$")
PRICE, COLD = near("price", r"[^.!?\n]{0,30}$"), near("cold", r"[^.!?\n]*$")
ADDRESS = near("address", r"(?!\w)[^!?\n]{0,25}$")
# "2,4 მ, სიმაღლე 270 სმ" is a list and has no genitive.
MEASURED = re.compile(rf" +(?:{longest_first(DATA['measured'])}){G}*")
MASSES = re.compile("(?:გრამი|ლიტრი|მეტრი|ტონა|ჰექტარი|კოვზი|ცალი)$")
# Nouns with "ორნახევარი" in front of them for "2,5".
HALVED = re.compile(r"[ -]?(?:ათას|მილი|საათ|წელ|წლ|თვ|კვირ|ლარ|ევრო|დოლარ|კილო|ლიტრ|მეტრ|გრამ|ტონ|ჯერ|დღ|ოთახ)")
WEEKDAYS = longest_first({day.removesuffix("ი") for day in DATA["days"].values()})
DATED = re.compile(rf"(?<!\w)(?:თარიღ{G}*|(?:{WEEKDAYS})(?:ი|ს)?)[:,]? ?\(?$")
WEEKDAY = re.compile(rf",? \(?(?:{WEEKDAYS})(?:ი|ს)?(?!\w)")
NUMBER_WORD = re.compile(r"(?<!\w)ნომ(?:ერი|რით|ერში|ერს):? ?$")
CAR = re.compile("გარბენ|ძრავ|ავტომატიკა|მექანიკა|იყიდება")
CONTRACT = re.compile(rf"(?<!\w)(?:კონტრაქტ|ხელშეკრულებ|ბარათ|დასკვნ|განაცხად|ქვითრ|ქვითარ){G}*[^\w\n]{{0,4}}$")
HAPPENS = re.compile(
    r"(?<!\w)(?:(?:და)?სრულდება|(?:და)?იწყება|დაიწყო|დასრულდა|ჩატარდება"
    r"|ჩატარდა|გაიმართება|გაიმართა|გაიხსნება|გაიხსნა) $"
)
NIGHT = re.compile(r"(?<!\w)(?:ღამით?|ღამე|დილით|დილას|გარეთ) $")
LINE_START = re.compile(r"(?:^|\n)\s*$")
R = "[IVX]"
ROMAN = rf"(?<![\w])(?={R})X{{0,3}}(?:IX|IV|V?I{{0,3}})(?!\w)"
ROMAN_NOUN = re.compile(rf"(?:{DASH}{R}+)?[ -](?:{longest_first(DATA['roman_nouns'])})")
KING = re.compile(rf"(?<!\w)(?:{longest_first(KINGS)}){G}{{0,3}} $")
# Without "მე-" these are ordinals too: "9 სართულზე", "5 კლასელი", "19 საუკუნეში".
NTH = re.compile(
    r" ?(?:საუკუნ|კლასელ|კლასში|კლასის(?! ოთახ)|სართულზე|ადგილზე|კურსელ|კურსზე|კურსის(?= სტუდ)|მიკრორაიონ)"
    r"| ?ს\.(?! ?[ა-ჰ]\.)"
)
CENTURY = re.compile(
    rf"(?:(?<=[ეიც] )|(?<={R} )|(?<={R})|(?<=\d )(?=სს))(სს?)"
    r"(?:\.(?=\s|[),;]|$)|(?=-(?:ის|ში|მდე|დან)(?!\w)))"
)
DAY = longest_first(DATA["days"])
DAY_BEFORE = re.compile(rf"(?<!\w)(?:{DAY})\.?(?:,| და|[-–/]) ?$")
DAY_AFTER = re.compile(rf"(?:,| და|[-–/]) ?(?:{DAY})(?:\.|(?!\w))")
# Years before our era run down: "ძვ. წ. 750-700".
RUNS_DOWN = re.compile(r"(?:ძვ\. ?წ|წელთაღრიცხვ)[ა-ჰ. ]*$")
SITES = r"com|org|net|ge|ru|info|tv|edu|gov|biz|io|me|online|site"
FILES = r"pdf|docx?|xlsx?|jpg|png|mp4|mp3|zip"


def before(m: re.Match[str]) -> str:
    return rules.ahead(m.string, m.start())


def after(m: re.Match[str]) -> str:
    return m.string[m.end() : m.end() + 60]


def shape(case: str) -> str:
    return "ი" if case in FULL else "მა" if case == "erg" else ""


def agree(words: str, kind: str) -> str:
    """A modifier in the shape for its noun: "ხუთი", "ხუთ" or "ხუთმა". Those in a vowel but "ი" stay."""
    if not words.endswith("ი") or kind == "ი":
        return words
    head, _, last = words.rpartition(" ")
    if head and last in MULTIPLES and not kind and head[-1] == "ი":
        head = head[:-1]
    return (f"{head} " if head else "") + last[:-1] + kind


def decline(words: str, case: str) -> str:
    """The words with the last one in a case or with a postposition."""
    head, _, word = words.rpartition(" ")
    if head and word in MULTIPLES and not shape(case) and head[-1] == "ი":
        head = head[:-1]
    head = f"{head} " if head else ""
    if word[-1] == "ი":
        stem = word[:-1]
        if case in FIRM:
            return head + stem + (FIRM | {"nom": "ი", "erg": "მა", "is": "ია", "all": "ივე"})[case]
        return head + SYNCOPE.get(stem, stem) + (WEAK | {"adv": "ად", "to": "ამდე"})[case]
    if case in FIRM or case in ("adv", "to"):
        return head + word + (FIRM | {"adv": "დ", "to": "მდე"})[case]
    if word[-1] in "აე":
        return head + word[:-1] + WEAK[case]
    return head + word + (WEAK | {"gen": "ს", "ins": "თი"}).get(case, "").removeprefix("ი")


def with_particle(said: str, case: str, particle: str) -> str:
    """The words with "is", "too" or "all" after their ending: "ხუთზეა", "ხუთსაც"."""
    if particle == "ა":
        return said + ("აა" if case == "gen" else "ა")
    if particle in ("ც", "აც"):
        return said + ("ც" if said[-1] in "აეიოუ" else "აც")
    return said + particle


def shape_of(word: str, rest: str) -> str:
    """The shape that a number has in front of this word, by the ending of the word."""
    if (
        word in {*DATA["no_nouns"], *DATA["nominatives"]}
        or VERB.search(word)
        or len(word) == 1
        or re.match(r"\.\w", rest)
    ):
        return "ი"
    if word in DATA["vessels"] and shares_case(rest, 0):
        return ""
    if len(word) > 5 and word.endswith("საა"):
        word = word[:-2]
    if len(word) > 3 and word[-1] == "ც":
        word = re.sub("(?<=[სთდნრ])აც$|ც$", "", word)
    word = re.sub("(ში|ზე|თან|მდე|დან)(?:ა|ვე)$", r"\1", word)
    if re.search(r"(?:ის|ით|ისა|ითა|თვის|დან|გან|კენ|თი)$", word):
        return "ი"
    if word.endswith("სა") and re.match(r"\s+(?:და|თუ|ან)(?!\w)", rest):
        return ""
    if re.search(r"(?:ში|ზე|თან|მდე)$", word):
        return ""
    if re.search("[^აეიოუ]მა$", word):
        return "მა"
    if re.search("[აეოუ]მ$", word):
        return "" if word in DATA["bare"] else "მა"
    if re.search("[ოუ]ს$", word):
        return "ი" if GENITIVE_BEFORE.match(rest) else ""
    if word.endswith("ეს"):
        return "" if word in DATA["e_nouns"] else "ი"
    return "ი" if word[-1] in "აეიოუთნმ" and not word.endswith("იან") and word not in DATA["bare"] else ""


def shape_ahead_of(text: str, at: int) -> str:
    """The shape of a number that ends here, by the noun after it: past "5 და" in "5 და 6 მაისს" too."""
    if chain := CHAINED.match(text, at):
        at = chain.end()
    while word := NEXT_WORD.match(text, at):
        at = word.end()
        if word[1] in SHORT_MONTHS and (tail := TAIL.match(text, at)) and tail["gap"]:
            return shape(CASE_OF[tail[4]])
        if word[1] in SHORT_MONTHS or word[1] in UNITS:
            return "ი"
        if word[1] == "ნიშნა":
            return ""
        if word[1] in ("ათასმა", "მილიონმა", "მილიარდმა"):
            return "ი"
        if word[1] in DATA["unchanging"] or re.fullmatch(rf"სა{G}{{3,}}ო", word[1]):
            continue
        return shape_of(word[1], text[at : at + 40])
    word = re.compile(r" ([a-z]+)(?!\w)").match(text, at)
    return shape_of(DATA["latin"][word[1]], "") if word and word[1] in DATA["latin"] else "ი"


def shares_case(text: str, at: int) -> bool:
    """Whether the substance after a unit is in the dative or ergative, and the unit with it: "500 გრ ფქვილს"."""
    while word := NEXT_WORD.match(text, at):
        at, noun = word.end(), word[1]
        if noun in DATA["not_shared"] or not word[0].strip().isalpha():
            return False
        if noun in DATA["unchanging"] or re.search(rf"^სა{G}{{3,}}ო$|{G}{{2}}ის$", noun):
            continue
        if shape_of(noun, text[at : at + 40]) == "ი" or noun[-1] == "დ":
            return False
        if noun[-1] == "ს" or noun.startswith(tuple(DATA["shared"])):
            return True
        if re.search("(?:ში|ზე|თან|მდე)$", noun):
            return False
    return False


def nth(words: str) -> str:
    """An ordinal: "მეხუთე", "ოცდამეხუთე", "ას მეექვსე"."""
    head, _, last = words.rpartition(" ")
    if last in ("ერთი", "პირველი"):
        return f"{head} მეერთე" if head else "პირველი"
    if head and last in MULTIPLES and " " not in head:
        return f"მე{head}{last[:-1]}ე"
    tens, joint, ones = last.partition("ცდა")
    last = f"{tens}ცდამე{ones}" if joint else f"მე{last}"
    return (f"{head} " if head else "") + re.sub("[აი]$", "ე", last)


def value(written: str) -> tuple[int, str]:
    """The whole number and the decimals of what is written."""
    written = written.replace(" ", "")
    if re.fullmatch(r"[1-9]\d{0,2}(?:\.\d{3}){2,}|[1-9]\d{0,2}(?:,\d{3}){2,}|[1-9]\d{0,2}[.,]\d{3}", written):
        return int(re.sub("[.,]", "", written)), ""
    whole, _, decimals = written.replace(",", ".").rpartition(".") if re.search("[.,]", written) else (written, "", "")
    whole = whole.replace(".", "")
    return int(whole), decimals


def is_date(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def is_english(m: re.Match[str]) -> bool:
    """Whether the line around a place has English words and no Georgian ones."""
    around = before(m).split("\n")[-1] + " " + after(m).split("\n")[0]
    if re.search(G, around):
        return False
    return len([word for word in re.findall(r"[a-z]+", around.lower()) if word in ENGLISH["words"]]) > 1


def english(number: int) -> str:
    for size, name in ((10**9, "billion"), (10**6, "million"), (1000, "thousand"), (100, "hundred")):
        if number >= size:
            return f"{english(number // size)} {name}" + (f" {english(number % size)}" if number % size else "")
    if number < 20:
        return ENGLISH["ones"][number]
    return ENGLISH["tens"][number // 10 - 2] + (f"-{ENGLISH['ones'][number % 10]}" if number % 10 else "")


class Rules(Steps):
    # The capitals of Mtavruli by the usual letters.
    signs: ClassVar[dict[int, str]] = {code: chr(code - 0x1C90 + 0x10D0) for code in range(0x1C90, 0x1CBB)}

    def prepare(self, text: str) -> str:
        """Also parts "წლისიანვარში"."""
        return re.sub(rf"(?<=\d წლის)(?=(?:{MONTH_FORMS}))", " ", super().prepare(text))

    def steps(self) -> Iterable[Step]:
        yield from self._names()
        yield from self._phones()
        yield (
            rf"{START}(\d{{1,9}})(%)?{END}",
            lambda m: english(int(m[1])) + (" percent" if m[2] else "") if is_english(m) else None,
        )
        yield from self._short_forms()
        yield from self._dates()
        yield from self._times()
        yield from self._sums()
        yield from self._romans()
        yield from self._ordinals()
        yield from self._amounts()
        yield from self._numbers()

    # The words of numbers.

    def _whole(self, number: int) -> str:
        """Unicode writes "ასოცი" for "ას ოცი" and has a slip in "თვრამეტი"."""
        if number >= 10**15:
            return self._digits(str(number))
        said = self.count(number).replace("თრვამეტი", "თვრამეტი")
        return re.sub(r"(?<!\w)((?:ორ|სამ|ოთხ|ხუთ|ექვს|შვიდ|რვა|ცხრა)?ას)(?=[ა-ჰ]{2})", r"\1 ", said)

    def _digits(self, written: str) -> str:
        return " ".join(self._whole(int(digit)) for digit in written if digit.isdigit())

    def _pair(self, written: str) -> str:
        return self._digits(written) if written[0] == "0" else self._whole(int(written))

    def _say(self, written: str, *, half: bool = False) -> str:
        """A number as written. `half`: "2,5" is "ორნახევარი", as people say it with a noun."""
        if written[0] == "0" and written.isdigit() and len(written) > 1:
            return self._digits(written)
        whole, decimals = value(written)
        if not decimals.strip("0"):
            return self._whole(whole)
        if half and decimals.rstrip("0") == "5" and whole < 100:
            return agree(self._whole(whole), "") + "ნახევარი" if whole else "ნახევარი"
        if len(decimals) > 3:
            return f"{self._whole(whole)} მთელი {self._digits(decimals)}"
        part = ("მეათედი", "მეასედი", "მეათასედი")[len(decimals) - 1]
        return f"{self._whole(whole)} მთელი {self._whole(int(decimals))} {part}"

    def _nth(self, number: int | str) -> str:
        return nth(self._whole(int(number)))

    def _groups(self, written: str) -> str:
        """Digits in the groups in which they are written; a mobile number is 3-2-2-2."""
        groups: list[str] = []
        for group in re.findall(r"\d+", written):
            if len(group) == 9:
                groups += re.findall(r"^\d{3}|\d\d", group)
            elif len(group) == 12 and group.startswith("995"):
                groups += [group[:3], group[3:6], *re.findall(r"\d\d", group[6:])]
            else:
                groups += re.findall(r"\d{3}(?!\d(?!\d))|\d{1,2}", group) if len(group) > 4 else [group]
        return ", ".join(self._digits(group) for group in groups)

    def _range(self, first: str, last: str, kind: str = "ი") -> str:
        """Two numbers that share a noun: "ორ-სამი დღე", but "ორი ათას ათი-ორი ათას თორმეტი წლები"."""
        return f"{agree(first, kind if ' ' in first else '')}-{last}"

    def _end(self, text: str, end: int, number: str, noun: str = "", case: str = "") -> tuple[str, int]:
        """The number and its noun with the ending after them, or in the shape for the words that follow."""
        noun, _, rest = noun.partition("|")
        rest = f" {rest}" if rest else ""

        def bent(case: str) -> str:
            if not noun:
                return decline(number, case) + rest
            kind = shape(case)
            said = [agree(word, kind) for word in (number, *noun.split()[:-1]) if word]
            if kind == "მა" and noun.split()[0] in MULTIPLES:
                said[0] = number
            return " ".join([*said, decline(noun.split()[-1], case)]) + rest

        m = TAIL.match(text, end)
        # "5ა" is a house or a class, and "5 ზე" may be anything but an ending after a unit in letters.
        if m and not m["apart"] and not m["gap"] and m["end"] in ("ა", "ი", "მ", "დ", "ვე"):
            m = None
        if m and m["gap"] and " " in m["gap"] and len(m["end"]) < 2:
            m = None
        if m:
            written, more = (m["apart"], "") if m["apart"] else (m[4], m[5] or "")
            case = CASE_OF[written]
            if case == "erg" and shape_ahead_of(text, m.end()) == "მა" and not noun:
                return agree(number, "მა"), m.end()
            said = bent(case)
            said = with_particle(said, case, more)
            return said + (m["quote"] or ""), m.end()
        if glued := GLUED.match(text, end):
            word = glued[1] or glued[2] or glued[3]
            stem = number.removesuffix("ი")
            if noun:
                stem = " ".join([stem, *(agree(part, "") for part in noun.split()[:-1])]) + noun.split()[-1][:-1]
            if word[0] in "იე" and stem[-1] in "აე":
                stem = stem[:-1]
            return stem + word, glued.end()
        if case or REACHED.match(text, end):
            return bent(case or "dat"), end
        if hyphen := re.compile(rf"[-–](?={G}{{2}})").match(text, end):
            return (bent("nom") if noun else agree(number, shape_ahead_of(text, end))) + " ", hyphen.end()
        return bent("nom") if noun else agree(number, shape_ahead_of(text, end)), end

    # Steps.

    def _names(self) -> Iterable[Step]:
        yield (
            (
                r"(?<![\w@])@[a-z_][\w.]*\w"
                rf"|(?<![\w.-])[a-zA-Z0-9][\w-]*(?:\.[\w-]+)*\.(?:(?:{SITES})(?:/[^\s<>]*[^\s<>.,;:!?)])?|{FILES})(?![^\W_])"
            ),
            lambda m: m[0],
        )
        yield r"#[^\W\d]\w*", lambda m: m[0]
        yield r"&\w+;|&#\d+;", lambda m: m[0]
        yield r"(?<![\w/])24/7(?:-ზე)?(?![\w/])", lambda _: "ოცდაოთხი საათი, შვიდი დღე"
        yield r"<3(?!\d)", lambda _: "გული"
        yield (
            (
                rf"(?<!\d)({YEAR})-(0\d|1[0-2])-([0-3]\d)[T ]([012]\d):([0-5]\d)(?::([0-5]\d))?(?:\.\d+)?"
                r"(?:Z|[+-]\d\d:?\d\d)?"
            ),
            lambda m: (
                f"{self._date(m[3], m[2], m[1])}, {self._clock(m[4], m[5])}"
                + (f" {self._whole(int(m[6]))} წამი" if m[6] and int(m[6]) else "")
            ),
        )
        # "7 (შვიდი)" says the number twice.
        yield (
            rf"{START}(\d{{1,7}}) ?\(({G}[ა-ჰ ]*)\)",
            lambda m: m[2] if m[2].replace(" ", "")[:-1] == self._whole(int(m[1])).replace(" ", "")[:-1] else None,
        )

    def _phones(self) -> Iterable[Step]:
        yield (
            r"(?<![\w*])\*(\d{1,4}(?:\*\d+)*)#",
            lambda m: "ვარსკვლავი " + " ვარსკვლავი ".join(self._digits(part) for part in m[1].split("*")) + " დიეზი",
        )
        gap, free = r"[\s().–-]{0,3}", r"(?<![\w,/])(?<!\d\.)(?<!\d[-–])"
        yield (
            rf"{free}(\+\s?|00)([1-9]\d{{0,2}}(?:{gap}\d){{7,12}})(?!\d)",
            lambda m: ("პლუს " if "+" in m[1] else "ნული ნული, ") + self._groups(m[2]),
        )
        yield r"(?<![\w.,])\+(\d{1,3})(?= ?\(00\d+\))", lambda m: f"პლუს {self._digits(m[1])}"
        yield rf"{free}\(?995\)?(?:{gap}\d){{9}}(?!\d)", lambda m: self._groups(m[0])
        yield rf"{free}\(?0?5\d\d\)?(?:{gap}\d){{6}}(?![\d%])(?! ?(?:{MONEYS}|{BIGS}))", self._mobile
        yield rf"{free}\(?0 ?(?:32|[34]\d\d|800|90\d)\)?(?:{gap}\d){{5,7}}(?!\d)", self._called
        yield rf"{free}\d-\d{{3}}-\d{{3}}-\d{{4}}(?!\d)", lambda m: self._groups(m[0])
        yield (
            rf"{free}\d{{1,3}}([- ])\d\d\1\d\d(?:\1\d\d)?(?![\w-]|[.,]\d)",
            lambda m: self._called(m) if PHONE.search(before(m)) or m[1] == "-" else None,
        )
        yield (
            rf"{free}\d{{3,9}}(?: \d{{2,4}})*(?![\w]|[.,]\d)(?! ?(?:{MONEYS}|{BIGS}|{UNIT}|%|წ|კაც|-?ჯერ|ადამიან))",
            lambda m: (
                self._called(m)
                if PHONE.search(before(m)[-25:])
                and (len(m[0]) > 4 or re.search(rf"(?:რეკ{G}*|ხაზ{G}*|:) $", before(m)))
                else None
            ),
        )
        yield (
            rf"{START}(112|911|100|1\d{{3}}|0\d\d)(?=-?(?:ში|ზე)? (?:და\w*?)?რეკ)",
            lambda m: self._end(m.string, m.end(), self._digits(m[1])),
        )
        # The number of a bank account.
        yield (
            r"(?<![\w-])[A-Z]{2}\d\d ?[A-Z]{2}[\d ]{10,22}\d(?!\w)",
            lambda m: ", ".join(
                part if part.isalpha() else self._groups(part) for part in re.findall(r"[A-Z]+|\d+", m[0])
            ),
        )
        yield r"(?<=ISBN) ?:? ?[\d-]{10,17}(?!\w)", lambda m: f" {self._groups(m[0])}"
        yield r"(?<![\w.,-])\d\d\.\d\d\.\d\d\.\d{3}(?:\.\d+)*(?!\w)", lambda m: self._groups(m[0])
        yield (
            rf"(?<![\w.,/-])\d{{4,}}(?: \d{{4,}})*(?![\w-]|[.,]\d)(?! ?(?:{MONEYS}|{BIGS}|წ))",
            lambda m: (
                self._groups(m[0])
                if CODE.search(before(m))
                or (len(m[0]) > 9 and m[0][-3:] != "000")
                or (len(m[0]) > 6 and m[0][-3:] != "000" and CONTRACT.search(before(m)))
                else None
            ),
        )

    def _mobile(self, m: re.Match[str]) -> Said:
        if re.search(r"\d{3} \d{3} \d{3}$", m[0]) and not PHONE.search(before(m)):
            return None
        return self._called(m)

    def _called(self, m: re.Match[str]) -> Said:
        said, tail = self._groups(m[0]), TAIL.match(m.string, m.end())
        return self._end(m.string, m.end(), said) if tail and tail["gap"] else said

    def _short_forms(self) -> Iterable[Step]:
        yield r"(?<![\w.])(ს|სოფ)\. ?(?=[ა-ჰ]{3})(?<=სოფ\.)|(?<![\w.])სოფ\. ", lambda m: self._place(m, "სოფელი")
        yield (
            rf"(?<={G}ის )ქ\.(?=\s?(?:[№#N]|\d|,|;|\)|$|\n|მე-|კორპ|სახლ|ნომ|\|))|(?<={G}ს )ქ\.(?=\s?(?:[№#N] ?\d|\d))",
            lambda m: self._stop(m, "ქუჩა"),
        )
        yield r"(?<![\w.])ქ\. ?(?=[ა-ჰ]{3})", lambda m: self._place(m, "ქალაქი")
        yield (
            rf"(?<={G}ის )({longest_first(DATA['places'])})(?:\.|(?!\w))",
            lambda m: self._stop(m, DATA["places"][m[1]]),
        )
        yield (
            rf"(?<![\w.])(?!ტ\. ?\(?[05]\d\d)({longest_first(DATA['labels'])})\. ?(?=[№#N]?\d|{R}+(?!\w))",
            lambda m: None if m[1] in ("ბ", "კ") and not ADDRESS.search(before(m)) else DATA["labels"][m[1]] + " ",
        )
        yield (
            r"(?<![\w.])(?<!\d )(გვ|სურ|ცხრ|მუხ|კორპ|სართ|აუდ) (?=\d)",
            lambda m: DATA["labels"][m[1]] + " ",
        )
        georgian = longest_first(short for short in SHORT_MONTHS if short[0] > "z")
        yield (
            rf"(?<![\w.])(?<!\d )({georgian})\. (?=\d\d?(?![\w.:]))",
            lambda m: MONTHS[SHORT_MONTHS[m[1]] - 1] + " ",
        )
        # "&" has become "და" by now.
        yield (
            r"(?<!\w)(?:S და P|H და M|AT და T|R და D|Q და A|P და G|B და B)(?!\w)",
            lambda m: m[0].replace("და", "ენდ"),
        )
        languages = longest_first(DATA["languages"])
        yield (
            rf"(?<![\w.])({languages})\.(?=\s?[:–—-]?\s?[„“\"«]?[^\W\d_ა-ჰ])|(?<=\()({languages})\.(?= )",
            lambda m: DATA["languages"][m[1] or m[2]] + " " * after(m)[:1].isalnum(),
        )
        yield (
            rf"(?<!\w)({languages})\. ?(?=ენ(?:ა|ის|ით)(?:ზე|ში|ს)?(?!\w))",
            lambda m: self._agreed(m, DATA["languages"][m[1]].replace("ულად", "ული").replace("ურად", "ური")) + " ",
        )
        yield (
            rf"(?<![\w.])({longest_first(DATA['books'])})\. ?(?=\d{{1,3}}[:,] ?\d)",
            lambda m: DATA["books"][m[1]] + " ",
        )
        # Short forms that are read only in front of some words.
        for what, said in DATA["beside"].items():
            yield rf"(?<!\w){what}", lambda _, said=said: said
        yield (
            r"(?<!\w)(?:(ელ)[.-]? ?-?(?=ფოსტ|მისამართ|ვერსი|სიგარეტ)|(მინ|მაქს)\. ?(?=[ა-ჰ]{3}))",
            lambda m: (
                self._agreed(m, {"ელ": "ელექტრონული", "მინ": "მინიმალური"}.get(m[1] or m[2], "მაქსიმალური")) + " "
            ),
        )
        yield (
            rf"(?<!\w)(?<!\d )(?<!{R} )სს(?:(?=\s?[„“\"«]| [A-Z])|(?<![ეი] სს)-({ENDING}))",
            lambda m: decline("სააქციო საზოგადოება", CASE_OF[m[2]] if m[1] else "nom"),
        )
        # "[2]" is the mark of a footnote.
        yield r"(?<=[ა-ჰ.,;!?\]”“\"»)])\[\d{1,3}\]", lambda _: ""
        yield (
            (
                rf"(?<![\w./-])({longest_first(DATA['stops'])})"
                rf"(?:\.|(?<=\.{G})(?!\w)|(?<= {G})(?!\w))(?!{G}\.|\.)(?:-({ENDING}))?"
            ),
            self._stopped,
        )
        yield (
            rf"(?<![\w./-])(?<!\d )({longest_first(DATA['whole'])})(?![\w/])(?: ?-({ENDING}))?(?![\w/-]|\.{G})",
            self._stopped,
        )
        yield r"(?<!\w)თბ\.(?=, ?(?:19|20)\d\d)", lambda _: "თბილისი"
        yield r"(?<!\w)ტელ(?:\.|(?=\s?[:+\d]))", lambda m: self._stop(m, "ტელეფონი")
        yield r"(?<!\w)მობ(?:\.|(?=\s?[:;+\d]))", lambda m: self._stop(m, "მობილური")
        yield (
            rf"(?<![\w.])({DAY})\.?{DASH}({DAY})(?:\.|(?=[:,]| \d\d?[:.-]))",
            lambda m: f"{decline(DATA['days'][m[1]], 'from')} {decline(DATA['days'][m[2]], 'gen')} ჩათვლით",
        )
        yield rf"(?<![\w.])(?<!\d )({DAY})(?:\.|(?!\w))", self._day
        yield r"[№#](?=\s?მე-\d|\s?\d+\s?[-–]\s?ე(?!\w))\s?", lambda _: ""
        yield (
            r"(?:№\s?|#\s?|(?<![\w.])N[°o]?[. ]?)(\d+)(?![\d/]|[.,]\d)",
            self._numbered,
        )
        yield (
            r"№\s?(?=\w)|#\s?(?=\d)|(?<![\w.])N[. ]?(?=\d)",
            lambda m: "" if NUMBER_WORD.search(before(m)) else "ნომერი ",
        )

    def _numbered(self, m: re.Match[str]) -> Said:
        said, end = self._end(m.string, m.end(), self._pair(m[1]) if len(m[1]) < 5 else self._groups(m[1]))
        if NUMBER_WORD.search(before(m)):
            return said, end
        return ("ნომერი " if said.endswith("ი") or said[-1] in "აე" else "ნომერ ") + said, end

    def _day(self, m: re.Match[str]) -> str | None:
        """Say "ორშაბათი". "ხუთ" and "სამ" are numbers too, so they are days only beside other days."""
        rest = after(m)
        is_stopped, at_time = m[0][-1] == ".", re.match(r":? ?\d\d?[:.]\d\d| (?:დილ|საღამო|შუადღ)", rest)
        is_day = is_stopped and (at_time or DAY_BEFORE.search(before(m)) or DAY_AFTER.match(rest))
        if m[1] not in ("სამ", "ოთხ", "ხუთ", "კვი"):
            is_day = is_day or at_time or (is_stopped and re.match(r"[,:)]| ?\d", rest))
        return DATA["days"][m[1]] + " " * rest[:1].isdigit() if is_day else None

    def _place(self, m: re.Match[str], said: str) -> str:
        return self._agreed(m, said) + " "

    def _agreed(self, m: re.Match[str], said: str) -> str:
        """Say "ქალაქი თბილისი" and "ქალაქ თბილისის", but "ელექტრონული ფოსტის"."""
        word = NEXT_WORD.match(m.string, m.end())
        if not word or re.match(rf"{G}{{,5}}\. ?\S", m.string[word.start(1) :]):
            return said
        is_genitive = re.search(r"(?:ის|ით|იდან|თვის|გან|კენ)$", word[1]) and not re.search(f"{G}ისი$", word[1])
        is_noun = not said.endswith(("ული", "ური"))
        return agree(said, "" if is_genitive and is_noun else shape_of(word[1], after(m)[len(word[0]) :]))

    def _stopped(self, m: re.Match[str]) -> str:
        said = DATA["stops"].get(m[1]) or DATA["whole"][m[1]]
        if m[2]:
            return decline(said, CASE_OF[m[3]])
        if said.endswith(("ული", "ური")) or said in DATA["titles"]:
            said = self._agreed(m, said)
        return self._stop(m, said)

    def _stop(self, m: re.Match[str], said: str) -> str:
        """A short form's words, with a full stop again when its stop ends the text or the line."""
        rest = after(m)
        if m[0].endswith(".") and re.match(r"[\"»”)]*\s*(?:$|\n)", rest):
            return f"{said}."
        return said + " " * (m[0].endswith(".") and (rest[:1].isalnum() or rest[:1] in tuple("+№#")))

    def _date(self, day: str, month: str, year: str, case: str = "nom") -> str:
        """Say "ორი ათას თოთხმეტი წლის ხუთი მაისი"."""
        said = "პირველი" if int(day) == 1 else self._whole(int(day))
        return f"{self._whole(int(year))} წლის {agree(said, shape(case))} {decline(MONTHS[int(month) - 1], case)}"

    def _dates(self) -> Iterable[Step]:
        def full(m: re.Match[str]) -> Said:
            day, month, year = m["day"], m["month"], m["year"]
            if not is_date(day, month):
                return None
            if len(year) == 2:
                year = f"20{year}" if int(year) < 60 else f"19{year}"
            word = m["word"] or ""
            tail = TAIL.match(m.string, m.end())
            case = CASE_OF[tail["apart"] or tail[4]] if tail and not word else "dat" if word == "წელს" else "nom"
            if case == "nom" and not word and HAPPENS.search(before(m)):
                case = "dat"
            said = self._date(day, month, year, "gen" if word == "წლის" else case)
            if m["first"]:
                first = "პირველი" if int(m["first"]) == 1 else self._whole(int(m["first"]))
                said = said.replace(" წლის ", f" წლის {agree(first, '')}-", 1)
            return said, tail.end() if tail and not word else m.end()

        yield (
            (
                r"(?:(?<![\w.,/:])|(?<=[ა-ჰ]))(?<!\d-)(?:(?P<first>\d{1,2})[-–](?=\d{1,2}\.))?"
                r"(?P<day>\d{1,2})(?P<sign>[./-])(?P<month>\d{1,2})(?P=sign)(?P<year>(?:19|20)\d\d|(?<!-)\d\d)(?!\d|[./]\d)"
                r"(?:\s?(?P<word>წელს|წლის|წ\.?)(?!\w))?"
            ),
            full,
        )
        yield (
            rf"{START}({YEAR})[-./](0\d|1[0-2])[-./]([0-3]\d)(?![\w-])",
            lambda m: self._date(m[3], m[2], m[1]) if is_date(m[3], m[2]) else None,
        )
        yield (
            rf"(?<!\w)({longest_first(SHORT_MONTHS)})-(\d\d)-({YEAR})(?!\d)",
            lambda m: self._date(m[2], str(SHORT_MONTHS[m[1]]), m[3]),
        )
        # "05.09-ში", "20.05-დან 25.05-მდე".
        yield (
            rf"{START}(\d\d?)\.(0[1-9]|1[0-2])(?=-(?:ს|ში|დან|მდე|ის)(?!\w))",
            lambda m: self._short_date(m) if is_date(m[1], m[2]) and not CLOCK.search(before(m)) else None,
        )
        yield (
            rf"{START}(\d\d?)\.(\d\d?)(?![\w%-]|[.,:/]\d)(?! ?(?:{UNIT}|{MONEYS}|{BIGS}))",
            lambda m: (
                self._day_of_month(m)
                if is_date(m[1], m[2])
                and (
                    DATED.search(before(m))
                    or (len(m[2]) == 2 and (WEEKDAY.match(after(m)) or re.match(r": [ა-ჰ]", after(m))))
                )
                else None
            ),
        )
        # "1 მაისს", "1-7 თებერვალს", "1 და 2 ივნისს".
        yield (
            rf"{LOOSE}1(?:-?(?:ელი?|ლი?))?(?=(?:(?:\s?[-–]\s?|, | და )\d{{1,2}})* ?(?:{MONTH}|{SHORT_MONTH}))",
            lambda m: agree("პირველი", "" if after(m)[:1] in "-–" else shape_ahead_of(m.string, m.end())),
        )
        yield (
            rf"(?<=\d )({longest_first(SHORT_MONTHS)})(?:\.|(?![\w.]))",
            lambda m: None if is_english(m) else self._end(m.string, m.end(), "", MONTHS[SHORT_MONTHS[m[1]] - 1]),
        )
        month_ahead = re.compile(rf"\d\s?(?:{MONTH}|{SHORT_MONTH})[.,]? $")
        # "22 ნოემბერი 2017" has no word for the year.
        yield (
            rf"{LOOSE}({YEAR})(?![\w-]|[.,:/]\d| ?წ)",
            lambda m: (
                f"{agree(self._whole(int(m[1])), kind)} {'წელი' if kind else 'წელს'}"
                if month_ahead.search(before(m))
                and (kind := "" if re.search(r"[^ი]ს[.,]? $", before(m)) else "ი") is not None
                else None
            ),
        )
        yield (
            rf"{START}({YEAR})\s?[-–—/]\s?({YEAR}|\d\d)(?![\w]|[.,:/]\d|-\d)(\s?წწ(?!\w)\.?)?",
            self._years,
        )
        yield r"(?<=\d) ?წწ(?:\.|(?!\w))", lambda m: self._stop(m, " წლები")
        yield rf"{LOOSE}(\d{{1,4}})[ -]?წ(?:\.|(?![\w/]))(?!\s?{G}\.)", self._year

    def _day_of_month(self, m: re.Match[str]) -> str:
        case = "dat" if re.search(r"ს,? ?\(?$", before(m)) or re.match(r",? \(?[ა-ჰ]+ს(?!\w)", after(m)) else "nom"
        day = "პირველი" if int(m[1]) == 1 else self._whole(int(m[1]))
        return f"{agree(day, shape(case))} {decline(MONTHS[int(m[2]) - 1], case)}"

    def _short_date(self, m: re.Match[str]) -> Said:
        said, end = self._end(m.string, m.end(), "", MONTHS[int(m[2]) - 1])
        day = "პირველი" if int(m[1]) == 1 else self._whole(int(m[1]))
        case = CASE_OF[tail[4]] if (tail := TAIL.match(m.string, m.end())) else "nom"
        if case == "in":
            case, said = "dat", decline(MONTHS[int(m[2]) - 1], "dat")
        return f"{agree(day, shape(case))} {said}", end

    def _years(self, m: re.Match[str]) -> Said:
        first, last = int(m[1]), int(m[2])
        if len(m[2]) == 2 and last != (first + 1) % 100 and not re.match(" ?წ", after(m)):
            return None
        if len(m[2]) == 4 and last <= first:
            return None
        said, end = self._end(m.string, m.end(), self._whole(last))
        if m[3]:
            is_inside = re.match(rf" {G}{{3}}", after(m)) and before(m)[-1:] != "("
            said = (
                f"{agree(self._whole(last), '')} წლებში" if is_inside else self._stop(m, f"{self._whole(last)} წლები")
            )
            return f"{agree(self._whole(first), '' if is_inside else 'ი')}-{said}", m.end()
        kind = "ი" if said[-1] in "იაე" else ""
        return f"{agree(self._whole(first), kind)}-{said}", end

    def _year(self, m: re.Match[str]) -> Said:
        """Say a year: "2014 წ." is "წელი", "წელს" or "წლის" by what comes next."""
        number, rest = self._whole(int(m[1])), after(m)
        if TAIL.match(m.string, m.end()) and rest[:1] == "-":
            return self._end(m.string, m.end(), number, "წელი")
        if re.match(" ?[,)]", rest) and re.search(r"(?:ავტომობილი|მანქანა|ავტომანქანა|ავტო),? $", before(m)):
            return f"{number} წლის"
        if re.match(" ?[,)]", rest) and CAR.search(before(m).split("\n")[-1] + rest.split("\n")[0]):
            return f"{number} წლის"
        if len(m[1]) < 3 or re.match(
            rf"\s?(?:\d{{1,2}}(?:-?ლი|-?ელი)?[- –]|{MONTH}|ბოლო|დასაწყის"
            r"|გაზაფხ|ზაფხ|შემოდგ|ზამთ|მონაცემ|მდგომარეობ|არჩევნ)",
            rest,
        ):
            return f"{number} წლის" + " " * rest[:1].isalnum()
        if re.match(rf" {G}{{2,}}", rest) and not re.search(r"\($", before(m)):
            return f"{agree(number, '')} წელს"
        return self._stop(m, f"{number} წელი")

    def _clock(self, hours: str, minutes: str, case: str = "nom") -> str:
        """Say a time: "ათი საათი და ოცდაათი წუთი", "ათ საათსა და ოცდაათ წუთზე", "ათ საათზე"."""
        hour = "პირველი" if int(hours) == 1 else self._whole(int(hours))
        if not int(minutes):
            return f"{agree(hour, shape(case))} {decline('საათი', case)}"
        kind = shape(case)
        joint = "საათი და" if case in ("nom", "is") else "საათისა და" if kind == "ი" else "საათსა და"
        return f"{agree(hour, kind)} {joint} {agree(self._whole(int(minutes)), kind)} {decline('წუთი', case)}"

    def _times(self) -> Iterable[Step]:
        hour, minute = r"([01]?\d|2[0-4])", r"([0-5]\d)"
        yield r"(?<![\w.,:])\d{1,3}: ?\d{1,6}(?:[-–]\d{1,3})?(?:, ?\d{1,3}(?![:\w]))*(?![\d:]|-?[ა-ჰ])", self._verses
        yield (
            rf"(?<!\w)([1-4])(?= (?:{longest_first(NEAR['verse'])}){G}* \d)",
            lambda m: self._nth(m[1]),
        )
        yield (
            rf"{START}(\d{{1,2}}):([0-5]\d):([0-5]\d)(?![\w:]|[.,]\d)",
            lambda m: f"{self._whole(int(m[1]))} საათი {self._whole(int(m[2]))} წუთი {self._whole(int(m[3]))} წამი",
        )
        yield (
            rf"{START}(\d{{1,2}}):([0-5]\d[.,]\d{{1,3}})(?![\w:])",
            lambda m: f"{self._whole(int(m[1]))} წუთი {self._say(m[2].lstrip('0'))} წამი",
        )
        yield (
            (
                rf"{START}{hour}[:.]{minute}{DASH}{hour}[:.]{minute}(?![\w:%]|[.,/]\d)(?! ?(?:{BIGS}|{UNIT}|{MONEYS}))"
                r"(?:\s?(?:სთ(?!\w)\.?|საათამდე|საათი|სთ-მდე)|-მდე)?"
            ),
            lambda m: (
                f"{self._clock(m[1], m[2], 'from')} {self._clock(m[3], m[4], 'to')}"
                if ":" in m[0] or CLOCK.search(before(m)) or (m[2] in ("00", "30") and m[4] in ("00", "30"))
                else None
            ),
        )
        # The time that a player was on the field.
        yield (
            rf"{LOOSE}(\d{{1,2}}):([0-5]\d) წუთი(?!\w)",
            lambda m: (
                f"{self._whole(int(m[1]))} წუთი და {self._whole(int(m[2]))} წამი"
                if re.search("საშუალ|თამაშ|ქულ", before(m)[-80:] + after(m)[:30])
                else None
            ),
        )
        yield (
            rf"{LOOSE}{hour}:{minute}(?!\d|[:/]\d|[.,]\d)(\s?(?:სთ(?!\w)\.?|საათ{G}*))?",
            lambda m: (
                None
                if self._is_score(m)
                or VERSE.search(before(m))
                or RATIO.search(before(m))
                or re.match(r"[-–]\d|-ში(?!\w)", after(m))
                else self._at(m)
            ),
        )
        yield (
            (
                rf"{LOOSE}{hour}[.]{minute}(?!\d|[:/]\d|[.,]\d)(?! ?(?:{BIGS}|{MONEYS}|%|პროც))"
                rf"(\s?(?:სთ(?!\w)\.?|საათ{G}*))?"
            ),
            lambda m: (
                self._at(m)
                if m[3]
                or (CLOCK.search(before(m)) and not re.match(rf" ?{UNIT}", after(m)))
                or (re.match(r"-(?:ზე|დან|მდე)(?!\w)", after(m)) and m[2] in ("00", "30", "15", "45"))
                else None
            ),
        )
        yield (
            rf"{LOOSE}1(?= საათ(?:ზე(?! მეტ| ნაკლ| ადრე| გვიან)|იდან(?= \d)))",
            lambda m: agree("პირველი", shape_ahead_of(m.string, m.end())),
        )
        yield (
            rf"{LOOSE}(\d{{1,3}})(?: : |:)(\d{{1,3}})(?![\w:]|[.,]\d)(?!\s?=)",
            self._score,
        )
        yield (
            rf"{START}(\d{{1,2}})\s?[-–]\s?(\d{{1,2}})(?![\w-]|[.,:]\d)",
            lambda m: (
                self._score(m) if self._is_score(m) or m.string[m.start() - 1 : m.end() + 1] == f"({m[0]})" else None
            ),
        )

    def _verses(self, m: re.Match[str]) -> str | None:
        """Say "სამი ოთხი, თორმეტი" for 3:4,12 after the name of a book."""
        if not VERSE.search(before(m)) and not RATIO.search(before(m)):
            return None
        pair = re.fullmatch(r"(\d+): ?(\d+)", m[0])
        if pair and not VERSE.search(before(m)) and not re.match(r" \d", after(m)):
            return f"{self._whole(int(pair[1]))} {decline(self._whole(int(pair[2])), 'with')}"
        spaced = re.sub(", ?", ", ", re.sub(": ?", " ", m[0]))
        return re.sub(r"\d+", lambda n: self._whole(int(n[0])), spaced)

    def _score(self, m: re.Match[str]) -> Said:
        """Say "სამით ერთი" for a score of 3:1 and "სამი ერთი" for other pairs."""
        first, last = self._whole(int(m[1])), self._whole(int(m[2]))
        in_brackets = m.string[m.start() - 1 : m.end() + 1] == f"({m[0]})"
        if in_brackets or self._is_score(m):
            return f"{decline(first, 'ins')} {last}"
        said, end = self._end(m.string, m.end(), last)
        return f"{first} {said}", end

    def _at(self, m: re.Match[str]) -> Said:
        word, tail = (m[3] or "").strip(), TAIL.match(m.string, m.end())
        if word.startswith("საათ"):
            ending = re.fullmatch(ENDING, word[4:])
            if not ending:
                return None
            case = CASE_OF[ending[1]]
            return with_particle(self._clock(m[1], m[2], case), case, ending[2] or "")
        if tail and (tail["gap"] or tail["apart"]):
            case = CASE_OF[tail["apart"] or tail[4]]
            return with_particle(self._clock(m[1], m[2], case), case, tail[5] or ""), tail.end()
        # "24:19" is no time of a day.
        return self._clock(m[1], m[2]) if m[1] != "24" or m[2] == "00" or word else None

    def _is_score(self, m: re.Match[str]) -> bool:
        if re.match(r"\s?-?(?:ზე|დან|მდე|საათ|სთ|წუთ|წელ|წლ|დღ|კვირ|თვ)", after(m)) or re.match(
            rf"\s?{MONTH}", after(m)
        ):
            return False
        ahead = before(m)
        return bool(SCORE_AHEAD.search(ahead) or SCORE_AFTER.search(after(m)[:25])) and not CLOCK.search(ahead[-16:])

    def _sums(self) -> Iterable[Step]:
        signs = r"(?:\s?[-−–+*×xXхХ÷/:]\s?)"
        yield (
            rf"{START}{N}(?:{signs}{N})+\s?=(?:\s?[-−]?{N}|\s?\?)?(?!\w)",
            lambda m: self._sum(m[0]),
        )
        yield rf"{START}{N}(?: ?[+÷] ?{N})+{END}", lambda m: self._sum(m[0])
        yield (
            rf"{START}({N}) ?[xXхХ×*] ?({N})(?: ?[xXхХ×*] ?({N}))?(?!\d)",
            self._sizes,
        )
        # "2x სწრაფი" and "პაკეტი ×4".
        times = r"(?:[2-9]|1\d|2[0-4])"
        yield (
            (
                rf"{START}({times})[xX×](?![\w-]| ?\d)"
                rf"|(?<!\w)(?<![\dA-Za-z] )(?<!=)[x×]({times})(?![\w.,/:-]| ?[A-Za-z\d])"
            ),
            lambda m: decline(self._whole(int(m[1] or m[2])), "times"),
        )
        yield r"(?<=\d) ?± ?(?=\d)", lambda _: " პლუს-მინუს "
        yield r"(?<=[\w)₾$€%]) ?= ?(?=[\w(₾$€-])", lambda _: " არის "

    def _sum(self, written: str) -> str:
        """Say "ხუთი პლუს სამი უდრის რვას"."""
        out: list[str] = []
        case = "nom"
        for part in re.findall(rf"{N}|[^\s\d]", written):
            if part in SUMS:
                said, case = SUMS[part]
                out.append(said)
            else:
                out.append("რამდენს" if part == "?" else decline(self._say(part), case))
        return " ".join(out)

    def _sizes(self, m: re.Match[str]) -> Said:
        """A size: "60x90 სმ" is "სამოცი ოთხმოცდაათზე სანტიმეტრი"."""
        parts = [self._say(part) for part in m.groups() if part]
        said = " ".join([parts[0], *(decline(part, "on") for part in parts[1:])])
        if unit := re.compile(rf" ?({UNIT})\.?").match(m.string, m.end()):
            noun, end = self._end(m.string, unit.end(), "", UNITS[unit[1]])
            return f"{said} {noun}", end
        return said

    def _romans(self) -> Iterable[Step]:
        def say(m: re.Match[str]) -> Said:
            digits, rest, ahead = m[0], after(m), before(m)
            if not digits or roman(number := from_roman(digits)) != digits:
                return None
            if re.search(r"\d-$", ahead):
                return self._whole(number)
            in_range = re.match(rf"{DASH}{R}{{2,}}(?!\w)", rest) or re.search(rf"(?<!\w){R}+\s?[-–—]\s?$", ahead)
            listed = re.match(rf"(?:,| და) {R}+ {G}", rest)
            georgian = re.match(rf" ?-?{G}|[\"”“»]?-{G}|[.,)] ?|$", rest) and re.search(G, ahead + rest)
            is_named = ROMAN_NOUN.match(rest) or KING.search(ahead) or listed
            if not is_named and not (len(digits) > 1 and (georgian or in_range)):
                return None
            said = self._nth(number)
            if (tail := TAIL.match(m.string, m.end())) and (tail["gap"] or "").strip():
                return self._end(m.string, m.end(), said)
            return agree(said, shape_ahead_of(m.string, m.end()))

        yield ROMAN, say
        yield (
            rf"(?<![\w.,-])([12]?\d){DASH}([12]?\d)(?= სს?(?:\.|-{G}))",
            lambda m: f"{agree(self._nth(m[1]), 'ი')}-{self._nth(m[2])}",
        )
        yield CENTURY, self._century

    def _century(self, m: re.Match[str]) -> Said:
        said = "საუკუნეები" if len(m[1]) > 1 else "საუკუნე"
        if after(m)[:1] == "-":
            return self._end(m.string, m.end(), "", said)
        if re.match(rf" ?(?:{G}{{3}}|\d)", after(m)):
            return decline(said, "gen") + " " * after(m)[:1].isalnum()
        return self._stop(m, said)

    def _ordinals(self) -> Iterable[Step]:
        def say(m: re.Match[str]) -> Said:
            """Say "მე-3", "მე-3-ში", "მე-10-12"."""
            said = self._nth(m[1])
            if m[2]:
                return self._range(said, self._nth(m[2]))
            return self._end(m.string, m.end(), said)

        yield (
            r"(?<!\w)მე(?:\s?[-–—‑]\s?)?(\d{1,4})(?:[-–](?:მე[-–]?)?(\d{1,4}))?(?:\s?[-–]?ე(?!\w))?(?![\d/])",
            say,
        )
        yield (
            rf"{LOOSE}(\d{{1,4}})(?:, ?(\d{{1,3}}))?(?:\s?[-–—‑]\s?ე(?=(?:{ENDING})|(?!\w))| ?ე(?!\w))(?!\.)",
            lambda m: (f"{self._nth(m[1])}, {self._nth(m[2])}", m.end()) if m[2] else self._with_e(m),
        )
        yield (
            rf"{LOOSE}1(?! ?ლ(?!\w))\s?[-–]?\s?(?:ელ|ლ)(ი|{ENDING})?(?!\w)",
            lambda m: decline("პირველი", CASE_OF.get(m[2] or "ი", "nom")) if m[1] else "პირველ",
        )
        yield (
            rf"{LOOSE}(\d{{1,2}}) ?([«„\"]?[აბგდევზ][»“”\"]?)(?= კლას)",
            lambda m: f"{agree(self._nth(m[1]), shape_ahead_of(m.string, m.end()))} {m[2]}",
        )
        yield (
            rf"{START}(\d{{1,4}})(?:[-–](\d{{1,3}}))?(?={NTH.pattern})",
            lambda m: (
                f"{self._nth(m[1])}-{self._nth(m[2])}"
                if m[2]
                else agree(self._nth(m[1]), shape_ahead_of(m.string, m.end()))
            ),
        )
        yield r"(?<=\()(\d)(?= ნაწილი\))", lambda m: self._nth(m[1])

    def _with_e(self, m: re.Match[str]) -> Said:
        said, tail = self._nth(m[1]), re.compile(ENDING).match(m.string, m.end())
        return (decline(said, CASE_OF[tail[1]]) + (tail[2] or ""), tail.end()) if tail else said

    def _amounts(self) -> Iterable[Step]:
        """Numbers with money, thousands, units, percent and degrees."""
        yield rf"{LOOSE}(\d) ?ოთ\.? ?(?=ბინ)", lambda m: self._whole(int(m[1])).removesuffix("ი") + "ოთახიანი "
        minus = r"(?:(?<![^\s(«\"„.…])([-−–+±~≈<>≤≥]\s?))?"
        big = rf"(?: ?({BIGS}|(?:ათას|მილიონ|მილიარდ)(?:{longest_first(CASE_OF)})?(?!\w))\.?)?"
        pair = rf"({N})(?:\s?[-–]\s?({N}))?"
        # Lari without the word: "6.40 ღირს", "კაკლის 5 ლარი, თხილის 4.50".
        yield rf"{START}(\d{{1,3}}[.,]\d\d)(?![\w%-]|[.,:/]\d)", self._bare_price
        # Inches: "57”-65”", "15.6″", "15" ეკრანი".
        inches = "ეკრან|მონიტორ|დისპლ|ტელევიზორ|დიაგონალ|ლეპტოპ|ნოუთბუქ"
        yield (
            (
                rf"{START}({N})(?:[”″\"]|'')\s?[-–]\s?({N})(?:[”″\"]|'')(?!\w)"
                rf"|{START}(?<![′”“\"=])({N})(?:(?<!\d\d\d)″|(?:[”\"]|'')(?= ?-?(?:იან{G}* )?(?:{inches})))"
            ),
            lambda m: self._end(
                m.string,
                m.end(),
                self._range(self._say(m[1]), self._say(m[2])) if m[1] else self._say(m[3]),
                "დიუიმი",
            ),
        )
        # "3.2 პუნქტში" is a part of a text.
        yield (
            rf"{START}(\d{{1,2}})\.(\d{{1,2}})(?= (?:ქვე)?პუნქტში(?!\w))",
            lambda m: f"{self._whole(int(m[1]))} წერტილი {self._pair(m[2])}",
        )
        yield rf"{START}100 ?%(?= (?:შესაბამისობ|გარანტი))", lambda _: "ასპროცენტიანი"
        yield (
            rf"{START}({N})(?<=[.,]\d\d) ?აშშ(?:-ის)? ?დოლარ({longest_first(CASE_OF)})?(?!\w)",
            self._us_price,
        )
        yield (
            rf"{START}([$€₾]) ?({N})(?<=[.,]\d\d)(?![\d-])(?! ?(?:{BIGS}|მილი|ათას))",
            lambda m: self._price(m, m[2], MONEY[m[1]]),
        )
        yield (
            (
                rf"{START}({N})(?<=[.,]\d\d) ?(?:([₾$€]|(?:GEL|USD|EUR|ლრ)(?!\w))"
                rf"|(ლარ|დოლარ|ევრო)({longest_first(CASE_OF)})?(?!\w))"
            ),
            lambda m: self._price(m, m[1], MONEY[m[2] or ("ევრო" if m[3] == "ევრო" else f"{m[3]}ი")], m[4]),
        )
        yield (
            rf"{minus}(?<![\w.,/:])([$€₾£₽¥]) ?{pair}{big}",
            lambda m: self._amount(m, m[1], m[3], m[4], m[5], MONEY[m[2]]),
        )
        yield (
            (
                rf"{minus}{LOOSE}{pair}{big}(\+)?"
                rf"(?: ?(?:({MONEYS})(?!-?იან)|(%)|(°|º) ?([CСFცf])?(?!\w)|-?({UNIT}))\.?)(?P<per>{PER_UNIT})?"
            ),
            self._measured,
        )
        yield (
            rf"{minus}{LOOSE}{pair}\s?({BIGS})\.?(?P<per>{PER_UNIT})?",
            lambda m: self._amount(m, m[1], m[2], m[3], m[4], ""),
        )

    def _price(self, m: re.Match[str], written: str, name: str, ending: str | None = None) -> Said:
        """Say "სამი ლარი და ორმოცდაათი თეთრი", "სამ ლარსა და ცხრამეტ თეთრს"."""
        (whole, decimals), tail, end = value(written), TAIL.match(m.string, m.end()), m.end()
        if len(decimals) != 2 or not int(decimals) or m[0].endswith("ლარ"):
            return None
        case = CASE_OF[ending or "ი"]
        if tail and not ending and (tail["gap"] or tail["apart"]):
            case, end = CASE_OF[tail["apart"] or tail[4]], tail.end()
        kind = shape(case)
        cents = f"{agree(self._whole(int(decimals)), kind)} {decline(DATA['cents'][name], case)}"
        if not whole:
            return cents, end
        joint = name if case in ("nom", "is") else decline(name, "gen" if kind == "ი" else "dat") + "ა"
        return f"{agree(self._whole(whole), kind)} {joint} და {cents}", end

    def _bare_price(self, m: re.Match[str]) -> Said:
        ahead = before(m).split("\n")[-1]
        is_price = re.match(" (?:ღირს|ღირდა|ჯდება)(?!\\w)", after(m)) or re.search(r"(?:ლარი|₾), [ა-ჰ]+ის $", ahead)
        is_price = is_price or (re.search(r"(?<!\w)კილო $", ahead) and re.search("ლარ|₾", after(m)))
        return self._price(m, m[1], "ლარი") if is_price else None

    def _us_price(self, m: re.Match[str]) -> Said:
        said = self._price(m, m[1], "დოლარი", m[2])
        return (said[0].replace(" დოლარ", " აშშ დოლარ", 1), said[1]) if isinstance(said, tuple) else said

    def _measured(self, m: re.Match[str]) -> Said:
        sign, first, last, big, plus, money, percent, degree, scale, unit = m.groups()[:10]
        ahead = before(m)
        if unit:
            glued = m.string[m.end(5) if plus else m.end(4) if big else m.end(3) if last else m.end(2) : m.start(10)]
            if len(unit) == 1 and ("-" in glued or DEVICE.search(ahead + first)):
                return None
            if len(unit) == 1 and re.match(rf" ?{G}\.|{G}|\"", after(m)):
                return None
            if unit in ("ბ", "ვ", "გ", "ც", "V", "W", "კვ") and (ADDRESS.search(ahead) or re.match(" ?კლას", after(m))):
                return None
            if unit == "კვ" and re.match(r" ?ძაბვ", after(m)):
                unit = "კვტ"
        name = MONEY.get(money or "") or (percent and "პროცენტი") or (degree and "გრადუსი") or UNITS.get(unit or "", "")
        if unit == "ლ" and PRICE.search(ahead):
            name = "ლარი"
        if degree and scale in ("F", "f"):
            name = "გრადუსი|ფარენჰაიტით"
        said = self._amount(m, sign, first, last, big, name)
        if plus and isinstance(said, tuple):
            return said[0].replace(f" {name}", f" პლუს {name}"), said[1]
        return said

    def _amount(
        self, m: re.Match[str], sign: str | None, first: str, last: str | None, big: str | None, name: str
    ) -> Said:
        half = name not in ("პროცენტი", "გრადუსი")
        number = self._say(first, half=half)
        if last:
            number = self._range(number, self._say(last, half=half))
        end = m.end()
        # The stop of "კგ." belongs to it, and the one of "ლარი." and "$." ends a sentence.
        if m[0].endswith(".") and (
            not re.search("[ბ-ჰ]\\.$", m[0]) or m[0][-2] in "ეიოუ" or not after(m).strip(' )»"”“\n')
        ):
            end -= 1
        multiple, case, is_bare = "", "", False
        if big:
            root = next((root for root in ("ათას", "მილიონ", "მილიარდ") if big.startswith(root)), "")
            multiple = f"{root}ი" if root else BIG[big]
            case, is_bare = CASE_OF.get(big.removeprefix(root), "") if root else "", big == root
        if (
            not name
            and not is_bare
            and not TAIL.match(m.string, end)
            and not GLUED.match(m.string, end)
            and big[-1:] != "ი"
        ):
            is_bare = not shape_ahead_of(m.string, end)
        per = m.groupdict().get("per")
        if not case and not per and name not in MONEY.values() and MEASURED.match(m.string, end) and not is_bare:
            case = "gen"
        if big in ("k", "K") and not name and (len(first) == 1 or m.string[end : end + 1] == "/"):
            return None
        nouns = f"{multiple} {name}".strip()
        if not case and not per and MASSES.search(name) and not TAIL.match(m.string, end):
            is_bare = is_bare or shares_case(m.string, end)
        if is_bare:
            said = " ".join(agree(word, "") for word in [number, *nouns.split()])
        else:
            said, end = self._end(m.string, end, number, nouns, case)
        if per:
            said += f" {PER[per.strip(' /')]}"
        return self._signed(m, sign, said), end

    def _signed(self, m: re.Match[str], sign: str | None, said: str) -> str:
        """The words with a minus only where one is meant: a dash in front of a number is mostly a dash."""
        if not sign:
            return said
        mark, gap = sign[0], sign[1:]
        if mark in "-−–":
            if (not gap and re.match(" ?-?ფასდაკლ", after(m))) or re.search(rf"(?<!\w)ფასდაკლებ{G}* $", before(m)):
                return said
            is_minus = not gap and not re.search(r"[\d%]\s*$", before(m))
            is_minus = is_minus and (
                bool(re.search("გრადუს|პროცენტ|მთელი", said))
                or mark == "−"
                or bool(NIGHT.search(before(m)) and re.match(" (?:იყო|იქნება|არის)", after(m)))
                or bool(COLD.search(before(m)) or re.match(" ?გრადუს", after(m)))
            )
            return f"მინუს {said}" if is_minus else f"{sign}{said}"
        words = {"+": "პლუს", "±": "პლუს-მინუს", "~": "დაახლოებით", "≈": "დაახლოებით", "<": "ნაკლები ვიდრე"}
        words |= {">": "მეტი ვიდრე", "≤": "არაუმეტეს", "≥": "არანაკლებ"}
        return f"{words[mark]} {said}"

    def _numbers(self) -> Iterable[Step]:
        yield rf"{LOOSE}1/(2|4|8|16|32) ?-?(ფინალ{G}*)", lambda m: f"{self._nth(m[1])}დ{m[2]}"
        yield rf"{LOOSE}(\d{{1,4}})/(\d{{1,4}})(?![\w/]|[.,]\d)", self._slash
        yield (
            r"(\d*) ?([½¼¾⅓⅔])",
            lambda m: self._end(
                m.string,
                m.end(),
                agree(self._whole(int(m[1])), "") + "ნახევარი"
                if m[1] and m[2] == "½"
                else (f"{self._whole(int(m[1]))} მთელი " if m[1] else "") + self._share(*FRACTION_SIGNS[m[2]]),
            ),
        )
        yield (
            r"(?<![\w.,/:-])\d{1,4}(?:\.\d{1,4}){2,}(?![\w]|[.,]\d)",
            lambda m: " წერტილი ".join(self._whole(int(part)) for part in m[0].split(".")),
        )
        yield r"(?<=[A-Za-z] )\d{1,2}(?= \d{2,4} ?(?:GB|gb|Gb|გბ))", lambda m: self._whole(int(m[0]))
        # "Android 4.4" and "HTML 5.1" are versions.
        yield (
            r"(?<=[A-Za-z] )(\d{1,2})\.(\d{1,2})(?![\w%]|[.,]\d)(?! ?[$€₾])",
            lambda m: self._end(m.string, m.end(), f"{self._whole(int(m[1]))} წერტილი {self._pair(m[2])}"),
        )
        # "1.5 რა უნდა ვიცოდეთ" is the number of a heading.
        yield (
            r"(?m)^(\d{1,2})\.(\d{1,2})(?=\.? [«„\"]?[ა-ჰ]{2,} [ა-ჰ]{2})",
            lambda m: (
                None if HALVED.match(m.string, m.end()) else f"{self._whole(int(m[1]))} წერტილი {self._pair(m[2])}"
            ),
        )
        yield (
            r"(?<=ომეგა)\s?[-–]?\s?([369])(?!\d)",
            lambda m: f" {self._end(m.string, m.end(), self._whole(int(m[1])))[0]}",
        )
        yield rf"{LOOSE}({N})[KkКк](?=/|(?!\w))", lambda m: f"{self._say(m[1])} K"
        # "802.11ax" is a name.
        yield (
            rf"{LOOSE}(\d+)\.(\d+)(?=[a-z]{{1,2}}(?!\w))",
            lambda m: f"{self._whole(int(m[1]))} წერტილი {self._pair(m[2])}",
        )
        yield rf"{LOOSE}(\d0)'?s(?!\w)", lambda m: agree(self._whole(int(m[1])), "") + "იანების"
        yield rf"{LOOSE}([1-7]) ?[*★](?!\w)", lambda m: agree(self._whole(int(m[1])), "") + "ვარსკვლავიანი"
        yield r"(?<=\d[pKk]/)(\d+) ?fps(?!\w)", lambda m: f"{self._whole(int(m[1]))} კადრი წამში"
        # "COVID-19", "F-22", "B5", "კოვიდ-19-თან" and "4K".
        yield r"(?<=[^\W\d_])[-–]?(\d+)(?!\w|[.,:/]\d|-\d)", self._named
        yield r"(?<=[^\W\d_])-?(\d+)(?=[^\W\d_])", self._named
        yield rf"{LOOSE}(\d+)\+(?!\w)", lambda m: f"{self._whole(int(m[1]))} პლუს"
        # A number and a slip of a unit or a house with a letter: "21ა", "4K/30".
        yield (
            rf"{LOOSE}({N})\s?[-–—]\s?({N})(?![\d]|[.,:/]\d|-\d)",
            self._pair_of,
        )
        yield (
            rf"(?:(?<![^\s(„\"«])([-−+±~≈<>]\s?))?{LOOSE}({N})(?!\d)",
            self._number,
        )
        yield r"\d+", lambda m: self._pair(m[0]) if len(m[0]) < 7 else self._groups(m[0])
        yield r"(?<=\s)°C?(?!\w)", lambda _: "გრადუსი"
        yield r"[%‰](?!\w)", lambda m: "პროცენტი" if m[0] == "%" else " პრომილე"
        yield r"(?<=\w)[²³]", lambda m: " კვადრატში" if m[0] == "²" else " კუბში"
        yield r"[₾](?!\w)", lambda _: "ლარი"
        yield (
            r"(?<=[\w₾$€])/(კგ|კვ\.მ|მ²|ლ|სთ)(?!\w)",
            lambda m: f" {PER[m[1]]}",
        )
        yield (
            r"(?<![\w./])(კგ|კმ|სმ|მმ|მლ|მგ|kWh|კვ\. ?(?:მ|კმ|სმ)|მ²|კმ²|მ³|გბ|მბ|კვტ|სთ|წთ|მლნ|მლრდ)(?![\w/²³]|\.\w)",
            lambda m: self._end(m.string, m.end(), "", UNITS.get(m[1]) or BIG[m[1]]),
        )

    def _number(self, m: re.Match[str]) -> Said:
        said = self._say(m[2], half=bool(HALVED.match(m.string, m.end())))
        said, end = self._end(m.string, m.end(), said)
        return self._signed(m, m[1], said), end

    def _pair_of(self, m: re.Match[str]) -> Said:
        if (
            value(m[1])[0] > value(m[2])[0]
            and re.search(r"\s", m[0][len(m[1]) : -len(m[2])]) is None
            and len(m[1]) > 2
            and not RUNS_DOWN.search(before(m))
        ):
            said, end = self._end(m.string, m.end(), self._say(m[2]))
            return f"{self._say(m[1])}, {said}", end
        said, end = self._end(m.string, m.end(), self._say(m[2]))
        kind = "ი" if said[-1] in "იაე" else ""
        return self._range(self._say(m[1]), said, kind), end

    def _named(self, m: re.Match[str]) -> Said:
        """A number that belongs to a name before it: "COVID-19-თან", "B14"."""
        ahead = before(m)
        if len(m[1]) > 5:
            return f" {self._groups(m[1])}"
        if re.search(rf"{G}{{3}}$", ahead) and not m[0].startswith("-") and len(m[1]) < 5:
            said, end = self._end(m.string, m.end(), self._pair(m[1]))
            return f" {said}", end
        tail = TAIL.match(m.string, m.end())
        if tail and tail["gap"]:
            said, end = self._end(m.string, m.end(), self._pair(m[1]))
            return f" {said}", end
        return f" {self._pair(m[1])}"

    def _share(self, part: int, whole: int) -> str:
        return "ნახევარი" if (part, whole) == (1, 2) else f"{self._whole(part)} {self._nth(whole)}დი"

    def _slash(self, m: re.Match[str]) -> Said:
        part, whole = int(m[1]), int(m[2])
        if (
            0 < part < whole <= 10
            and not re.search(r"(?:№|#|N|მუხლი|ნომერი|სართული|კლასი):? ?$", before(m))
            and not ADDRESS.search(before(m))
        ):
            return self._end(m.string, m.end(), self._share(part, whole))
        if 80 <= part <= 260 and 40 <= whole <= 150 and part > whole:
            return self._end(m.string, m.end(), f"{self._whole(part)} {decline(self._whole(whole), 'on')}")
        said, end = self._end(m.string, m.end(), self._pair(m[2]))
        return f"{self._pair(m[1])}, {said}", end
