"""Picks the form of a Ukrainian number by rules, in the place of the model.

For each number the rules look for two things. The noun after it tells the kind (count or ordinal), the gender and often
the case: "5 класів" counts, "5 клас" is the fifth. The word that governs it, mostly before it, tells the case where the
noun leaves it open: "до 5 класів" is "п'яти", "має 5 класів" is "п'ять". Each finding gives points to readings, and the
option with the best reading wins. choose.json has the word lists: which forms a noun has, and which words ask for which
case.

A reading is (kind, gender, case) in letters: "c" a count and "o" an ordinal; m, f, n and p (many); the cases n, g, d,
a, i and l from the nominative to the locative. A tag of a noun is a gender and a case:
"fg" is the genitive of a feminine.
"""

from __future__ import annotations

import json
import re
from bisect import bisect_left
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING:
    from mimvox_normalizer.language import Key, Language

Reading = tuple[str, str, str]


def words(text: str) -> set[str]:
    return set(text.split())


# "ПрізвищАварія", two lines of a page without a space, is two words.
LETTERS = r"(?:[^\W\d_](?!(?<=[а-яіїєґ])[А-ЯІЇЄҐ]))*[^\W\d_]"
TOKEN = re.compile(rf"{LETTERS}(?:['’ʼ-]{LETTERS})*|\d+|[^\w\s]|_|\n")
CASES = {"": "n", "genitive": "g", "dative": "d", "accusative": "a", "instrumental": "i", "locative": "l"}
GENDERS = {"": "m", "masculine": "m", "feminine": "f", "neuter": "n", "plural": "p"}
ALL = "mfnp"
MONTHS = words("січня лютого березня квітня травня червня липня серпня вересня жовтня листопада грудня")
MONTH = re.compile(
    r"(?:січ|лют|берез|квіт|трав|черв|лип|серп|верес|жовт|листопад|груд)(?:ень|ні|нь|ня|ий|ого|ому|і|а)?$"
)
# A season or a part of the year or the day before a year: "влітку 2014", "на початку 2015".
TIMES = words(
    "влітку взимку навесні восени початку кінці кінця наприкінці середині середини початок кінець весни осені"
)
YEARS = {"рік": "na", "року": "g", "році": "l", "роком": "i", "рокові": "d"}
MANY_YEARS = {"роки": "na", "років": "g", "роках": "l", "рокам": "d", "роками": "i"}
JOINS = {"і", "й", "та", "або", "чи", "а", ",", "-", "–", "—", "−", "/", "ні"}
WORDS_BETWEEN = {"і", "й", "та", "або", "чи"}
DASHES = set("-–—−")
QUOTES = set("«»\"“”„'’‘‛`*")
# Words that stand between the governing word and the number and change nothing.
SKIPPED = words(
    "приблизно майже лише тільки ще вже уже аж десь орієнтовно щонайменше щонайбільше мінімум максимум рівно всього"
    " усього загалом навіть саме не й також буквально принаймні практично фактично хоча б хоч відразу одразу трохи"
    " якихось якісь якийсь якусь особливо умовно ледь ледве разом мінус плюс цілих близько"
)
# Prepositions and other words that govern the number: the cases, the likeliest one first.
PREPOSITIONS = {
    "a": "через про понад крізь",
    "g": "до від для без після біля близько протягом впродовж упродовж крім окрім серед замість проти більше менше"
    " більш"
    " менш вище нижче старше молодше довше коротше раніше пізніше дорожче дешевше швидше вздовж уздовж навколо довкола"
    " поблизу неподалік стосовно відносно щодо внаслідок шляхом з-під із-за з-за ради заради поза осторонь всередині"
    " посеред напередодні кола далі глибше ближче з-поміж",
    "d": "завдяки всупереч к назустріч наперекір услід",
    "l": "при",
    "i": "між поміж",
    "ia": "над під перед поперед",
    "la": "у в о об",
    "al": "на по",
    "gi": "з із зі зо",
    "ai": "за",
}
# After these the number has the case of the sentence: "більше ніж 5".
NEUTRAL = {"ніж", "аніж", "чим", "як"}
CLOCK = words("ранку вечора ночі дня пополудні години годину годині годиною год утра вранці ввечері")
# The endings of adjectives with the readings they allow.
ENDINGS = (
    ("ими", "pi"), ("іми", "pi"), ("ього", "mg ng ma"), ("ого", "mg ng ma"), ("ьому", "md ml nd nl"),
    ("ому", "md ml nd nl"), ("ьої", "fg"), ("ої", "fg"), ("ьою", "fi"), ("ою", "fi"), ("ий", "mn ma"),
    ("ій", "fd fl mn ma"), ("им", "mi ni pd"), ("ім", "mi ni pd"), ("их", "pg pl"), ("іх", "pg pl"), ("а", "fn"),
    ("я", "fn"), ("у", "fa"), ("ю", "fa"), ("е", "nn na"), ("є", "nn na"), ("і", "pn pa"), ("ї", "pn pa"),
)  # fmt: skip
PRONOUNS = {
    word: tags.split()
    for tags, words in {
        "pn pa": "ці всі усі ті мої твої наші ваші свої їхні деякі кожні обидва обидві інші самі",
        "pg pl": "цих всіх усіх тих моїх твоїх наших ваших своїх їхніх деяких обох інших",
        "pd": "всім усім", "pi": "цими всіма усіма тими своїми нашими обома іншими", "pd mi ni": "цим тим своїм нашим",
        "mg ng ma": "цього того мого твого нашого вашого свого їхнього кожного",
        "mn ma": "цей той мій твій наш ваш свій кожен",
        "md ml nd nl": "цьому тому моєму твоєму нашому вашому своєму кожному", "fn": "ця моя твоя наша ваша своя кожна",
        "fa": "цю ту мою твою нашу вашу свою кожну", "nn na": "це те моє твоє наше ваше своє кожне",
        "fg": "цієї тієї моєї твоєї нашої вашої своєї кожної", "fd fl": "цій тій моїй твоїй нашій вашій своїй кожній",
        "fi": "цією тією моєю твоєю нашою вашою своєю кожною",
    }.items()
    for word in words.split()
}  # fmt: skip
# What the lists of choose.json do not know, or not well enough. The forms of "фото" are all the same.
FIXED = {
    word: tags.split()
    for tags, words in {
        "mn ma pg": "раз чоловік грам кілограм", "pg": "разів осіб людей діб сімей програм реклам драм",
        "pn pa": "рази", "pg pn pa pl nn na":
        "фото відео авто інтерв'ю євро кафе депо таксі", "mg": "райху",
    }.items()
    for word in words.split()
}  # fmt: skip
# What a number only names, so that it stays a plain count: "розділ 5", "на каналі 24".
NUMBERED = re.compile(
    r"(?:розділ|глав|додат(?:ок|ка|ку)|таблиц|рисун|том|сторін|варіант|версі|квартир|будин|корпус|кабінет|аудитор|маршрут"
    r"|параграф|крок|урок|вправ|завдан|канал|блок|сектор|лот|код|індекс|палат|вагон|рейс|автобус|тролейбус|трамва|школ|ліце"
    r"|гімназі|формат|наказ|постанов|стать?т|пункт|підпункт|вулиц|проспект)\w{0,3}$"
)
NUMBER_WORD = re.compile(r"номер\w{0,3}$|№$|#$")
# "Частина третя", "статті двадцять шостої", "у пункті третьому": the number bends with its word.
BENDING = {
    "частина": "fn", "частини": "fg", "частині": "fl", "частину": "fa", "частиною": "fi", "статті": "fg",
    "статтю": "fa", "статей": "fg", "статтях": "fl",
    "статтею": "fi", "пункту": "mg", "пункті": "ml", "пунктом": "mi",
}  # fmt: skip
# Nouns whose numbers are ordinals even before the plural: "на 5 і 6 поверхах", "учні 9-11 класів".
ORDERED = re.compile(
    r"(?:поверх|клас|курс|тур|столітт|етап|квартал|розряд|дивізіон|ступен|скликан|сесі|сезон|раунд|розділ|стаді|ряд|тип|взвод|ранг|рок|рік)"
    r"(?:и|і|ів|ї|ей|ам|ям|ами|ями|ах|ях|ь|й)?$"
)
# Parts of words that grew together with the number: "10 сантиметрову" is "десятисантиметрову".
COMPOUND = re.compile(
    r"(?:річн|місячн|тижнев|денн|годинн|хвилинн|метров|сантиметров|міліметров|кілометров|літров|градусн|відсотков|процентн"
    r"|поверхов|кімнатн|місн|тонн|томн|мільйонн|тисячн)(?:ий|а|е|і|ого|ої|ому|ій|им|ою|у|их|ими)$"
)
LIVING = re.compile(
    r"(?:(?<!будин)(?<!рах)(?:ників|чів|телів|(?:і|и)стів|(?<!міся)ців|нерів|церів|кторів|вторів)|людей|дітей|осіб|жінок|дівчат)$"
)
AGED = re.compile(
    LIVING.pattern
    + r"|^(?:хлопчик|хлопець|син|сина|дівчинка|дівчинку|дочка|дочку|чоловік|жінка|жінку|дитина|дитину|дитини)$"
)
# "В 5 днів", "у 3 рази" measure a time.
LASTING = re.compile(
    r"(?:раз|рази|разів|дні|днів|тижні|тижнів|місяці|місяців|хвилини|хвилин|годин|роки|років|етапи|етапів|тури|шари)$"
)
# "Стала 4 у світі" is "четвертою".
BECOME = re.compile(r"(?:ста(?:в|ла|ло|не|ти|вши)|бу(?:в|ла|ло|де|ти)|фінішува\w+|фінішу\w+|опини\w+)$")
# No noun of the number: function words, and verbs by their endings.
STOPS = words(
    "і й та або чи а але що як у в на з із зі зо до від для за по про при над під перед між через без після біля"
    " близько"
    " протягом впродовж упродовж крім окрім серед не ні це то є був була було були буде будуть ще вже уже тільки лише"
    " майже понад якщо коли де який яка яке які щоб бо він вона воно вони ми ви я ти його її їх йому їй їм нас вас нам"
    " вам більше менше тому так також теж раніше пізніше вище нижче разом загалом можна треба потрібно слід о об окремо"
    " проти згідно відповідно щодо замість всього усього вздовж поруч поряд тоді там тут сьогодні вчора завтра тобто"
    " тепер потім навіть саме дуже підряд поспіль тому назад кожен себе собі все весь вся"
)
VERB = re.compile(
    r"(?:ся|сь|[ауюяиіїо]ли|[ауюяиії]ла|[ауюяиії]ло|[ауюяи]в|[аяуюиії]ти|[уюая]ть|[иї]ть|[аяує]є|уємо|аємо|имо)$"
)
# The short forms that the rules help with, with the gender of their word.
SHORTS = {"місто": "n", "область": "f", "вулиця": "f", "село": "n", "район": "m", "проспект": "m", "професор": "m"}
PLACE_ADJECTIVE = re.compile(r"(?:с|ц|з)ьк(?:а|ої|ій|у|ою|ий|ого|ому|им)$")
# "Приїхав у м. Київ" says where to, "живе у м. Київ" where.
MOTION = re.compile(
    r"(?:при|пере|по|за|ви|до|в|у|від|про|роз)?(?:ї(?:ха|зд|ду|де)|їжджа|прибу|везл|везт|правил|прямува|помча|верну|верта"
    r"|йшо|йшл|йти|трапи)"
)
ABOUT = {"майже", "понад", "більш", "більше", "менше", "близько", "ніж"}
# "З яких 457 мільйонів", "у нього 25": the preposition ends at the pronoun.
RELATIVE = words(
    "яких якому якій яким якими яку якої якого них нього неї ним нею ними нему ній нас вас мене тебе себе ньому"
)
# "Площею 7 гектарів": the measure stays in the nominative.
MEASURES = words(
    "площею кількістю ціною вартістю вагою довжиною висотою шириною глибиною розміром потужністю швидкістю віком"
    " тривалістю масою"
)
# After these "з" asks for the instrumental: "порівняно з 5".
TOGETHER = re.compile(
    r"порівнян|разом|змішат|змішу|співпрац|поєдна|зустрі[чвл]|познайом|конкур|бореть|бороти|збіга|поруч|паралельн|одночасн"
)
RULERS = {
    name: gender
    for gender, names in {
        "f": "єлизавета катерина марія анна маргарита вікторія ізабелла софія олена",
        "m": "микола олександр петро павло іван василь людовик генріх карл фрідріх вільгельм георг"
        " едуард філіп філіпп рамзес"
        " бенедикт венедикт пій климент лев іоанн йосип фердинанд сигізмунд казимир владислав болеслав ярослав"
        " святослав володимир"
        " юрій данило лев андрій михайло федір дарій птолемей клавдій мехмед селім абдул річард яків роберт альфонс"
        " хуан"
        " карло віктор наполеон оттон конрад густав християн олаф гаральд урбан інокентій григорій сикст юлій франциск",
    }.items()
    for name in names.split()
}  # fmt: skip
EVERY = [(kind, gender, case) for kind in "co" for gender in ALL for case in "ngdail"]
CONSONANTS = set("бвгґджзйклмнпрстфхцчшщь")
SURE, GUESS = 0.97, 0.6


class Token(NamedTuple):
    text: str
    start: int
    end: int
    # "w" a word, "A" a word in capitals, "#" a number, "." a sign.
    kind: str


def tidy(word: str) -> str:
    return word.lower().replace("’", "'").replace("ʼ", "'")


def kind_of(word: str) -> str:
    if word.isdigit():
        return "#"
    if not word[0].isalpha():
        return "."
    return "A" if len(word) > 1 and word.isupper() else "w"


def last_part(number: int) -> int:
    """How the number treats its noun: 1 as "21 рік", 2 as "22 роки", 5 as "25 років"."""
    if number % 10 == 1 and number % 100 != 11:
        return 1
    return 2 if number % 10 in {2, 3, 4} and number % 100 not in {12, 13, 14} else 5


class Place:
    """One number and the words around it, as the rules see them."""

    def __init__(self, key: Key, tokens: list[Token], first: int, after: int) -> None:
        self.number, self.decimals, self.unit, ending = key
        # A full stop after the digits ends the sentence.
        self.ending = ending.strip(".")
        self.tokens, self.first, self.after = tokens, first, after
        self.points: dict[Reading, float] = {}
        self.sure = True

    def token(self, at: int) -> Token | None:
        """The token that stands `at` places after the number (1, 2, ...) or before it (-1, -2, ...)."""
        index = self.after + at - 1 if at > 0 else self.first + at
        return self.tokens[index] if 0 <= index < len(self.tokens) else None

    def word(self, at: int) -> str:
        token = self.token(at)
        return token.text if token else ""

    def add(self, kinds: str, genders: str, cases: str, points: float) -> None:
        for kind in kinds:
            for gender in genders:
                for case in cases:
                    reading = (kind, gender, case)
                    self.points[reading] = self.points.get(reading, 0.0) + points


class Chooser:
    def __init__(self, language: Language) -> None:
        self.language = language
        data = json.loads(Path(__file__).with_suffix(".json").read_text("utf-8"))
        self.nouns = {word: tags.split() for tags, words in data["nouns"].items() for word in words.split()}
        for word, tags in self.nouns.items():
            # The genitive of a feminine noun is its plural too: "другої групи" and "дві групи"; so is "століття".
            if word.endswith(("ття", "ння")):
                self.nouns[word] = ["nn", "na", "mg", "pn", "pa"]
            elif "fg" in tags and word[-1] in "иії" and "pn" not in tags:
                self.nouns[word] = [*tags, "pn", "pa"]
            if "fg" in tags and word[-1] in "ії" and "fl" not in tags:
                # "Позиції", "області": one spelling for three cases.
                self.nouns[word] = [*self.nouns[word], "fd", "fl"]
        self.endings = self._by_ending()
        self.nouns |= FIXED
        self.adjectives = {*data["adjectives"].split()}
        self.ordinal = {part: {*data[f"ordinal_{part}"].split()} for part in (1, 2, 5)}
        self.governs = {word: cases for cases, words in data["governs"].items() for word in words.split()}
        self.prepositions = {word: cases for cases, words in PREPOSITIONS.items() for word in words.split()}
        self.tables = {
            name: ("o" if ordinal else "c", GENDERS[gender], CASES[case], living)
            for name, (ordinal, gender, case, living) in language.tables.items()
        }
        self.numerals = self._numerals()
        self.readings = lru_cache(20_000)(self._readings)

    def _numerals(self) -> dict[str, set[Reading]]:
        """The numbers that people write as one word, "третій" and "трьома", with their readings."""
        out: dict[str, set[Reading]] = {}
        for number in (*range(1, 21), *range(30, 100, 10), *range(100, 1000, 100)):
            for name, (kind, gender, case, living) in self.tables.items():
                said = self.language.say(name, number)
                if said and not living and " " not in said:
                    out.setdefault(said, set()).add((kind, gender, case))
        out["однієї"] = out["одної"]
        return out

    def pick(self, text: str, places: list[tuple[int, int, Key]]) -> list[list[tuple[str, float]]]:
        """For each place (start, end, key) its options with their shares, the best one first."""
        tokens = [Token(tidy(m[0]), m.start(), m.end(), kind_of(m[0])) for m in TOKEN.finditer(text)]
        starts = [token.start for token in tokens]
        out = []
        for start, end, key in places:
            first, after = bisect_left(starts, start), bisect_left(starts, end)
            if key[0] == "w":
                out.append(self._word(Place((0, "", "", ""), tokens, first, after), key))
                continue
            place = Place(key, tokens, first, after)
            self._judge(place)
            out.append(self._options(place, key))
        return out

    # The words of the text.

    def _tags(self, token: Token) -> list[str]:
        """The tags of a noun, from the list or by its ending."""
        word = token.text
        if token.kind == "A" and len(word) < 5:
            return []
        if word in self.nouns:
            return self.nouns[word]
        if "-" in word and (tags := self.nouns.get(word.split("-")[0])):
            # "Пакетиків-саше".
            return tags
        if (
            token.kind != "w"
            or len(word) < 3
            or word.endswith("о")
            or word in STOPS
            or VERB.search(word)
            or not "а" <= word[0] <= "ґ"
        ):
            return []
        if word[-1] in CONSONANTS and not word.endswith(("ів", "їв", "ей", "ам", "ям", "ом", "ем", "єм", "ах", "ях")):
            return ["mn", "ma", "pg"]
        for letters in (5, 4, 3, 2, 1):
            if len(word) > letters and (tags := self.endings.get(word[-letters:])):
                return tags
        return ["mn", "ma", "pg"]

    def _by_ending(self) -> dict[str, list[str]]:
        """The tags that most nouns of the list with an ending have, for the nouns that are not there."""
        counts: dict[str, dict[str, int]] = {}
        for word, tags in self.nouns.items():
            for letters in range(1, min(6, len(word))):
                count = counts.setdefault(word[-letters:], {})
                count[""] = count.get("", 0) + 1
                for tag in tags:
                    count[tag] = count.get(tag, 0) + 1
        out = {}
        for ending, count in counts.items():
            many = count.pop("")
            if many >= 4 or len(ending) == 1:
                out[ending] = [tag for tag, times in count.items() if times >= 0.35 * many]
        return out

    def _adjective(self, word: str) -> list[str]:
        if word in PRONOUNS:
            return PRONOUNS[word]
        if word in STOPS or word in SKIPPED:
            return []
        for ending, tags in ENDINGS:
            if word.endswith(ending) and len(word) > len(ending) + 1:
                stem = word[: -len(ending)]
                clear = len(ending) > 1 and ending not in {"ою", "ій", "им", "ім"} and len(stem) > 2
                clear = clear or (
                    ending in {"ій", "им"} and stem.endswith(("н", "ськ", "зьк", "цьк", "ов", "ев", "ив"))
                )
                if clear or stem in self.adjectives or re.search(r"(?:ськ|цьк|зьк|ичн|ічн|альн|ован|ивн)$", stem):
                    return tags.split()
                return []
        return []

    def _noun(self, tokens: list[Token], at: int) -> tuple[list[str], str]:
        """The tags of the noun that starts at `at`, with adjectives before it, and the noun itself."""
        agreed: list[str] = []
        head = ""
        if self._letter(tokens, at):
            # "У 3-А класі".
            at += 2
        for index in range(at, min(at + 7, len(tokens))):
            token = tokens[index]
            word = token.text
            following = tokens[index + 1].text if index + 1 < len(tokens) else ""
            if word in QUOTES:
                continue
            if word in {",", "-", "–", *WORDS_BETWEEN}:
                if agreed and self._adjective(following):
                    continue
                break
            if (
                token.kind == "w"
                and word.endswith("о")
                and word not in self.nouns
                and word not in STOPS
                and self._adjective(following)
            ):
                # "П'ять ідейно пов'язаних композицій".
                continue
            if token.kind in ".#" or (word in STOPS and word not in PRONOUNS):
                break
            if token.kind == "A" and len(word) < 5:
                # "ДТП" and "ЗМІ" bend to nothing.
                break
            noun, adjective = self.nouns.get(word), self._adjective(word)
            if adjective and not noun and (word not in PRONOUNS or following[:1].isalpha()):
                both = [tag for tag in agreed if tag in adjective]
                if agreed and not both and "pg" in agreed and "fi" in adjective:
                    # "9 нагороджених золотою медаллю": the second one belongs to another noun.
                    return agreed, ""
                agreed, head = both or adjective, head or word
                continue
            if word in PRONOUNS and not noun:
                break
            tags = noun or self._tags(token)
            if not tags:
                break
            both = [tag for tag in tags if tag in agreed]
            if agreed and not both:
                if any(tag[0] != "p" for tag in agreed):
                    # "По 1 чайній ложки": the adjective next to the number is right more often.
                    both = agreed
                elif "pn" in tags:
                    # "Дві великих групи".
                    both = [tag for tag in tags if tag[0] == "p"]
                else:
                    return agreed, ""
            if "fg" in tags and "pn" in tags:
                # The gender of the noun stays known: "дві основні групи".
                return [*(both or tags), "f"], word
            return both or tags, word
        return agreed, ""

    @staticmethod
    def _letter(tokens: list[Token], at: int) -> bool:
        """The letter of a school class right after its number: "3-А"."""
        if at + 1 >= len(tokens) or tokens[at].text not in DASHES:
            return False
        letter = tokens[at + 1]
        return letter.kind == "w" and len(letter.text) == 1 and tokens[at].end == letter.start

    def _next_number(self, place: Place) -> int:
        """Where the words after the last number of "5, 6 і 7 класи" start, 0 where no other number follows."""
        tokens, at, found = place.tokens, place.after, 0
        spans = {"по", "до", "на"} if place.word(-1) in {"з", "із", "зі", "від"} else {"до"}
        for _ in range(8):
            step = at
            while (
                step < len(tokens)
                and step < at + 3
                and tokens[step].text in JOINS | spans | ({"від", "з"} if step > at else set())
            ):
                step += 1
            if step == at or step >= len(tokens) or tokens[step].kind != "#":
                break
            at = step + 1
            # The ending of "7-й".
            dashed = at + 1 < len(tokens) and tokens[at].text in DASHES and tokens[at].end == tokens[at + 1].start
            if dashed and tokens[at + 1].kind == "w" and len(tokens[at + 1].text) <= 3:
                at += 2
            found = at
        return found

    def _chain(self, place: Place, words: set[str]) -> str:
        """The word of `words` right after the number, or after the numbers that go on from it."""
        if place.word(1) in words:
            return place.word(1)
        at = self._next_number(place)
        return place.tokens[at].text if 0 < at < len(place.tokens) and place.tokens[at].text in words else ""

    def _governor(self, place: Place) -> str:
        """The cases that the words before the number ask for, the likeliest first; "" where none does."""
        for back in range(1, 12):
            token = place.token(-back)
            if not token:
                break
            word = token.text
            further = place.token(-back - 1)
            if token.kind == ".":
                # A dash between spaces parts two thoughts: "для одного - 8 років".
                apart = word in DASHES and further and further.end < token.start
                if word in QUOTES or (
                    word in {",", "/", ":", "."} | DASHES and not apart and further and further.kind == "#"
                ):
                    continue
                break
            if token.kind == "#" or (word in self.numerals and further and back > 1):
                continue
            if word in RELATIVE or word in MEASURES:
                break
            if word in NEUTRAL:
                # "Протягом більш як 4 місяців", but "більш як сто тисяч".
                if (
                    further
                    and further.text in {"більш", "більше", "менш", "менше", "не"}
                    and place.word(-back - 2) in self.prepositions
                ):
                    return self.prepositions[place.word(-back - 2)]
                return ""
            if word == "вистачає" and place.word(-back - 1) == "не":
                return "g"
            if self.prepositions.get(word) == "gi" and any(
                TOGETHER.match(place.word(-back - more)) for more in (1, 2, 3)
            ):
                return "ig"
            if word in self.prepositions:
                if word in SKIPPED and further and further.text in self.prepositions:
                    continue
                return self.prepositions[word]
            if word in self.governs:
                return self.governs[word]
            if word in SKIPPED or (
                word in WORDS_BETWEEN and further and (further.kind == "#" or further.text in self.numerals)
            ):
                continue
            adjective = self._adjective(word)
            if adjective and word not in self.nouns:
                many = "".join(tag[1] for tag in adjective if tag[0] == "p")
                if (
                    many
                    and last_part(place.number) != 1
                    and (word in PRONOUNS or ("mi" not in adjective and (back == 1 or many != "i")))
                ):
                    return many
                continue
            if word.endswith(("ння", "ття")) or (word in self.nouns and "pi" in self.nouns[word]):
                # "Створення 5 центрів", "переговори з представниками 5 країн".
                return "g"
            break
        return ""

    # What the words say about the number.

    def _judge(self, place: Place) -> None:
        if place.unit:
            self._unit(place)
        elif place.ending == "§":
            place.add("c", "m", "n", 1.0)
        elif self._chain(place, MONTHS):
            self._day(place)
        elif place.decimals:
            # A fraction has the case of its governor and nothing else of its noun.
            governed = self._governor(place)
            self._govern(place, "al" if governed == "la" else governed)
        elif not (self._named(place) or self._clock(place) or self._year(place)):
            self._counted(place)
        if place.number and place.number % 1000 == 0 and place.number != 2000:
            # Nobody numbers with a round thousand.
            place.add("o", ALL, "ngdail", -2.0)

    def _named(self, place: Place) -> bool:
        """Read "номер 5", "сім'я" written as "7'я", and "10 сантиметрову", which is one word."""
        before, after, token = place.word(-1), place.word(1), place.token(1)
        first, joint, name = place.token(0), place.token(-1), place.token(-2)
        if joint and name and first and joint.end == first.start and joint.start == name.end and not place.ending:
            minutes = before == ":" and name.kind == "#" and place.number < 60 and place.word(1) != ":"
            if minutes or (before in DASHES and (name.kind == "A" or (name.kind == "w" and place.number < 1000))):
                # The minutes of "17:54", and "COVID-19".
                place.add("c", "f" if minutes else "m", "n", 3.0)
                return True
        if NUMBER_WORD.match(before) and not place.ending:
            place.add("c", "m", "n", 3.0)
            return True
        if (
            place.number == 7
            and token
            and token.kind == "."
            and after in QUOTES
            and place.word(2) in {"я", "ї", "ю", "єю", "ям"}
        ):
            place.add("c", "m", "n", 3.0)
            return True
        if not place.ending and (bent := self._bent(place)):
            place.add("o", *bent, 3.0)
            return True
        if COMPOUND.match(after) and after not in self.nouns and not place.ending and place.number > 4:
            place.add("c", "m", "g", 3.0)
            return True
        if (
            place.number == 3
            and place.ending == "х"
            and after in {"осіб", "сторін", "країн"}
            and before not in {"до", "близько"}
        ):
            # "Дані 3-х осіб" are of somebody else, not of three people.
            place.add("o", "p", "g", 3.0)
            return True
        return False

    def _bent(self, place: Place) -> str:
        """The gender and the case that "статті" gives to its number, or to the numbers listed after it."""
        tags, head = self._noun(place.tokens, place.after)
        if head in self.nouns and "pg" in tags:
            return ""
        for back in range(1, 12):
            word = place.word(-back)
            if word in BENDING:
                return BENDING[word]
            if not (word.isdigit() or word in JOINS):
                break
        return ""

    def _day(self, place: Place) -> None:
        """Read "5 травня": it is the fifth, neuter; mostly "п'ятого", and after some prepositions "п'яте"."""
        cases = "g"
        for back in range(1, 7):
            word = place.word(-back)
            if word in {"на", "за", "по", "про", "через", "понад"}:
                cases = "na"
            elif word in {"перед", "між", "над"}:
                cases = "i"
            elif word in {"сьогодні", "завтра"} and back == 1 and place.word(2) in {".", "!", "?", ""}:
                cases = "n"
            elif word.isdigit() or word in JOINS or word in MONTHS:
                continue
            break
        if ("n", "n") in {(*tag,) for tag in self._adjective(place.word(-1))} and place.word(
            -1
        ) not in self.nouns | PRONOUNS.keys():
            # "Символічне 7 листопада".
            cases = "n"
        place.add("o", "n", cases, 2.0)
        place.add("o", "n", "g", 0.5)

    def _clock(self, place: Place) -> bool:
        """Read "о 5:30", "о 7 ранку" and "до 18 години" are hours, ordinals of the feminine."""
        after, following, before = place.word(1), place.word(2), place.word(-1)
        at, tokens = place.after, place.tokens
        if place.ending and before in {"о", "об"} and (after in CLOCK or not self._noun(tokens, at)[0]):
            place.add("o", "f", "l", 2.0)
            return True
        if place.number > 24 or after in YEARS or place.ending:
            return False
        if after in {"години", "годині", "годину", "годиною"} and following in {"ранку", "вечора", "ночі", "дня"}:
            place.add("o", "f", {"години": "g", "годині": "l", "годину": "a", "годиною": "i"}[after], 3.0)
            return True
        timed = after in {":", "."} and re.fullmatch(r"\d\d", following) and tokens[at].end == tokens[at + 1].start
        named = after in {"ранку", "вечора", "пополудні", "утра"} or (
            after in {"дня", "ночі"} and before in {"о", "об", "до", "з", "після", "близько"}
        )
        if not (timed or named or before in {"о", "об"}):
            return False
        if before in {"о", "об"} and not (timed or named) and after not in CLOCK and self._noun(tokens, at)[0]:
            return False
        case = "l" if before in {"о", "об"} else self._governor(place)[:1] or "n"
        place.add("o", "f", case, 2.0)
        return True

    def _year(self, place: Place) -> bool:
        number = place.number
        if not 1000 <= number <= 2100 or place.ending or (number % 1000 == 0 and number != 2000):
            return False
        if any(token.text == "тис" for token in place.tokens[place.first : place.after]):
            return False
        word = self._chain(place, YEARS.keys() | MANY_YEARS.keys())
        if (
            word in YEARS
            or (word and number >= 1700 and word != "років")
            or (word and number > 1900 and number != 2000)
        ):
            before = place.word(-1)
            first = word != place.word(1) and place.word(1) in {"по", "до", "на"} and before in {"з", "із", "зі", "від"}
            place.add("o", "m", "g" if first else (YEARS | MANY_YEARS)[word], 2.0)
            return True
        if word or number < 1500:
            return False
        before = place.word(-1)
        tags = self._tags(place.token(1)) if place.token(1) else []
        compared = place.word(-2) in {"порівняно", "порівнянні"}
        if "pg" in tags and not {"mn", "fg"} & {*tags} and before not in {"у", "в"} and not compared:
            # "2014 учнів" are counted.
            return False
        if place.number > 2035 and before not in {"у", "в", "до"} and tags:
            return False
        if number % 100 == 0 and before in ABOUT:
            return False
        if number == 2000 and before not in self.prepositions and not MONTH.match(before) and before not in TIMES:
            return False
        case, place.sure = ("i", True) if compared else self._year_case(place)
        place.add("o", "m", case, 2.0)
        return True

    def _year_case(self, place: Place) -> tuple[str, bool]:
        """The case of a year without its noun: "у 2014", "з 1998 по 2005", "травень 2015", "(1999)"."""
        for back in range(1, 9):
            word = place.word(-back)
            if word in {"у", "в", "о", "об"}:
                return "l", True
            if word in {"на", "за", "по", "під", "про", "через"}:
                return "a", True
            if word in self.prepositions:
                return self.prepositions[word][0], True
            if MONTH.match(word) or word in TIMES:
                return "g", True
            if back == 1 and word in {"рік", "(", "[", ",", "", ":", "|"}:
                return "n", False
            if not (word.isdigit() or word in JOINS):
                break
        return "g", False

    def _counted(self, place: Place) -> None:
        """A number that counts or orders the noun after it, or that has none."""
        before = place.word(-1)
        tags, head = self._noun(place.tokens, place.after)
        shared = False
        if not tags and (follower := self._next_number(place)):
            tags, head = self._noun(place.tokens, follower)
            shared = any(tag[0] == "p" for tag in tags)
        listed = self._listed(place)
        governed = self._governor(place)
        if not governed and not listed and head not in self.nouns:
            # Neither the noun nor a word before the number is known.
            place.sure = False
        if tags:
            if shared and not ORDERED.match(head):
                # "Три або п'ять хвилин": the noun goes with the last number, and tells nothing about the case.
                place.add("c", "f" if "fg" in tags else "mn", "ngdail", 1.0)
                place.add("o", "mfn", "ng", 0.1)
            else:
                self._agree(place, tags, head, governed)
            self._before(place, tags)
            if before == "не" and place.number == 1:
                # "Не 1 рік" is more than one.
                place.add("c", ALL, "ngdail", 0.6)
            if not governed and before in self.nouns and head in self.ordinal[2] and "mn" not in self.nouns[before]:
                # "Інваліди війни 3 групи", "команда 2 ліги".
                place.add("o", "mfn", "g", 0.5)
            known = before in self.nouns or before in TIMES or place.word(-2) in self.prepositions
            if not governed and head.endswith(("ття", "ння")) and VERB.search(before) and before not in self.nouns:
                # "Провела 2 тренування".
                place.add("c", "mn", "na", 0.5)
            elif not governed and known and head.endswith(("ття", "ння", "ло", "це")):
                # "Початок XX століття", "володар 1 місця".
                place.add("o", "mn", "g", 0.7)
            if governed == "la" and (LASTING.match(head) or before == "раз"):
                governed = "al"
            if governed == "la" and LIVING.search(head):
                # "Виграв у 6 суперників".
                governed = "gl"
            self._govern(place, governed, agreed=True)
        elif place.word(1) == "+":
            place.add("c", "m", "n", 1.0)
        elif not listed:
            self._alone(place, governed)

    def _listed(self, place: Place) -> bool:
        """Read "на другому, 3 та п'ятому",
        "двох, 4 або 6": a number written as a word has the form of its neighbours.
        """
        found: set[Reading] = set()
        for side in (-1, 1):
            at = side
            for _ in range(4):
                # "На 1-му, 3 та 5": the numbers between have the same form.
                spans = {"до", "по"} if side < 0 and self._ended(place, at + side) else set()
                if place.word(at) not in JOINS | spans:
                    break
                at += side * (2 if place.word(at + side) in JOINS else 1)
                if (found := self.numerals.get(place.word(at)) or self._ended(place, at)) or not place.word(
                    at
                ).isdigit():
                    break
                at += side
            if found:
                break
            if side > 0 and place.word(1) in WORDS_BETWEEN and re.match(r"(?:наступн|останн|попередн)", place.word(2)):
                found = {("o", tag[0], tag[1]) for tag in self._adjective(place.word(2))}
        if not found and place.word(1) in DASHES | {"("}:
            # "Перша – соціальна, 2 – особиста".
            for back in range(2, 60):
                word = place.word(-back)
                if not word:
                    break
                if word in self.numerals and place.word(-back + 1) in DASHES:
                    found = {reading for reading in self.numerals[word] if reading[0] == "o"}
                    break
        for kind, gender, case in found:
            place.add(kind, gender if kind == "o" else ALL, case, 2.4)
        return bool(found)

    def _ended(self, place: Place, at: int) -> set[Reading]:
        """The readings of a number with an ending, "3-му", `at` places from this one."""
        first = at - 2 if at < 0 else at
        number, dash, ending = place.token(first), place.word(first + 1), place.word(first + 2)
        if not number or number.kind != "#" or dash not in DASHES or len(ending) > 3 or len(number.text) > 3:
            return set()
        options = self.language.options(int(number.text), "", "", ending)
        return {self.tables[name][:3] for tables in options.values() for name in tables if not self.tables[name][3]}

    def _before(self, place: Place, tags: list[str]) -> None:
        """Read "свою 5 консоль": the word before the number agrees with it."""
        for tag in self._adjective(place.word(-1)) if place.word(-1) not in self.nouns else ():
            if tag[0] != "p" and (tag in tags or not tags):
                place.add("o", tag[0], tag[1], 0.8)
                if last_part(place.number) == 1:
                    place.add("c", tag[0], tag[1], 0.8)

    def _agree(self, place: Place, tags: list[str], head: str, governed: str) -> None:
        """Points for the readings that go with the noun."""
        number = place.number
        part = last_part(number)
        listed = head in self.ordinal[part] and number < 100
        listed = listed and not head.endswith(("ння", "ття"))
        many = {tag[1] for tag in tags if tag[0] == "p"}
        # "Дві": the plural has the spelling of the genitive.
        genders = "f" if "fg" in tags or "f" in tags else "mn"
        tags = [tag for tag in tags if len(tag) == 2]
        chained = bool(self._next_number(place)) or (place.word(-1) in JOINS and place.word(-2).isdigit())
        if many and ORDERED.match(head) and chained and not head.startswith("рок"):
            if head == "класів" and (place.word(1) in DASHES or place.word(-1) in DASHES):
                # "Учні 5-7 класів" are "п'ятих-сьомих".
                place.add("o", "p", "".join(many - {"a"} or many), 2.0)
            place.add("o", genders, "".join(many), 1.6)
        if place.word(-1) == "по":
            # "По 1 кілометру" has the old ending of the locative.
            place.add("co", ALL, "g", -1.0)
            tags = [*tags, "md"] if part == 1 and "mg" in tags and head[-1] in "ую" else tags
        if head == "рік" and 20 < number < 100:
            # "Йому 21 рік".
            place.add("c", "m", "na", 1.0)
        if head == "років" and AGED.search(place.word(-1)):
            # "Дівчата 12 років".
            place.add("c", ALL, "g", 1.0)
        if part == 1 and not any(tag[0] != "p" for tag in tags):
            self._alone(place, governed)
            return
        for gender, case in tags:
            if gender != "p":
                own = "mn" if gender in "mn" and case in "gdil" else gender
                if part == 1:
                    listed = listed or bool(ORDERED.match(head))
                    place.add("c", own, case, 1.0 if listed else 1.3)
                    place.add("o", own, case, 1.3 if listed else 1.0)
                    if case == "g":
                        place.add("c", own, case, 0.4)
                else:
                    place.add("o", own, case, 1.4 if not many else 1.1 if listed else 0.8)
                    if (
                        part == 2
                        and case == "g"
                        and own != "f"
                        and not many
                        and not ORDERED.match(head)
                        and place.word(-1) not in self.nouns
                        and place.word(-2) not in self.prepositions
                        and place.word(1) == head
                    ):
                        # "Два періоду": a slip that is common after two, three and four.
                        place.add("c", "mn", "na", 1.4)
            elif part == 1:
                continue
            elif case == "g":
                place.add("c", ALL, "g", 1.2)
                if part == 5 or (number >= 1000 and number % 1000 == 0):
                    place.add("c", "mfn", "na", 1.2)
                elif not head:
                    # "Два поранених": an adjective alone, or before a noun that the lists do not know.
                    place.add("c", "mn", "n", 1.2)
            elif case in "na":
                if "pg" in tags and case == "a" and "pn" not in tags:
                    continue
                if part == 2:
                    place.add("c", genders, case, 1.2)
                place.add("o", "p", case, 0.9 if part == 5 and number % 10 == 0 else 0.2)
            else:
                place.add("c", ALL, case, 1.3)
                place.add("o", "p", case, 0.2)

    def _govern(self, place: Place, governed: str, *, agreed: bool = False) -> None:
        """Points for the cases that the governing word asks for; `agreed`: only where the noun allows them."""
        open_to = [reading for reading, points in place.points.items() if points > 0.15] if agreed else EVERY
        if governed == "al" and place.number == 1 and place.word(-1) == "по":
            # "По одній таблетці", but "по дві таблетки".
            governed = "dla"
        points = {"n": 0.6, "a": 0.6, "g": 0.1} if not governed else {}
        for rank, case in enumerate(governed):
            points[case] = 1.0 - 0.15 * rank
            if case == "a":
                points["n"] = 0.8 - 0.15 * rank
        for kind, gender, case in open_to:
            more = 0.5 if not governed and case == "g" and kind == "o" else points.get(case, 0.0)
            place.add(kind, gender, case, more)

    def _alone(self, place: Place, governed: str) -> None:
        """A number without a noun: "від 3 до 7", "розділ 5", "на 2-му"."""
        before, after = place.word(-1), place.word(1)
        kind = "o" if place.ending else "c"
        if not place.ending:
            if NUMBERED.match(before):
                place.add("c", "m", "n", 2.0)
                return
            if re.match(r"груп(?:а|и|і|у|ою)$", before) or (
                before == "років" and not self._tags(place.token(1) or Token("", 0, 0, "."))
            ):
                # "Група двадцяти", "жінка років тридцяти".
                governed = "g"
            if place.number % 10 == 0 and 10 <= place.number < 100 and before in TIMES:
                # "На початку 60": the sixties.
                place.add("o", "p", "g", 2.0)
                return
            if BECOME.match(before) and after in {"у", "в", "за", "на", "серед"} and place.number < 100:
                place.add("o", "f" if before.endswith(("ла", "лась", "лася")) else "m", "i", 2.0)
                return
            if place.number == 1 and place.word(-2) in {"один", "одна", "одне"} and before in self.prepositions:
                # "Одна від одної".
                gender = {"один": "m", "одна": "f", "одне": "n"}[place.word(-2)]
                place.add("c", gender, {"у": "l", "в": "l", "на": "a"}.get(before, governed[:1]), 2.0)
                return
            if place.number == 2 and before in {"на", "про", "за"} and governed:
                # "Подорож на двох", "поговоримо про двох".
                place.add("c", ALL, "g", 1.5)
                place.sure = False
        if place.ending == "o" and not governed and (ruler := self._ruler(before)):
            place.add("o", *ruler, 2.0)
            return
        if place.ending:
            self._before(place, [])
            if BECOME.match(before):
                # "Стала 9-ю".
                governed = "i"
            for rank, case in enumerate(governed or "na"):
                place.add("oc", ALL, case, 0.9 - 0.15 * rank)
        for rank, case in enumerate(governed or "n"):
            place.add(kind, "m", case, 1.0 - 0.15 * rank - 0.8 * bool(place.ending))
            place.add("co", ALL, case, 0.3 - 0.05 * rank)
            if case == "a":
                place.add(kind, "m", "n", 0.9 - 0.15 * rank)

    def _ruler(self, name: str) -> str:
        """The gender and the case of a name before its number: "Миколи II" is "другого"."""
        rulers = RULERS
        if name in rulers:
            return rulers[name] + "n"
        for ending, case, nominative in (
            ("и", "g", "а"), ("и", "g", "о"), ("і", "g", "я"), ("ії", "g", "ія"), ("ою", "i", "а"), ("ою", "i", "о"),
            ("єю", "i", "я"),
            ("у", "d", ""), ("ові", "d", ""), ("а", "g", ""), ("а", "g", "о"), ("ом", "i", ""), ("я", "g", "й"),
            ("єм", "i", "й"), ("ю", "d", "й"),
        ):  # fmt: skip
            if name.endswith(ending) and name[: -len(ending)] + nominative in rulers:
                return rulers[name[: -len(ending)] + nominative] + case
        return ""

    def _unit(self, place: Place) -> None:
        """A number with its unit: the noun is inside the option, so only the kind and the case are open."""
        unit, number = place.unit, place.number
        inside = {token.text for token in place.tokens[place.first : place.after]}
        governed = self._governor(place)
        year = (
            unit in {"duration-year", "duration-years"}
            and 1000 <= number <= 2100
            and not inside & {"тис", "тисяч", "тисячі"}
        )
        year = year and not (number % 100 == 0 and place.word(-1) in ABOUT)
        spans = (
            unit == "duration-century"
            and number < 11
            and place.word(-1) in {"протягом", "впродовж", "упродовж", "майже", "понад", "через", "близько"}
        )
        if year or (unit == "duration-century" and not spans):
            case, place.sure = self._year_case(place)
            place.add("o", "p" if unit == "duration-years" and number % 10 == 0 else "mn", case, 2.0)
            return
        if unit == "duration-quarter" and not any(tag[0] == "p" for tag in self._adjective(place.word(-1))):
            place.add(
                "o", "m", {"la": "l", "": "g" if place.word(-1) in self.nouns else "n"}.get(governed, governed[:1]), 2.0
            )
            return
        if place.ending:
            place.add("o", ALL, "ngdail", 1.0)
            self._before(place, [])
        place.add("c", ALL, "ngdail", 1.0)
        if governed == "la":
            # "В 5 см" and "в 3 рази" measure, "у 5 км від міста" says where.
            where = unit.startswith("length") and "від" in {place.word(at) for at in range(1, 5)}
            governed = "la" if where else "al"
        if not governed and number % 10 == 1 and unit in {"duration-minute", "duration-second", "duration-hour"}:
            # "Варіть ще одну хвилину".
            governed = "a"
            place.add("c", ALL, "a", 0.3)
        self._govern(place, "a" if place.word(-1) == "під" else governed)

    # What comes out.

    def _readings(self, key: Key) -> list[tuple[str, list[tuple[str, str, str, bool]]]]:
        """Each option of a place with its readings."""
        tables = self.language.options(*key)
        return [(said, [self.tables[name] for name in tables.get(said, ())]) for said in self.language.choices(key)]

    def _options(self, place: Place, key: Key) -> list[tuple[str, float]]:
        """The options by the points of their best reading."""
        scored = []
        for said, readings in self.readings(key):
            # "Одного" for a living thing is an accusative too; people and animals are found by their noun.
            points = (
                place.points.get((kind, gender, case), 0.0) - 0.3 * living for kind, gender, case, living in readings
            )
            scored.append((max(points, default=-9.0), said))
        scored.sort(key=lambda one: -one[0])
        sure = place.sure and (len(scored) < 2 or scored[0][0] - scored[1][0] >= 0.45)
        return self._shares([said for _, said in scored], SURE if sure else GUESS)

    @staticmethod
    def _shares(said: list[str], share: float) -> list[tuple[str, float]]:
        rest = (1 - share) / max(len(said) - 1, 1)
        return [(one, rest if at else share) for at, one in enumerate(said)]

    # Short forms.

    def _word(self, place: Place, key: Key) -> list[tuple[str, float]]:
        """The case of a short form such as "м." and "обл.", where the words around it tell it.

        The weights of cases.npz have a say in it too, so without a clue all its forms are equal here.
        """
        name, choices = key[1], self.language.choices(key)
        if name.startswith("#"):
            return self._offered(place, choices)
        forms = self.language.words[name]["forms"]
        gender = SHORTS.get(name)
        found = self._short_case(place, name, gender) if gender and len(forms) == 12 else None
        if not found:
            return [(said, 1.0) for said in choices]
        case, many = found
        best = forms["ngdail".index(case) + 6 * many]
        return self._shares([best, *(said for said in choices if said != best)], SURE)

    def _short_case(self, place: Place, name: str, gender: str) -> tuple[str, bool] | None:
        before = place.word(-1)
        tags = self._adjective(before) if before not in self.nouns or PLACE_ADJECTIVE.search(before) else []
        governed = self._governor(place)
        if tags:
            cases = "".join(tag[1] for tag in tags if tag[0] == gender)
            # "Запорізька і Харківська обл." are two.
            many = (
                place.word(-2) in {"та", "і", "й"}
                and bool(PLACE_ADJECTIVE.search(place.word(-3)))
                and bool({*self._adjective(place.word(-3))} & {*tags})
            )
            if not cases:
                many, cases = True, "".join(tag[1] for tag in tags if tag[0] == "p")
            fitting = [case for case in governed if case in cases]
            case = fitting[0] if fitting else "l" if "l" in cases and "g" not in cases else cases[:1]
            return (case, many) if case else None
        if before not in self.prepositions:
            return None
        if governed == "la":
            moves = any(MOTION.match(place.word(-back)) for back in range(2, 9))
            return "a" if moves else "l", False
        if governed == "al":
            return ("l", False) if name in {"вулиця", "проспект"} else None
        return governed[0], before == "між"

    def _offered(self, place: Place, choices: list[str]) -> list[tuple[str, float]]:
        """Forms that are given one by one: "105-мм гаубицю" and "1/8 фіналу"."""
        tags, _ = self._noun(place.tokens, place.after)
        governed = self._governor(place) or "na"
        scored = []
        for said in choices:
            first = said.split()[0]
            own = {gender + case for _, gender, case in self.numerals.get(first, ())}
            if not own:
                own = next(({*tags.split()} for ending, tags in ENDINGS if first.endswith(ending)), set())
            fits = 0.0 if first in self.numerals else 2.0 * bool(own & {*tags})
            case = max((1.0 - 0.15 * governed.index(tag[1]) for tag in own if tag[1] in governed), default=0.0)
            scored.append((fits + case, said))
        scored.sort(key=lambda one: -one[0])
        return self._shares([said for _, said in scored], GUESS)
