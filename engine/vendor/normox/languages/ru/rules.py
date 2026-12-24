"""Russian: "Battlefront II" may be "два" as well as "второй", and "10W-40" is the grade of an oil.

Words that a number grows into ("280-мм" is "двухсотвосьмидесятимиллиметровых"), fractions ("1/300" is "одной
трёхсотой") and kopecks have their forms offered to the model the way the forms of a word such as "ул." are.
"""

import re
from typing import TYPE_CHECKING

from mimvox_normalizer import rules, slavic
from mimvox_normalizer.rules import Found, ahead
from mimvox_normalizer.written import from_roman, roman

if TYPE_CHECKING:
    from mimvox_normalizer.language import Key, Language

LATIN_WORD = re.compile(r"(?<![^\W\d_])[A-Za-z]{2,} $")
VISCOSITY = re.compile(r"(?<![\w.,/-])(\d{1,2})[Ww]-?(\d{2})(?!\w|[.,]\d|-\d)")
# The unit a number grows together with, and the stem of the adjective: "3-нм чипы" are "трёхнанометровые".
UNIT_STEMS = {
    "мм": "миллиметров",
    "см": "сантиметров",
    "нм": "нанометров",
    "мкм": "микрометров",
    "км": "километров",
    "кг": "килограммов",
    "%": "процентн",
}
ADJECTIVE = ("ый", "ого", "ому", "ым", "ом", "ая", "ой", "ую", "ое", "ые", "ых", "ыми")
# "280-мм стволов" before a word, and "100%-й" or "100%-ная" with the ending written.
UNIT_ADJECTIVE = re.compile(
    r"(?<![\w.,/-])(?P<number>\d{1,4})(?:-(?P<unit>мм|см|нм|мкм|км|кг)(?= [а-яё])"
    r"| ?%-(?P<ending>[а-яё]{1,3}))(?![\w-])"
)
# "0,11-мкм техпроцесса" is "ноль целых одиннадцать сотых микрометрового".
SMALL_ADJECTIVE = re.compile(
    r"(?<![\w.,/-])(?P<number>\d{1,3})[.,](?P<decimals>\d{1,3})-(?P<unit>мм|см|нм|мкм|км|кг)(?= [а-яё])"
)
# "00:01" is "ноль ноль ноль один": the hour "00" is said with both of its zeros.
MIDNIGHT = re.compile(r"(?<![\w.,:])00:(?P<minute>[0-5]\d)(?![\d:])")
# "3D-модели", "1С-Битрикс": the letter before a hyphen is said by its name. "1C" is mostly the Cyrillic "1С".
LETTER_HYPHEN = re.compile(r"(?<![\w.,-])(?P<number>\d{1,3})(?P<letter>[A-Za-zА-ЯЁ])(?=-[^\W\d_])")
LATIN_C = {"C": "эс"}
# "Covid-19", "Ту-154", "МС-21": the number of a name says the name and bends with nothing; "ГФ-021" keeps its zero.
NAME_NUMBER = re.compile(r"(?<![\w-])[A-ZА-ЯЁ][^\W\d_]*-(?P<number>[1-9]\d{0,3})(?![\w-]|[.,]\d)")
# "1/300 ставки" is "одной трёхсотой"; dates ("13/12"), years and numbers of laws ("№ 1/300") are not fractions.
FRACTION = re.compile(r"(?<![\w./,:-])(?P<top>[1-9])/(?P<bottom>[1-9]\d{1,3})(?![\w/]|[.,]\d)")
FRACTION_BEFORE = re.compile(r"(?:№|[Нн]омер|[Nn][º°o]\.?|[Дд]ом|д\.|кв\.|[Кк]орп\.|ст\.|п\.|ч\.) ?$")
# The endings of a noun in the plural, and the ending of an adjective before it.
PLURAL_NOUN = re.compile(
    r" [а-яё]{2,}(?:(?P<instrumental>[ая]ми)|(?P<prepositional>[ая]х)|(?P<dative>[ая]м)|(?P<genitive>[оеё]в))(?!\w)"
)
PLURAL_ENDINGS = {"instrumental": "ыми", "prepositional": "ых", "dative": "ым", "genitive": "ых"}
CASES = ("", "genitive", "dative", "accusative", "instrumental", "prepositional")
# "66,24 грн" is "шестьдесят шесть гривен двадцать четыре копейки".
MONEY = re.compile(
    r"(?<![\w.,])(?P<whole>\d{1,3}(?:[ \u00a0]\d{3})+|\d+)[,.](?P<cents>\d\d)(?![\d.,])"
    r"(?P<unit> ?(?:руб(?P<rub>\.)?|р(?P<r>\.)|₽|грн(?P<grn>\.)?))(?!\w)"
)
MONEY_UNITS = {"р": "x-ruble", "₽": "x-ruble", "г": "x-hryvnia"}
# Web pages write a date as "02 Сентябрь 2020": the month after a day is a genitive.
MONTHS = {
    "январь": "января",
    "февраль": "февраля",
    "март": "марта",
    "апрель": "апреля",
    "май": "мая",
    "июнь": "июня",
    "июль": "июля",
    "август": "августа",
    "сентябрь": "сентября",
    "октябрь": "октября",
    "ноябрь": "ноября",
    "декабрь": "декабря",
}
DAY_MONTH = re.compile(
    rf"(?<![\w.,:/-])(?P<day>0?[1-9]|[12]\d|3[01]) (?P<month>(?i:{'|'.join(MONTHS)}))(?![\w-])"
    r"(?= ?(?:[12]\d{3}|$|[,.;)]))"
)
# Carbon 14 is no temperature: "14С дат", "14C-анализ".
ISOTOPE = re.compile(r"(?<![\w.,])(?P<number>1[234])[СC](?= ?-?(?:дат|датир|анализ|метод|возраст|изотоп|радиоуглерод))")
# "(+ 1867)" and "(† 1867)" after a name: the year of the death.
DIED = re.compile(r"\((?:\+|†) ?(?P<year>1[0-9]\d\d|20\d\d)\)")
WOMAN = re.compile(r"(?:[А-ЯЁ][а-яё]+(?:ов|ев|ёв|ин|ын)а|[А-ЯЁ][а-яё]+(?:ск|цк|н)ая)\)?[ ,]*(?:\([^()]*\)[ ,]*)?$")
# "3-НДФЛ", "4-ФСС": the number of a form before capitals without a vowel; "100-ЛЕТИЕ" is a word.
FORM = re.compile(r"(?<![\w.,/-])(?P<number>\d{1,2})(?=-[БВГДЖЗКЛМНПРСТФХЦЧШЩ]{4,}(?!\w))")
# "2д класса" and "5А и 5Б классов": the noun tells the case of the number, and the letter has its name.
CLASS_LETTERS = {"а": "а", "a": "а", "б": "бэ", "в": "вэ", "b": "вэ", "г": "гэ", "д": "дэ", "е": "е", "e": "е"}
CLASS_ONE = r"(?:[1-9]|1[01])(?:-?[а-еА-ЕABEabe]| [А-Е]| ?[«\"„][а-еА-ЕABEabe][»\"“])"
CLASSES = re.compile(
    rf"(?<![\w.,/-])(?<![Кк]ласс ){CLASS_ONE}(?:(?:, ?| и |, и ){CLASS_ONE})* ?"
    r"(?=класс(?P<ending>а|у|ом|е|ы|ов|ам|ами|ах)?(?!\w))"
)
CLASS_CASES = {"а": "genitive", "ов": "genitive", "у": "dative", "ам": "dative", "ом": "instrumental"}
CLASS_CASES |= {"ами": "instrumental", "е": "prepositional", "ах": "prepositional"}
# "улица Вильямса, 6А" is a house, not six amperes.
HOUSE = re.compile(
    r"(?<!\w)(?:[Уу]л\.|[Уу]лиц[а-я]+|[Пп]роспект[а-я]*|[Пп]р-т|[Пп]ереул[а-я]+|[Пп]ер\.|[Бб]ульвар[а-я]*|"
    r"[Шш]оссе|[Пп]лощад[а-я]+)"
    r" [^\d\n;:()]{2,40}?,? ?(?P<number>\d{1,3})(?P<letter>[АAВB])(?!\w)"
)
# A house on two streets: "ул. Ленина, 15/2".
CORNER = re.compile(
    r"(?<!\w)((?:[Уу]л\.|[Уу]лиц[а-я]+|[Пп]роспект[а-я]*|[Пп]р-т|[Пп]ереул[а-я]+|[Бб]ульвар[а-я]*) ?"
    r"[А-ЯЁ][а-яё.]+(?: [А-ЯЁ][а-яё]+)?,? (?:д\. ?|дом )?)(\d{1,3})/(\d{1,3})(?![\w/]|[.,]\d)"
)
# "1,5 тысячи" is "полторы тысячи" and "в 1,5 метрах" "полутора"; "около 1,5 года" would need another noun.
HALF_MORE = re.compile(
    r"(?<![\w.,/:-])1,5(?=(?: ?[-–—] ?[2-4])? (?:"
    r"(?P<feminine>тысячи|минуты|секунды|недели|тонны|гривны)"
    r"|(?P<masculine>миллиона|миллиарда|года|месяца|дня|часа|раза|метра|километра|килограмма|литра|процента|рубля)"
    r"|(?P<oblique>(?:тысяч|минут|секунд|недел|тонн)(?:ам|ами|ах|ь|ям|ями|ях)?"
    r"|(?:миллион|миллиард|месяц|час|метр|километр|килограмм|литр|процент)(?:ов|ев|ам|ами|ах)|лет|годах|годам|"
    r"годами|днях|дней))(?!\w))"
)
# "от 0 до 100" is "от нуля": nothing but the preposition governs a bare zero.
FROM_ZERO = re.compile(
    r"(?<!\w)(?i:от|до|с|со|из|после|около|ниже|выше|более|менее|больше|меньше) (?P<zero>0)"
    r"(?= [а-яё]{4,}| до |\s*$|[.,;:!?)](?:\s|$))"
)
# Words with nothing but a genitive after them: a decimal there has one case, "больше нуля целых пяти десятых".
GENITIVE = {
    *("до", "от", "из", "для", "без", "около", "более", "менее", "свыше", "больше", "меньше", "порядка"),
    *("выше", "ниже"),
}
# "21:00 ч" counts its hours: "двадцать один час".
WHOLE_HOUR = re.compile(r"(?<![\w.,:])(?P<hour>[01]?\d|2[0-4]):00 ?ч(?:ас(?:ов|а)?)?(?!\w)")
HOUR_STOP = re.compile(r"(:00 ?)ч\.(?=\s*$|\s+[А-ЯЁ])")
# "3/64GB" is the memory of a phone: "три на шестьдесят четыре гигабайта".
MEMORY = re.compile(r"(?<![\w/.,-])(\d{1,2})/(\d{2,4}) ?(?=(?:GB|Gb|ГБ|Гб|гб)(?!\w))")
# "...в Анапе.21.08.2017": a date right after the full stop of a sentence.
GLUED_DATE = re.compile(r"(?<=[а-яё][.!?…])(?=\d\d\.\d\d\.(?:19|20)\d\d(?!\d))")
# "в 16.02 поступило": a day never stands after "в", so this is a time; "в 12.10 раза" and "в 12.10 версии" are not.
AT_TIME = re.compile(r"(?<!\w)([Вв]) (1\d|2[0-3])\.(0\d|1[0-2])(?=(?: на| по| в| у| из)? (?P<word>[а-яё]+)|\s*$|[,;)])")
NO_TIME = re.compile(r"раз|верс|пункт|стать|глав|част|раздел|подпункт")
# "2 Петра 3:1", "1 Кор. 13:4": the number of a letter is neuter, of a book feminine.
BIBLE = re.compile(
    r"(?<![\w.,:/-])(?:(?P<before>[Вв]о?|[Ии]з|[Сс]о?|[Оо]т|[Дд]о) )?(?P<number>[1-4])(?:-?[ея])? ?"
    r"(?=(?:(?P<book>Царств|Цар|Паралипоменон|Пар)|Петра|Пет|Коринфянам|Кор|Фессалоникийцам|Фес|Тимофею|Тим|Иоанна|Ин)"
    r"\.? \d{1,3}[:,] ?\d)"
)

# "27.12" after these words is a day.
DAY_BEFORE = (
    "на|за|по|про|перед|до|от|с|со|после|через|сегодня|завтра|послезавтра|вчера|дата|понедельник|вторник|среду|среда"
)
DAY_BEFORE += "|четверг|пятницу|пятница|субботу|суббота|воскресенье"
DAY_NAMES = "запись|встреча|концерт|экзамен|заезд|выезд|приезд|отъезд|понедельник|вторник|среда|среду|четверг"
DAY_NAMES += "|пятница|пятницу|суббота|субботу|воскресенье"
DAY_FOLLOWS = (
    r"и|или|во?(?! \d)|на|с|со|к|до|после|для|ещё|еще|уже|есть|нет|не|а|но|будет|был|была|было|свободно|выходной"
)
NO_DAYS = (
    r"(?:вырос|выраст|возрос|увелич|уменьш|упал|снизи|сниж|повыс|повыш|умнож|делить|дели|раздел|сократ|"
    r"обнов|верс|курс|больш|меньш|счёт|счет)\w*"
)
CONTRACT = (
    r"(?:номер\w*|код\w*|сч[её]т(?:а|у)?|лицев\w+ сч[её]т\w*|договор\w*|заказ\w?|накладн\w+|паспорт\w*|сч[её]тчик\w*)"
    r"(?: (?:договора|заказа|сч[её]та|накладной|паспорта|сч[её]тчика|карты|полиса|телефона))?(?: ?№)?"
)
PAY = r"(?:оплат|заплат|уплат|сдат|сдай|пода[тй]|внес|вернут|верн|отправ|прислат|пришл|прин[яи])\w*"
RECORDED = (
    ("скидка|гарантия|ставка|предоплата|оплата|комиссия|наценка|надбавка|явка", "ная"),
    ("скидку|гарантию|ставку|предоплату|оплату|комиссию|наценку|надбавку", "ную"),
    ("скидкой|гарантией|ставкой|предоплатой|оплатой|комиссией|наценкой|надбавкой|вероятностью|точностью|явкой", "ной"),
    ("результат|кэшбэк|кешбэк|раствор|кредит|налог|взнос|прирост|рост", "ный"),
    ("результатом|кэшбэком|кешбэком|раствором|налогом|взносом|приростом|ростом", "ным"),
)
TAKES = re.compile(
    r"(?i)(?<!\w)(?:(?:с?кинь|скину|пере(?:вед|дай|вел|в[её]л)|отправ|верн|одолж|пришл|заплат|оплат|вн[её]с|"
    r"получи|выигра"
    r"|заработа|потрат|поглоти|привлек|вложи|собра|добав|возьм|взя|купи)\w*(?<!но|ся|ка|на|ый|ие|ия)(?<!ого|"
    r"лей)|с?кинь)"
    r"(?: (?:вчера|сегодня|завтра|ещё|еще|уже|только|мне|нам|ему|ей|им|почти|всего|вместе)){0,2}(?:,? пожалуйста,?)? $"
)
PRICED = re.compile(r"(?<!\w)\w{3,}(?:ние|тие|ка|ция) $")
SUBJECTS = re.compile(r" ?(?:тыс|млн|млрд)?\.? ?(?:человек|людей|чел|жител|участник|победител|сем|компан)")
FLAT = re.compile(
    r"(?<![\w.,/-])([1-9])(?:-?х)?[- ]?(?:к|k|комн)(?:\. ?| |-)(?:(квартир(?:а|у|ы|е|ой)?)|(кв)\.?)(?!\w)"
)
FLAT_AFTER = re.compile(r"(?<!\w)([Кк]вартир(а|у|ы)) ([1-9])-?(?:к|k|комн)(?:\.(?=[,;)]))?(?!\w)")
FLATS = {"а": "ая", "у": "ую", "ы": "ой", "е": "ой", "ой": "ой", "": "ых"}
DAY_GOES_ON = r"\.?(?:\s*$|[,;)!?]| (?:в|во|к|с|до|после|утром|вечером|днём|днем|и|или|\d{1,2}[:.]\d\d)(?!\w))"
SHORT_MONTHS = {"янв": 1, "фев": 2, "февр": 2, "мар": 3, "апр": 4, "июн": 6, "июл": 7, "авг": 8, "сен": 9, "сент": 9}
SHORT_MONTHS |= {"окт": 10, "ноя": 11, "нояб": 11, "дек": 12}
MONTH_NAMES = "января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря"
# "24, 25 и 26 декабря": the first of three days.
THREE_DAYS = re.compile(
    rf"(?<![\w.,/:-])((?:[12]?\d|3[01])(?:, (?:[12]?\d|3[01]))+)( и | или )([12]?\d|3[01])(?= (?:{MONTH_NAMES})(?!\w))"
)
DAY_CASES = {"к": "dative", "на": "accusative"}
SPOONS = re.compile(r"(?<![\w.,/-])(1/2|1/4|3/4|½|¼|¾) ?(ч|ст)\. ?л(?:\.(?! ?$| [А-ЯЁ])|(?!\w))")
SPOON_PARTS = {
    "1/2": ("половина", "половину", "половины"),
    "1/4": ("четверть", "четверть", "четверти"),
    "3/4": ("три четверти", "три четверти", "трёх четвертей"),
}
SPOON_PARTS |= {"½": SPOON_PARTS["1/2"], "¼": SPOON_PARTS["1/4"], "¾": SPOON_PARTS["3/4"]}
SPOON_OF = re.compile(r"(?i)(?<!\w)(?:около|до|из|от|для|без|после|более|менее|больше|меньше) $")
ADDS = re.compile(
    r"(?i)(?<!\w)(?:добав|бер[её]м|берите|берут|возьм|взять|полож|насып|всып|влей|влить|сып|клад[её]|нужно|надо|"
    r"раствор)\w*[^.!?\n]*$"
)
SCHOOL = re.compile(r"(?i)класс|учен|учит|урок|школ|контрольн|родител|[1-9] ?[«\"„][а-д][»\"“]")
SCHOOL_CLASS = re.compile(
    r"(?:(?<!\w)([ВвСс]о?|[Уу]|[Ии]з|[Дд]о|[Дд]ля|[Оо]т|и) )?(?<![\w.,/-])([1-9]|1[01])"
    r"( ?[«\"„]|-)?([А-Д])(?![\w'-])(?!\d)"
)
SCHOOL_CASES = {
    **dict.fromkeys(("с", "со", "у", "из", "до", "для", "от"), "genitive"),
    "в": "prepositional",
    "во": "prepositional",
}
SCHOOL_BEFORE = re.compile(r"(?i)(?<!\w)(?:родител|учени|учител)\w+ $")
WHICH = re.compile(
    r"([вВ] как(?:ой (?P<woman>квартире|школе|палате|группе|аудитории)|ом (?:доме|кабинете|подъезде|классе|"
    r"вагоне|номере))"
    r"[^.!?\n\d]{0,30}[ ,]в )(\d{1,3})( или (?:в )?)(\d{1,3})(?!\w|[.,:]\d)"
)
# "Киа Рио 1.6": the size of an engine.
ENGINE = re.compile(
    r"(?<!\w)((?:[Дд]вигатель|[Мм]отор|(?:Киа|Лада|Хендай|Хёндай|Рено|Форд|Опель|Шкода|Тойота|Ниссан|Мазда|"
    r"Шевроле|Фольксваген|Ауди|Kia|Lada"
    r"|Hyundai|Renault|Ford|Opel|Skoda|Toyota|Nissan|Mazda|Volkswagen)(?: [\w-]+){1,2}) )([1-6])\.(\d)(?!\w|"
    r"[.,]\d| ?(?:%|млн|км|тыс))"
)
SHORT_SEASON = re.compile(r"(?<![\w.,/-])((?:19|20)\d\d)([-–/])((?:19|20)?\d\d)(?![\w/-]|[.,]\d)")
DOOR = re.compile(r"(?<![\w-])(\d{1,3})([КKВB])(\d{3,4})(?!\w)")
READ = [
    (re.compile(what), by)
    for what, by in (
        (r"(?<!\w)([Пп])од\. ?(?=№? ?\d)", r"\1одъезд "),
        (r"(?<=\d-й )под\.(?=[ ,;)]|$)", "подъезд"),
        (r"(?<!\w)([Ээ])т\. ?(?=\d)", r"\1таж "),
        (r"(?<=\d )эт\.?(?=[ ,;)]|$)", "этаж"),
        (r"(?<!\w)([1-9]\d?)-эт\. (?=дом|здани)", r"\1-этажный "),
        (r"-этажный (?=здани)", "-этажное "),
        (r"(?<!\w)([Аа])уд\. ?(?=\d)", r"\1удитория "),
        (r"(?<!\w)([Кк])л\. ?(?=\d{1,2} ?[-–] ?\d)", r"\1лассы "),
        (r"(?<=\d[-–]\d )кл\.?(?=[,;)]|$)", "классов"),
        (r"(?<![\w.])с\. ?(?=\d+ ?[-–] ?\d)", "страницы "),
        (r"(?<!\w)([Нн])а с\. ?(?=\d)", r"\1а странице "),
        (r"(?<![\w.])(?<!в )(?<!В )(?<!из )с\. ?(?=\d+(?:\W|$))", "страница "),
        (r"((?:\d|тыс\.?|млн\.?) )б/с(?:ут)?(?!\w)", r"\1баррелей в сутки"),
        (r"(?:(?<=[а-яё], )|(?<=\())м[²2](?=[|)])", "квадратных метров"),
        (r"(?:(?<=[а-яё], )|(?<=\())м[³3](?=[|)])", "кубических метров"),
        (r"(?<=[а-яё]{3} )(1000|1500|2500) г(?![\w.])", r"\1 граммов"),
        (r"(диаметр\w*:?(?: [а-яё]+)?) [Ø∅⌀] ?(?=\d)", r"\1 "),
    )
]


class Rules(rules.Rules):
    def __init__(self, language: Language) -> None:
        super().__init__(language)
        self.weekdays = slavic.Weekdays(language, (), DAY_GOES_ON)
        self.notes = slavic.Notes(language, rules.module(language, "notes"))
        self.days = slavic.Days(language, DAY_BEFORE, DAY_NAMES, DAY_FOLLOWS, "и|или", NO_DAYS)

    def second(
        self, text: str, places: list[tuple[int, int, Key]], picked: list[list[tuple[str, float]]]
    ) -> list[list[tuple[str, float]]]:
        return [
            slavic.taken(text, start, end, self._priced(text, start, key, options), TAKES, SUBJECTS)
            for (start, end, key), options in zip(places, picked, strict=True)
        ]

    def _priced(self, text: str, start: int, key: Key, options: list[tuple[str, float]]) -> list[tuple[str, float]]:
        if key[0] == "w" or key[1] or not str(key[2]).startswith("x-"):
            return options
        return slavic.priced(text, start, options, PRICED, self.language.unbent(key[0]))

    def _slavic(self, text: str) -> str:
        """Days, classes, flats and spoons as people write them in messages and small ads."""
        language = self.language
        text = self.days.read(self.weekdays.read(text))
        text = slavic.short_months(language, text, SHORT_MONTHS)
        text = slavic.below_zero(language, text, "от")
        text = slavic.prices(language, text, r"руб\.?|₽", "рублей")
        text = slavic.between(
            text,
            "между",
            "звон|прид[иу]|приход|встре[тч]",
            lambda n: language.say("%spellout-cardinal-masculine-instrumental", n),
        )
        text = slavic.times(language, text, "на", "раза")
        text = slavic.numbers(language, text, f"(?i:{CONTRACT})")
        text = slavic.deadlines(text, PAY, lambda number: self._ordinal(number, "masculine", "genitive"))
        text = slavic.per_cents(text, RECORDED, lambda n: f"{stem}процент" if (stem := self._joined(n)) else "")
        for what, by in READ:
            text = what.sub(by, text)
        text = slavic.midnight(text, "с", "до полуночи")
        text = THREE_DAYS.sub(self._three_days, text)
        text = FLAT.sub(self._flat, text)
        text = FLAT_AFTER.sub(lambda m: f"{m[1]} {self._joined(int(m[3]))}комнатн{FLATS[m[2]]}", text)
        text = SPOONS.sub(self._spoons, text)
        text = ENGINE.sub(
            lambda m: f"{m[1]}{language.unbent(int(m[2]))} {'и ' * (m[3] != '0')}{language.unbent(int(m[3]))}", text
        )
        text = DOOR.sub(lambda m: f"{language.unbent(int(m[1]))} {m[2]} {slavic.digits(language, m[3])}", text)
        if SCHOOL.search(text):
            text = SCHOOL_CLASS.sub(self._school_class, text)
        text = WHICH.sub(self._which, text)
        return SHORT_SEASON.sub(self._short_season, text)

    def _three_days(self, found: re.Match[str]) -> str:
        before = re.search(r"(?i)(?<!\w)(к|на) $", ahead(found.string, found.start()))
        case = DAY_CASES.get(before[1].lower() if before else "", "genitive")
        said = ", ".join(self._day(day, case) for day in found[1].split(", "))
        return self._start(found, f"{said}{found[2]}{self._day(found[3], case)}")

    def _day(self, day: str, case: str) -> str:
        return self.language.ordinal(int(day), "neuter", case) or self._ordinal(int(day), "masculine", case)

    def _flat(self, found: re.Match[str]) -> str:
        ending = FLATS[found[2][7:]] if found[2] else "ая"
        return self._start(found, f"{self._joined(int(found[1]))}комнатн{ending} {found[2] or 'квартира'}")

    def _spoons(self, found: re.Match[str]) -> str:
        before, forms = ahead(found.string, found.start()), SPOON_PARTS[found[1]]
        said = forms[2 if SPOON_OF.search(before) else 1 if ADDS.search(before) else 0]
        return self._start(found, f"{said} {'чайной' if found[2] == 'ч' else 'столовой'} ложки")

    def _school_class(self, found: re.Match[str]) -> str:
        """The number of a class with its letter: "в 8 «А» и 9Б"."""
        word, before = (found[1] or "").lower(), found.string[: found.start()]
        if word == "и" and (first := re.search(rf"{SCHOOL_CLASS.pattern}[»\"“]? $", before)):
            word = (first[1] or "").lower()
        if re.match(r"[»\"“]? ?класс", found.string[found.end() :]) or not (word in SCHOOL_CASES or found[3]):
            return found[0]
        case = SCHOOL_CASES.get(word, "genitive" if SCHOOL_BEFORE.search(before) else "")
        said = self._ordinal(int(found[2]), "masculine", case)
        return f"{found[1] + ' ' if found[1] else ''}{said}{(found[3] or ' ').replace('-', ' ')}{found[4]}"

    def _which(self, found: re.Match[str]) -> str:
        gender = "feminine" if found["woman"] else "masculine"
        one, two = (self._ordinal(int(found[n]), gender, "prepositional") for n in (3, 5))
        return f"{found[1]}{one}{found[4]}{two}"

    def _short_season(self, found: re.Match[str]) -> str:
        first, second = int(found[1]), int(found[3][-2:])
        if second != first % 100 + 1:
            return found[0]
        if season := re.search(r"(?i)(?<!\w)сезон(\w*) $", ahead(found.string, found.start())):
            case = {"": "", "е": "prepositional", "а": "genitive", "у": "dative", "ом": "instrumental"}.get(
                season[1].lower()
            )
            if case is not None:
                one, two = (self._ordinal(int(year), "masculine", case) for year in (first, first + 1))
                return f"{one} – {two}"
        # "2011-12" may be a month.
        return f"{first}–{found[1][:2]}{second}" if found[2] != "/" and second > 12 else found[0]

    def prepare(self, text: str) -> str:
        text = self._slavic(self.notes.read(text))
        text = GLUED_DATE.sub(" ", text)
        text = HOUR_STOP.sub(r"\1часов.", text)
        text = AT_TIME.sub(self._at_time, text)
        text = CORNER.sub(r"\1\2 дробь \3", text)
        text = MEMORY.sub(lambda m: f"{self.language.unbent(int(m[1]))} на {m[2]} ", text)
        text = BIBLE.sub(self._bible, text)
        text = VISCOSITY.sub(self._viscosity, text)
        text = DAY_MONTH.sub(self._month, text)
        text = ISOTOPE.sub(lambda m: f"{self.language.unbent(int(m['number']))} це", text)
        return DIED.sub(self._died, text)

    def _viscosity(self, found: re.Match[str]) -> str:
        cold, hot = (self.language.unbent(int(grade)) for grade in found.groups())
        return f"{cold} {self.language.letter_names['W']} {hot}"

    def _at_time(self, found: re.Match[str]) -> str:
        word = found["word"] or ""
        near = re.match(r" ([а-яё]+)", found.string[found.end() :])
        measured = near and (near[1] in self.language.short or near[1] in self.language.unit_words)
        if measured or NO_TIME.match(near[1] if near else word):
            return found[0]
        return f"{found[1]} {found[2]}:{found[3]}"

    def _bible(self, found: re.Match[str]) -> str:
        before = found["before"] or ""
        case = "" if not before else "prepositional" if before.lower() in {"в", "во"} else "genitive"
        gender = "feminine" if found["book"] else "neuter"
        said = self._ordinal(int(found["number"]), gender, case)
        if before.lower() == "в" and found["number"] == "2":
            before += "о"
        return f"{before} {said} ".lstrip() if before else self._start(found, said) + " "

    def _start(self, found: re.Match[str], said: str) -> str:
        return said if found.start() else self.language.capital(said)

    def _ordinal(self, number: int, gender: str, case: str) -> str:
        """The masculine stands for the neuter where CLDR has no table of its own: "первого"."""
        return self.language.ordinal(number, gender, case) or self.language.ordinal(number, "masculine", case)

    @staticmethod
    def _month(found: re.Match[str]) -> str:
        month = found["month"]
        said = MONTHS[month.lower()]
        return f"{found['day']} {said.capitalize() if month[0].isupper() else said}"

    @staticmethod
    def _died(found: re.Match[str]) -> str:
        verb = "умерла" if WOMAN.search(ahead(found.string, found.start())) else "умер"
        return f"({verb} в {found['year']} году)"

    def roman(self, found: re.Match[str], noun: str, _dot: int) -> list[Found] | None:
        digits = found["digits"]
        if len(digits) < 2 or roman(from_roman(digits)) != digits or noun.lower() in self.language.roman_before:
            return None
        if not LATIN_WORD.search(ahead(found.string, found.start())):
            return None
        return [Found(found.start(), found.end(), (from_roman(digits), "", "", ""))]

    def fixed(self, text: str) -> list[Found]:
        out = [*self._unit_adjectives(text), *self._midnight(text), *self._letters(text)]
        out += [*self._names(text), *self._fractions(text), *self._money(text)]
        out += [*self._classes(text), *self._halves(text)]
        out += [Found(*m.span("number"), None, self.language.unbent(int(m["number"]))) for m in FORM.finditer(text)]
        out += [Found(*m.span("zero"), None, "нуля") for m in FROM_ZERO.finditer(text)]
        # "#" keeps the ordinals out: "в 21:00 ч" is never "в двадцать первый час".
        out += [
            Found(m.start(), m.end(), (int(m["hour"]), "", "duration-hour", "#")) for m in WHOLE_HOUR.finditer(text)
        ]
        for m in HOUSE.finditer(text):
            said = f"{self.language.unbent(int(m['number']))} {CLASS_LETTERS[m['letter'].lower()]}"
            out.append(Found(m.start("number"), m.end(), None, said))
        return out

    def said(self, found: re.Match[str], number: int, decimals: str, unit: str, ending: str, _end: int) -> str:
        word = re.search(r"([^\W\d_]+) $", ahead(found.string, found.start()))
        if not decimals or ending or not word or word[1].lower() not in GENITIVE:
            return ""
        options = self.language.options(number, decimals, unit, "").items()
        tables = self.language.tables
        return next((said for said, names in options if any(tables[n][2] == "genitive" for n in names)), "")

    def _classes(self, text: str) -> list[Found]:
        out = []
        for m in CLASSES.finditer(text):
            case = CLASS_CASES.get(m["ending"] or "", "")
            for one in re.finditer(r"(\d+)[^\w,]*([^\W\d_])[»\"“]?", m[0]):
                said = f"{self._ordinal(int(one[1]), 'masculine', case)} {CLASS_LETTERS[one[2].lower()]}"
                out.append(Found(m.start() + one.start(), m.start() + one.end(), None, said))
        return out

    def _halves(self, text: str) -> list[Found]:
        out = []
        for m in HALF_MORE.finditer(text):
            word = re.search(r"([^\W\d_]+) $", ahead(text, m.start()))
            cases = self.language.case_after.get(word[1].lower(), [""]) if word else [""]
            if not m["oblique"] and not {"", "accusative"} & set(cases):
                continue
            said = "полутора" if m["oblique"] else "полторы" if m["feminine"] else "полтора"
            out.append(Found(m.start(), m.end(), None, said))
        return out

    def finish(self, text: str, place: Found) -> Found:
        # "20:00Блокировать": the words of a number stand apart from a word glued to its digits.
        said, glued = place.said, text[place.end - 1 : place.end + 1]
        if place.key is None and said[-1:].isalpha() and glued[:1].isdigit() and glued[1:].isalpha():
            return place._replace(said=said + " ")
        return place

    def _offer(self, forms: list[str]) -> Key:
        """A place whose forms the model chooses from, as it chooses the case of "ул."."""
        name = "#" + "|".join(forms)
        self.language.words.setdefault(name, {"short": [], "where": "said", "forms": forms})
        return ("w", name)

    def _joined(self, number: int) -> str:
        """The first part of a word such as "280-мм": "двухсотвосьмидесяти"."""
        joined, said = self.language.joined, ""
        if number in joined or number > max(joined):
            return joined.get(number, "")
        for part, word in sorted(joined.items(), reverse=True):
            if part <= number:
                said, number = said + word, number - part
        return said if not number else ""

    def _unit_adjectives(self, text: str) -> list[Found]:
        out = []
        for m in UNIT_ADJECTIVE.finditer(text):
            first = self._joined(int(m["number"]))
            forms = [f"{first}{UNIT_STEMS[m['unit'] or '%']}{ending}" for ending in ADJECTIVE]
            # "100%-й" is "стопроцентный" or "стопроцентной", and "100%-ов" no adjective at all.
            forms = [form for form in forms if form.endswith(m["ending"] or "")]
            # A plural noun after it tells the case: "280-мм стволов" is "двухсотвосьмидесятимиллиметровых".
            noun = PLURAL_NOUN.match(text, m.end())
            if noun:
                forms = [form for form in forms if form.endswith(PLURAL_ENDINGS[noun.lastgroup])]
            if first and forms:
                out.append(Found(m.start(), m.end(), self._offer(forms)))
        for m in SMALL_ADJECTIVE.finditer(text):
            number, noun = int(m["number"]), PLURAL_NOUN.match(text, m.end())
            endings = [e for e in ADJECTIVE if not noun or e == PLURAL_ENDINGS[noun.lastgroup]]
            first = self.language.unbent(number, m["decimals"])
            if number and m["decimals"] == "5":
                stem = next(n for n, a in self.language.tables.items() if a[:3] == (False, "masculine", "genitive"))
                first = f"{self.language.say(stem, number)} с половиной"
            out.append(Found(m.start(), m.end(), self._offer([f"{first} {UNIT_STEMS[m['unit']]}{e}" for e in endings])))
        return out

    def _midnight(self, text: str) -> list[Found]:
        language, out = self.language, []
        zero = language.say(language.first, 0) or ""
        for m in MIDNIGHT.finditer(text):
            minute = int(m["minute"])
            if minute:
                said = f" {zero} {language.unbent(minute)}" if minute < 10 else f" {language.unbent(minute)}"
            else:
                full = language.full_hour
                said = "" if re.compile(full["not_before"]).match(text, m.end()) else full["said"]
            out.append(Found(m.start(), m.end(), None, f"{zero} {zero}{said}"))
        return out

    def _letters(self, text: str) -> list[Found]:
        names = self.language.letter_names | LATIN_C
        return [
            Found(m.start(), m.end(), None, f"{self.language.unbent(int(m['number']))} {names[m['letter']]}")
            for m in LETTER_HYPHEN.finditer(text)
            if m["letter"] in names
        ]

    def _names(self, text: str) -> list[Found]:
        return [
            Found(*m.span("number"), None, self.language.unbent(int(m["number"])))
            for m in NAME_NUMBER.finditer(text)
            if not 1800 <= int(m["number"]) <= 2100
        ]

    def _fractions(self, text: str) -> list[Found]:
        language, out = self.language, []
        for m in FRACTION.finditer(text):
            top, bottom = int(m["top"]), int(m["bottom"])
            if bottom <= 31 or 1800 <= bottom <= 2100 or FRACTION_BEFORE.search(ahead(text, m.start())):
                continue
            forms = []
            for case in CASES:
                tail = f"-{case}" if case else ""
                # "одна трёхсотая", "две трёхсотых", "двум трёхсотым".
                if top == 1:
                    part = f"-feminine{tail}"
                else:
                    part = "-plural-genitive" if case in {"", "accusative"} else f"-plural{tail}"
                count = language.say(f"%spellout-cardinal-feminine{tail}", top)
                if count and (ordinal := language.say(f"%spellout-ordinal{part}", bottom)):
                    forms.append(f"{count} {ordinal}")
            if forms:
                out.append(Found(m.start(), m.end(), self._offer(sorted(set(forms)))))
        return out

    def _money(self, text: str) -> list[Found]:
        out = []
        for m in MONEY.finditer(text):
            whole, cents = int(re.sub(r"\D", "", m["whole"])), int(m["cents"])
            if not cents:
                continue
            unit = MONEY_UNITS[m["unit"].strip()[0]]
            forms = []
            for case in CASES:
                kopecks = self._in_case(cents, "x-kopeck", case)
                money = self._in_case(whole, unit, case) if whole else ""
                if kopecks and (money or not whole):
                    forms.append(f"{money} {kopecks}".strip())
            if forms:
                stop = bool(m["rub"] or m["r"] or m["grn"])
                out.append(Found(m.start(), m.end(), self._offer(sorted(set(forms))), stop=stop))
        return out

    def _in_case(self, number: int, unit: str, case: str) -> str:
        """A count of money in one case: "шестидесяти шести гривен"."""
        tables = self.language.tables
        options = self.language.options(number, "", unit, "")
        return next(
            (said for said, names in options.items() if any(tables[n][2] == case and not tables[n][0] for n in names)),
            "",
        )
