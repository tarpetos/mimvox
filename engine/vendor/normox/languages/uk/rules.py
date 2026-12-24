"""Ukrainian: a Roman number after a name in Latin letters may be a count, as in "Mafia III".

Web text glues a word to the digits ("7каналу", "2022Читати") and writes sums in parts ("4 млн 099 тис. 560 грн").
"""

import itertools
import re
from typing import TYPE_CHECKING

from mimvox_normalizer import rules, slavic
from mimvox_normalizer.rules import Found, ahead
from mimvox_normalizer.written import from_roman, roman

if TYPE_CHECKING:
    from mimvox_normalizer.language import Key, Language

LINK = re.compile(r"(?:https?://|www\.)\S+|[\w.+-]+@[\w-]+(?:\.[\w-]+)+")

LATIN_NAME = re.compile(r"(?<![\w-])[A-Za-z]{2,} $")
# Cyrillic letters right after the digits, and what stands after them.
GLUED = re.compile(r"(?<![\w.,])(\d+)([а-яґєіїА-ЯҐЄІЇ][а-яґєіїА-ЯҐЄІЇ'’]{2,})(?![\w'’])")
# The endings of an adjective: "5кімнатного" is one word with the number, "п'ятикімнатного", and so is "100річчя".
ADJECTIVE = re.compile(
    r"[а-яґєії'’]{3,}(?:ий|ій|ого|ього|ому|ьому|ою|ьою|ої|ьої|их|іх|ими|іми)|[а-яґєії'’]{2,}(?:ччя|ття)"
)
# The ending of an ordinal: "1ого", "5ому".
ENDING = re.compile(r"[а-яґєії](?:го|му|ий|ій|ої|ою|их|им)")
# "4 млн 099 тис. 560 грн": the parts of one sum, from the largest one down.
SCALES = {"млрд": 10**9, "млн": 10**6, "тис": 10**3}
PARTS = re.compile(
    r"(?<![\w.,])\d{1,3} (?:млрд|млн|тис)\.?(?:(?: \d{1,3} (?:млрд|млн|тис)\.?)+(?: \d{3})?| \d{3})(?![\w.,-]?\d|[\w-])"
)
# "Стаття 172-2" is an article of its own, added after 172: "сто сімдесят два дефіс два". "Статті 172-175" are a range.
ADDED = re.compile(
    r"((?<![\w.])(?:[Сс]тат(?:т(?:я|і|ю|ею|ям|ями|ях)|ей)|[Сс]т\.) ?)(\d{1,4})-(\d{1,2})(?![\w-]|[.,]\d)"
)
# "2021/2022" and "2021/22": one season or year of business, from one year to the next.
SEASON = re.compile(r"(?<![\w./-])((?:19|20)\d\d)/((?:19|20)?\d\d)(?![\w/]|[.,]\d)")
# "ч. 6 ст. 121": the article of a part and the part of a point are genitives, "частини шостої статті ... першої".
PART_NUMBER = r"(?<![\w.])(?:ч|п|пп)\. ?(?:\d+(?:\.\d+)*|[«\"]?[а-яєії][»\"]?\)?) "
OF_PART = re.compile(rf"{PART_NUMBER}$")
OF_PART_NUMBER = re.compile(rf"{PART_NUMBER}(?:ст|ч)\. ?$")
# "внести зміни в ст. 23": into the article, an accusative.
INTO = re.compile(r"(?i)(?<!\w)(?:змін|доповнен|правк)\w* [ву] $")
INTO_NUMBER = re.compile(r"(?i)(?<!\w)(?:змін|доповнен|правк)\w* [ву] ст\. ?$")
# "2015. – 516 с." and "сторінок: 620 с." are pages, never seconds; so is "с. 11" before a number (but "5 с. 3" is not).
PAGES = re.compile(
    r"((?:(?<!\d)(?:19|20)\d\d ?[.,;)]* ?(?:[-–—] ?)?(?:[Тт]\. ?\d+\.? ?(?:[-–—] ?)?)?"
    r"|[Сс]торін\w+ ?[:–—-]? ?)\d{2,4}) ?[сc]"
    r"(?:\.|(?=[)\]]))(?! ?\d)"
)
PAGE = re.compile(r"(?<![\w.])(?<!\d )([СсCc])\. ?(?=\d{1,4}(?![\d:]))")
SEVERAL = re.compile(r"\d+ ?[-–—,] ?\d")
# "т. 2" is a volume, "т. 067 123-45-67" a telephone.
VOLUME = re.compile(r"\d{1,2}(?![\d-]| ?\d)")
# "5 грнПоказати", "1412 ммЗагальний": the next word stuck to the unit.
STUCK = re.compile(
    r"(?<![\w.,])(\d[\d ]*(?:,\d+)? ?(?:грн|мм|см|км|кг|мл|хв|шт|г|л|м))"
    r"(?=(?!Вольт|Ват|Ампер|Паскал|Герц|Бар(?!\w))[А-ЯІЇЄҐ][а-яіїєґ'’]{2,})"
)
# "$910-930" has one sign for both ends, and "$2 тисячі" is "дві тисячі доларів".
MONEY = {"$": "доларів", "€": "євро", "₴": "гривень"}
BIG = r"(?:тисяч|мільйон|мільярд|трильйон)[а-яії]*"
AMOUNT = r"\d+(?:[., ]\d{3})*(?:[.,]\d{1,2})?"
SIGNED_RANGE = re.compile(
    rf"([$€₴]) ?({AMOUNT}) ?[-–—] ?\1?({AMOUNT})(?![\d-]|[.,]\d)( (?:тис|млн|млрд|трлн)\b\.?)?(?! {BIG})"
)
SIGNED_BIG = re.compile(rf"([$€₴]) ?((?:{AMOUNT} ?[-–—] ?)?{AMOUNT} {BIG})(?!\w)")
# "09.06 2023" and "14. 03. 16 р" are dates with a space in the wrong place.
SPACED_YEAR = re.compile(r"(?<![\d,])(?<!\d\.)(0[1-9]|[12]\d|3[01])\.(0[1-9]|1[0-2]) ((?:19|20)\d\d)(?![\d%]|[.,]\d)")
SPACED_DATE = re.compile(
    r"(?<![\w.,])(0?[1-9]|[12]\d|3[01])\. (0[1-9]|1[0-2])\. ?(\d\d)(?: ?р(?:\.|(?!\w))|(?= ?року))"
)
MONTHS = "січня|лютого|березня|квітня|травня|червня|липня|серпня|вересня|жовтня|листопада|грудня"
# "16/17 та 23/24 серпня": two days next to each other.
DAYS = re.compile(rf"(?<![\w./,-])(\d\d?)/(\d\d?)(?=(?:,? (?:та|і|й|або) \d\d?/\d\d?)? (?:{MONTHS})(?!\w))")
# "8 годинна" is one word with its number, "восьмигодинна"; "Школа № 5 денний стаціонар" is not.
APART = re.compile(
    r"(?<![\w.,/№-])(?<!№ )(?<!номер )(\d{1,3}) (?=(?:годинн|хвилинн|денн|тижнев"
    r"|місячн(?!\w+ (?:день|дня|дні|цикл|календар))|річн"
    r"|кімнатн|поверхов|літров|відсотков)"
    r"(?:ий|а|е|ого|ої|ому|ій|им|ою|у)(?!\w)(?! стаціонар))"
)
# "24-годин": a noun after the count takes no hyphen.
COUNTED = re.compile(r"(?<![\w.,-])(\d+)-(?=(?:секунд|хвилин|годин|днів|тижнів|місяців|років|осіб|гривень)(?!\w))")
# "1-ПРРО" is the name of a form. A headline in capitals has "10-РІЧНИЙ".
FORM = re.compile(r"(?<![\w.,-])(\d+)-(?=([А-ЯІЇЄҐ]{4,})(?!\w))")
HALF = re.compile(r"(?<![\w.,-])1[.,]5-(?=[а-яіїєґ]{4})")
# "82-мм міномет", "із 122 мм гаубиць": an adjective, which the model bends. Without a noun it is a plain length.
STEMS = {"мм": "міліметров", "см": "сантиметров", "км": "кілометров", "кг": "кілограмов"}
SIZED = re.compile(
    r"(?<![\w.,/-])(\d{1,3})-(мм|см|км|кг)(?= [а-яіїєґ'’]{3,})(?! (?:від|для|або|над|під|при|між)(?!\w))"
)
CALIBRE = re.compile(
    r"(?<![\w.,/-])(?<!\d )(\d{2,3}) (мм)(?= (?:(?:самохідн|артилерійськ|буксирован|танков|протитанков)\w+ )*"
    r"(?:гаубиц|міномет|гармат|снаряд|артилер|установ|мін[аиу]?(?!\w)|боєприпас))"
)
OF_CALIBRE = re.compile(r"(?i)калібр\w* $")
UNSIZED = re.compile(r"(?<=\d)-(?=(?:мм|см|км|кг)(?!\w))")
# The ending of the word after it -> the endings that the adjective may have there.
AGREES = (
    (r"^(?:міномет|снаряд|боєприпас|кулемет|автомат|патрон|екран|диспле|цвях|болт|калібр)[иії]", "і"),
    (r"(?:[аяи]ми|іми)", "ими"),
    (r"(?:[аяи]х|іх|ів|ь)", "их"),
    (r"(?:[ая]м|[оеє]м|им)", "им"),
    (r"(?:ого|ього)", "ого"),
    (r"(?:ому|ьому)", "ому"),
    (r"[оеє]ю", "ою"),
    (r"ої", "ої"),
    (r"(?:ий|ій)", "ий ій"),
    (r"[ая]", "а ого"),
    (r"[ую]", "у ого ому"),
    (r"[иії]", "і ої ій"),
    (r"[ео]", "е"),
    (r"(?:гармат|мін|ракет|бомб|установок|труб|плит)", "их"),
    (r"", "ий"),
)
# "вул. Орлика, 1В": the letter of a house, no volts.
HOUSE = re.compile(r"(?i)(?<!\w)(?:адрес|вул|просп|бульв|пров|площ)[^\n;]*, ?$")
HOUSE_NUMBER = re.compile(r"(?<![\w.,/-])\d{1,3}(?=[АБВГ](?!\w))")
# "2 поверх", "8 дан", "81 окрема бригада": a noun in the singular after such a number makes it an ordinal.
SINGULAR = re.compile(r" (?:поверх|під'їзд|корпус|ряд|дан|клас|курс|тур|раунд)(?!\w)")
SEPARATE = re.compile(
    r" окрем(?:а|ої|у|ою|ій|ий|ого|ому|им) (?:[а-яіїєґ'’-]+ ){0,3}"
    r"(?:бригад|батальйон|полк|рот[аиоу]|дивізі|центр|загін|загон)"
)
# "2-3 дня": days that are counted, with the noun of the wrong number.
FEW_DAYS = re.compile(r"[-–—][2-4] (?:дня|тижня|місяця)(?!\w)")
FEW_DAYS_END = re.compile(r" (?:дня|тижня|місяця)(?!\w)")
FEW_BEFORE = re.compile(r"(?<![\d.,/-])(?<!з )[1-3][-–—]$")
# These are only counted: "193 осіб".
PEOPLE = re.compile(r" (?:осіб|людей|чоловік|дітей|гривень|разів|штук)(?!\w)")


def hours(number: int) -> str:
    few = number % 10 if number % 100 not in {11, 12, 13, 14} else 5
    return "година" if few == 1 else "години" if few in {2, 3, 4} else "годин"


# These carry a number as their name: "119 бригади" is of the 119th, "срібло 875 проби" of the 875th.
NUMBERED_NOUN = re.compile(
    r" (?:бригад[иіу]|дивізі[їю]|проби|полк[уі]|батальйон[уі]|маршрут[уі]|сері[їю]|сесі[їю]|скликання|випуску)(?!\w)"
)
DRAFT = re.compile(r"(?i)(?<!\w)законопро[єе]кт[а-яії]* $")

# What a Roman number stands with when it says which one: "XXVIII Міжнародній виставці", "Х сесія", "призову І".
RANKED = (
    r"(?:сесі|скликан|з'їзд|конференц|конгрес|форум|фестивал|чемпіонат|турнір|етап|курс|квартал|півріч|століт|столітт"
    r"|сторіч|тисячоліт|міжнародн|всеукраїнськ|всесвітн|традиційн|обласн|щорічн|ювілейн|літн|зимов|олімпі|олімпійськ"
    r"|ігри|ігор|іграх|кубок|кубк|виставк|груп|категорі|ступен|ступін|рівен|рівн|розряд|корпус|універсал|династі|фаз"
    r"|стаді|черг|частин|пленум|спартакіад|симпозіум|семінар|марафон|полк|батальйон|легіон|армі|світов|національн"
    r"|європейськ|відкрит|ралі|половин|семестр|триместр|місц|тур|клас|загальн|міськ|районн|регіональн|республіканськ"
    r"|окружн|вселенськ|собор|звичайн|позачергов|чергов|повер[хс]|науков|студентськ|дитяч|благодійн|пішохідн|спортивн)"
)
ROMAN_LETTERS = r"(?<![\w'’.-])[IVXІХ]+"
CYRILLIC_ROMAN = re.compile(
    rf"{ROMAN_LETTERS}(?=[-–—] ?[IVXІХ]+(?!\w)| (?i:{RANKED})[а-яіїєґ']*(?!\w)| [А-ЯІЇЄҐ][а-яіїєґ']+"
    r"(?:ий|ій|ого|ому|им|а|ої|у|ою|і|их) )"
    r"|(?<=[-–—])[IVXІХ]+(?= (?i:ступ|груп|курс|стад|категор|клас))"
    rf"|(?i:(?<=призову )|(?<=розділ )|(?<=розділу )|(?<=розділі )|(?<=том )|(?<=тому )|(?<=частина )|(?<=частини )"
    rf"|(?<=глава )|(?<=типу )|(?<=категорії )|(?<=ступеня )|(?<=рівня )|(?<=групи )|(?<=класу ))"
    rf"{ROMAN_LETTERS}(?!['’\w])"
    r"(?=[.,;:)»]|$| [-–—])"
)
# A lone "І" is mostly "and": it is a number only right before one of these.
FIRST = re.compile(
    r"(?:етап|курс|квартал|півріч|семестр|груп|категорі|ступ[еі]н|рівен|рівн|тур|скликан|розряд"
    r"|половин|черг|місц|частин|повер[хс])"
)
LATIN = str.maketrans("ІХ", "IX")
AFTER_NOUN = re.compile(
    r"(?i)(?<!\w)(?:(?P<man>призов|розділ|том|тип|ступен|ступін|рівен|рівн|клас|корпус|етап)"
    r"|частин|глав|категорі|груп|книг)(?P<end>[а-яіїєґ]*) $"
)
# The number goes with the noun before it: "розділу І" is "розділу першого".
MAN_ENDS = {"": "", "ь": "", "у": "genitive", "я": "genitive", "а": "genitive", "і": "locative", "ом": "instrumental"}
WOMAN_ENDS = {"а": "", "я": "", "и": "genitive", "ї": "genitive", "і": "locative", "у": "accusative", "ю": "accusative"}
ROMAN_MONTH = re.compile(r"(?<![\w.])(0?[1-9]|[12]\d|3[01])\. ?([IVXІХ]{1,4})\. ?((?:1[89]|20)\d\d)(?!\d)")
# No Roman number has a hyphen beside it, so the ends of "I-II курси" stand apart.
ROMAN_RANGE = re.compile(r"(?<![\w-])([IVX]+)[-–—]([IVX]+)(?= (?i:груп|курс|етап|тур|клас|категор|рівн))")
LAW = re.compile(r"(?<![\w.,/-])(\d{1,5})-([IVXІХ]+)(?![\w-])")
# "х²" and "(a+b)³", but not "м²" and "см³".
POWER = re.compile(r"(?:(?<![^\W\d_])(?!m)[a-zA-Zх]|(?<=\)))([²³])")
POWERS = {"²": "у квадраті", "³": "у кубі"}
VARIABLES = {"x": "ікс", "х": "ікс", "y": "ігрек"}
SUMS = {"+": " плюс ", "=": " дорівнює "}
OPERATOR = r" ?(?:[-+−=*·/]|у квадраті|у кубі)"
VARIABLE = re.compile(rf"(?:(?<![^\W_])[xхy]|(?<=\d)[xхy](?= у ))(?={OPERATOR})(?!-)(?! ?/ ?[а-яіїєґ])")
LAST_VARIABLE = re.compile(r"(?<=[-+−=] )[xхy](?![\w'’-])")
# A unit that names what a table or a list measures: "Довжина, мм", "Вага нетто (кг)".
MEASURES = {
    "мм": "міліметрів",
    "см": "сантиметрів",
    "м": "метрів",
    "км": "кілометрів",
    "кг": "кілограмів",
    "г": "грамів",
    "л": "літрів",
    "мл": "мілілітрів",
    "грн": "гривень",
    "шт": "штук",
    "Вт": "ват",
    "кВт": "кіловат",
    "хв": "хвилин",
    "м²": "квадратних метрів",
    "м³": "кубічних метрів",
    "м2": "квадратних метрів",
    "м3": "кубічних метрів",
    "год": "годин",
    "тис. грн": "тисяч гривень",
    "млн грн": "мільйонів гривень",
    "°C": "градусів Цельсія",
    "°С": "градусів Цельсія",
    "%": "відсотків",
}
MEASURED = re.compile(
    rf"(?<=[а-яіїєґ)])(, ?|\s?\()({rules.either([*MEASURES])})\.?(?=\)|\s*(?:\||:|$|[-–—] ?\d| \d))(\)?)", re.MULTILINE
)
PER_UNIT = {"м": "метр", "м²": "квадратний метр", "м³": "кубічний метр", "л": "літр", "кг": "кілограм", "г": "грам"}
PER_UNIT |= {"хв": "хвилину", "год": "годину", "с": "секунду", "мл": "мілілітр", "добу": "добу", "га": "гектар"}
MANY = {**MEASURES, "ккал": "кілокалорій", "мг": "міліграмів", "об": "обертів", "гр": "грамів", "мкг": "мікрограмів"}
PER = re.compile(
    rf"(?<![\w/.])(?<!\d )({rules.either([m for m in MANY if m.isalpha()])})"
    rf"\.?/({rules.either([*PER_UNIT])})(?![\w/²³-])"
)
IN_CASE = (
    (re.compile(r"(?i)(?<!\w)(?:у|в|на|при)( [а-яіїєґ]+(?:ій|их))? $"), 2),
    (re.compile(r"(?i)(?<!\w)(?:до|від|із|з|зі|для|біля|командир\w*|боєц\w*|військовослужбов\w*|солдат\w*) $"), 1),
)
UNIT_OF_ARMY = ("військова частина", "військової частини", "військовій частині")
ARTICLES = {"у": "статтях", "в": "статтях", "за": "статтями", "керуючись": "статтями", "згідно": "статтями"}
ARTICLES |= {
    "вимог": "статей",
    "до": "статей",
    "зі": "статей",
    "з": "статей",
    "положень": "статей",
    "порядку": "статей",
}
CITIES = (
    "Київ|Харків|Львів|Одеса|Дніпро|Запоріжжя|Кривий Ріг|Миколаїв|Вінниця|Херсон|Полтава|Чернігів|Черкаси|Житомир|Суми"
    "|Хмельницький|Чернівці|Рівне|Івано-Франківськ|Тернопіль|Луцьк|Ужгород|Кропивницький|Маріуполь|Донецьк|Луганськ"
)
# Short forms with one reading.
READ = [
    (re.compile(what), by)
    for what, by in (
        (r"(?<=\d)−(?=\d)", "-"),
        (r"(?<!\d)((?:1[89]|20)\d\d) год(?![\w.])", r"\1 рік"),
        (r"(?<=\d)\\(?=\d)", "/"),
        (r"℃", "°C"),
        (r"(?<![\w.,–—-])([УуВв]) ([1-9]\d\d) ?р\.(?! ?\d)", r"\1 \2-му році"),
        (r"(?<![\w.,–—-])([1-9]\d\d) ?р\.(?= до (?:н\.|Р\.|нашої|Різдва))", r"\1-го року"),
        (r"(?<!\w)люд\. ?[-–—]? ?год(?:\.(?! [А-ЯІЇЄҐ]|$)|(?!\w))", "людино-годин"),
        (r"(?<=\d)[.,]0{1,2}(?= ?(?:км|km|кг|см|мм|га|мг|мл)(?!\w))", ""),
        (r"(?<=\d) ?\* ?(?=\d+(?:[.,]\d+)?(?: ?[*xх] ?\d+(?:[.,]\d+)?)? ?(?:мм|см|м)(?![\w²³]))", " на "),
        (r"((?<!\w)(?i:станом на) \d\d?)\.([0-5]\d)(?= \d{1,2}(?:\.\d\d| [а-я]))", r"\1:\2"),
        (
            r"(?<![\w.,])(\d{1,3})\.(\d{1,2})(?= (?:секунд|\w+байт|(?:кіло)?(?:грам|метр)|літр|відсотк)[а-яіїє]*)",
            r"\1,\2",
        ),
        (r"(?<=\d) ?\* ?[CС](?!\w)", "°C"),
        (r"(?<!\w)[Дд]о Р\. ?Х\.", "до Різдва Христового"),
        (r"(?<!\w)([Уу]|[Вв]) т\. ?ч\.", r"\1 тому числі"),
        (r"(?<=\d) ?м\. ?кв(?:\.(?! [А-ЯІЇЄҐ]|$)|(?!\w))", " м²"),
        (r"((?:вкладк|іл)\w*\.? \d+) с\.", r"\1 стор."),
        (r"(?<!\w)([Кк])л\. ?керівни", r"\1ласний керівни"),
        (r"(?<=\d)([.,]\d+) ?п\. ?м(?:\.(?! [А-ЯІЇЄҐ]|$)|(?!\w))", r"\1 погонного метра"),
        (r"(?<=\d) ?п\. ?м(?:\.(?! [А-ЯІЇЄҐ]|$)|(?!\w))", " погонних метрів"),
        (r"(?<!\w)(тис\.|тисяч[уі]?) куб\. ?м(?:етрів|\.)?(?!\w)", r"\1 кубічних метрів"),
        (r"(?<!\w)Т\. ?(\d{1,2})(?= ?[/.:])", r"Том \1"),
        (r"(?<!\w)Мт\. ?(?=\d)", "Матвія "),
        (r"(?i)(температур\w*[^\d\n.]{0,15}\d{2,3}) ?гр\.?(?![\w/])", r"\1°C"),
        (r"(?<=\d)-(?=[А-ЯІЇЄҐ][а-яіїєґ']{2})", " - "),
        (r"(?m)^[-−](?=\d+-[а-яіїєґ])", "- "),
        (r"(?<![\w-])3-и(?!\w)", "три"),
        (r"(?<![\w-])4-и(?!\w)", "чотири"),
        (r"(?<=\d) ?мвт(?!\w)", " мВт"),
        (r"(?<=\d) ?р\. ?р\.", " рр."),
        (r"(?<!\w)([Уу]|[Вв]) (\d{1,2}) т\.(?= ?(?:[/:–—-]|$))", r"\1 \2 томах"),
        (rf"(?<=[а-яіїєґ]{{3}})(?=\d{{1,2}} (?:{MONTHS})(?!\w))", " "),
        (r"(?<!\w)([Зз]а|[Пп]ід) № ?(?=\d)", r"\1 номером "),
        (r"£ ?(\d[\d ]*(?:,\d+)?(?: ?(?:тис|млн|млрд|трлн)(?!\w)\.?)?)", r"\1 фунтів стерлінгів"),
        (r"((?:тисяч|мільйон|мільярд|трильйон)[а-яії]*) грн(?!\w)", r"\1 гривень"),
        (r"(?<!\w)[Вв]сеукр\. наук\. ?-практ\. конф\.", "Всеукраїнської науково-практичної конференції"),
        (r"(?<!\w)([Нн])аук\. ?-практ\. конф\.", r"\1ауково-практичної конференції"),
        (r"(?<!\w)міжнар\. участю", "міжнародною участю"),
        (r"(?<!\w)([Вв])ідп\. ?ред\.", r"\1ідповідальний редактор"),
        # Short forms of printed books, addresses and measures.
        (r"(?<=год) ?\.? 00 ?хв\.?(?!\w)", ""),
        *(
            (rf"(?<!\w){short.capitalize()}\.? ?(?=\d{{1,3}} ?[,:])", f"{book} ")
            for short, book in {
                "мт": "Матвія",
                "мк": "Марка",
                "мр": "Марка",
                "лк": "Луки",
                "ів": "Івана",
                "пс": "Псалом",
                "єз": "Єзекіїля",
                "вих": "Вихід",
                "бут": "Буття",
                "лев": "Левит",
                "кор": "Коринтян",
                "притч?": "Притчі",
                "рим": "Римлян",
                "еф": "Ефесян",
                "діян": "Діяння",
                "євр": "Євреїв",
                "іс": "Ісаї",
                "гал": "Галатів",
                "флп": "Филип'ян",
                "єр": "Єремії",
                "одкр": "Одкровення",
                "тим": "Тимофія",
                "втор": "Второзаконня",
                "еккл?": "Екклезіаста",
            }.items()
        ),
        (r"(?<=\d) ?кг/ ?см[2²](?!\w)", " кілограмів на квадратний сантиметр"),
        (r"(?<=\d) ?(?:л|літр[аи]?|літрів)/ ?100 ?км\.?(?!\w)", " літра на сто кілометрів"),
        (
            r"(?<!\w)((?:тис|млн|млрд)\.?|тисяч[аиі]?|мільйон\w*|мільярд\w*|\d) куб\. ?м(?:етр\w*|\.)?(?!\w)",
            r"\1 кубічних метрів",
        ),
        (r"(?<!\d)(\d{1,2}) ?г\. (?=тому(?!\w))", lambda m: f"{m[1]} {hours(int(m[1]))} "),
        # After a year "г." is the Russian short form of the year.
        (r"(?<![\w.,–—-])((?:19|20)\d\d) ?г\.(?!\w)", r"\1 р."),
        (r"(?<=\d) ?км/г(?!\w)", " км/год"),
        (r"(?<!\w)[Іі]м\. (?=[А-ЯІЇЄҐ])", "імені "),
        (r"(?<=[а-яіїєґIVXІ] )пол\. (?=\d|[IVXІХ])", "половини "),
        (r"(?<!\w)([Пп])ер\. з (?=[а-яіїєґ])", r"\1ереклад з "),
        (r"(?<=з )англ\.", "англійської"),
        (r"(?<=з )пол\.", "польської"),
        (r"(?<=з )нім\.", "німецької"),
        (r"(?<=з )фр(?:анц)?\.", "французької"),
        (r"(?<=з )рос\.", "російської"),
        (r"(?<!\w)([Юю])р\. (?=ос[іо]б)", r"\1ридичних "),
        (r"(?<!\w)([Фф])із\. (?=ос[іо]б)", r"\1ізичних "),
        (r"(?<!\w)([Кк])аб\. ?(?=№|\d)", r"\1абінет "),
        (r"(?<!\w)([Іі])нд\. ?(?=\d{5})", r"\1ндекс "),
        (r"(?<=[(\s])[Нн]ар\. (?=\d)", "народження "),
        (r"(?<=\d) т\. ?у\. ?е\.?", " тис. у.е."),
        (r"(?<!\w)([Гг])ол\. ред\.", r"\1оловний редактор"),
        (r"(?<!\w)([Сс])ер\. (?=(?:\d|[IVXІХ]+ ст))", r"\1ередини "),
        (r"(?<!\w)([Пп])оч\. (?=(?:\d|[IVXІХ]+ ст))", r"\1очатку "),
        (r"(?<!\w)([Кк])ін\. (?=(?:\d|[IVXІХ]+ ст))", r"\1інця "),
        # "№ 1540/6/99" without a pause is heard as 1546.
        (r"(№ ?\d*0)/(?=\d{1,2}(?!\d))", r"\1, "),
        (r"(?<![\w.,])([+−-]\d+(?:[.,]\d+)?) [CС](?![\w'])", r"\1°C"),
        (r"(?<=\d)[–—](?=[а-яіїєґ]{4})", "-"),
        (r"(?<=\d0-х)[-–—](?=[а-яіїєґ])", " – "),
        (r"(?<=[мгл23]) ?/ (?=(?:[скд]?м[23]|г|кг|л)(?![\w.]))", "/"),
        (r"(?<=м)([23])(?![\w²³])(?<=/м[23])", lambda m: "²³"[int(m[1]) - 2]),
        (r"(?<=\d)( ?)гр(?=/)", r"\1г"),
        (r"(?<=\d) ?(?=[кмс]?г/м²)", " "),
        (r"(?<=\d)( ?(?:тис|млн|млрд|трлн|тонн)\.)(?=[а-яіїєґ])", r"\1 "),
        (r"(?<=\d)[кkКK](?= [а-яіїєґ]{4,})", " тис."),
        (r"(?<!\w)ст\.\.(?= ?\d)", "ст."),
        (r"(?<=\d) ?т\. ?км\.?(?!\w)", " тис. км"),
        (r"(?<=\d) ?шт\.?/уп(?:ак)?\.?(?!\w)", " шт. в упаковці "),
        (r"(?<!\w)(?<!\d )(?<!\d)хв\.? (?=\d+(?:[,.]| [а-яіїєґ]|$))", "хвилин "),
        (r"(?<=\d) д\.? (?=\d+ ?г(?:од)?\.? \d)", " дн "),
        (r"(?<=\d) ?г\.? (?=\d{1,2} ?хв)", " год "),
        (r"((?:1[89]|20)\d\d) ?р\.? ?[-–—] ?((?:1[89]|20)\d\d) ?р\.?(?!\w)", r"\1–\2 рр."),
        (r"(?<!\w)([Дд])од\. ?(?=\d{1,4}(?!\d))(?<=\d[,;.] дод\. )", r"\1одатковий "),
        (r"(?<!\w)([Кк]) ст\. ?(?=\d)", r"\1 статті "),
        (rf"(?<=\d )м\. ?(?=(?:{CITIES})(?!\w))", "місто "),
        (
            (
                r"((?:ЗСО|ЗОШ|НВК|НВО|ЗШ|СШ|(?i:ліце|гімназі|шк[оі]л)[а-яіїєґ]*) (?:[^\d\n.]{0,25} )?"
                r"[IVXІХ]+ ?[-–—] ?[IVXІХ]+) ст\."
            ),
            r"\1 ступенів",
        ),
        (r"(?<!\w)([Кк])ат\. ?(?=[A-ZА-Я]\d?[A-ZА-Я]\d?(?!\w))", r"\1атегорії "),
        (r"(?<!\w)([Кк])\. ?к\. ?д\.?(?!\w)", r"\1оефіцієнт корисної дії"),
        (r"(?<!\w)[еЕ]\. ?м\. ?р\.?(?!\w)", "одиниць молодшого розряду"),
        (r"(?<!\w)[Аа]/с(?=:? ?№? ?\d)", "абонентська скринька"),
        (
            r"(?<!\w)[пц]\. ?р\.(?!\w)(?<![Тт]\. п\. р\.)",
            lambda m: "цього року" + "." * bool(re.match(r"\s*$|\s+[А-ЯІЇЄҐ]", m.string[m.end() :])),
        ),
        (r"(?<!\w)[Сс]вв\. ?(?=(?:ап|муч|прп|рівноап|[А-ЯІЇЄҐ]))", "святих "),
        (r"(?<!\w)апп\. ?(?=[А-ЯІЇЄҐ])", "апостолів "),
        (r"(?<!\w)([Зз]а) заг(?:альною|\.) ред(?:\.|акцією)", r"\1 загальною редакцією"),
        (r"(?<!\w)([Сс])\. ?-г\.", r"\1-г."),
        (r"(?<!\w)([Зз]аст\.) нач\.", r"\1 начальника"),
        (r"(?<!\w)([Зз]аст\.) зав\.", r"\1 завідувача"),
        (r"(?<!\w)([Зз]аст\.) гол\.", r"\1 голови"),
        (r"(?<=ої )кат\.(?=\s*[,;)]|\s*$)", "категорії"),
        (r"(?<=\d )кат\. (?=[а-яіїєґ]{3})", "категорії "),
        (r"(?<!\w)([Зз]а) ред\.", r"\1 редакцією"),
        (r"(?<!\w)([Пп])рим\. ?ред\.?(?!\w)", r"\1римітка редакції"),
        (r"(?<=[-–—] )ред\.(?=\)|$)", "редакція"),
        (r"(?<!\w)([Мм])об\. ?(?:тел\.?)?:? ?(?=[+(\d])", r"\1обільний "),
        (r"(?<!\w)[Сс]тр\. ?(?=\d)", "стор. "),
        (r"(?<!\w)([Уу])н-т(у|і|ом|ів|и|ах)?(?!\w)", r"\1ніверситет\2"),
        (r"(?<!\w)([ІіI])н-т(у|і|ом|ів|и|ах)?(?!\w)", r"\1нститут\2"),
        (r"(?<!\w)([Фф])-т(у|і|ом|ів|и|ах)?(?!\w)", r"\1акультет\2"),
        (r"(?<!\w)([Вв])ид-в(о|а|у|ом|і)(?!\w)", r"\1идавництв\2"),
        (r"(?<!\w)([Рр])еєстр\. ?№ ?", r"\1еєстраційний номер "),
        (r"(?<!\w)([Аа])рт\.(?=:)", r"\1ртикул"),
        (r"(?<=\d) ?[вп]\. ?п\.(?= [а-яіїєґ(]|[,;)])", " відсоткового пункту"),
        (r"(?<=\d) ?V(?=[.,;)]|$)", " В"),
        (r"(?<!\w)([Нн])авч\. ?-метод\. ?посіб\.", r"\1авчально-методичний посібник"),
        (r"(?<!\w)([Нн])авч\. ?посіб\.", r"\1авчальний посібник"),
        (r"(?<!\w)([Пп])осіб\.(?= ?(?:[/:–—-]|для))", r"\1осібник"),
        (r"(?<=[А-ЯІЇЄҐ] )кл\.(?!\w)", "клас"),
        (r"(?<!\w)вч\. ?(?=[А-ЯІЇЄҐ])", "вчитель "),
        (r"(?<!\w)([Чч])ч\. ?(?=\d)", r"\1астини "),
        (r"(?<!\w)([Рр])-н(?= (?:метро|ст\.|вул\.|[А-ЯІЇЄҐ]))", r"\1айон"),
        (r"(?<!\w)([Чч])ерез 1[.,]5 інтервал[иу]?(?!\w)", r"\1ерез півтора інтервалу"),
        (r"= ?0(?![\w.,]*\d)", "дорівнює нулю"),
        (r"(?<!\w)([Пп])ід\. ?(?=№? ?\d)", r"\1ід'їзд "),
        (r"(?<=\d-й )під\.(?=[ ,;)]|$)", "під'їзд"),
        (r"(?<!\w)([Пп])ов\. ?(?=\d)", r"\1оверх "),
        (r"(?<=\d )пов\.?(?=[ ,;)]|$)", "поверх"),
        (r"(?<!\w)([Кк])орп\. ?(?=\d)", r"\1орпус "),
        (r"(?<!\w)([Кк])л\. ?(?=\d{1,2} ?[-–] ?\d)", r"\1ласи "),
        (r"(?<=\d[-–]\d )кл\.?(?=[,;)]|$)", "класів"),
        (r"(?<=\d )кл\.?(?=[,;)]|$)", "клас"),
        (r"((?:\d|тис\.?|млн\.?) )б/д(?:обу)?(?!\w)", r"\1барелів на добу"),
        (r"(діаметр\w*:?(?: [а-яіїєґ]+)?) [Ø∅⌀] ?(?=\d)", r"\1 "),
        (r"(?<![\w.,:/–—-])(\d{1,2}) (чи|або) (?=\1:[0-5]\d(?!\d))", r"\1:00 \2 "),
    )
]
# "HDMI 2.0b" and "802.11b".
VERSIONS = re.compile(r"(?<![\w.,])(\d{1,3})\.(\d{1,2})(?=[a-z](?!\w))")
# "Вийти в 1/8 фіналу" is a way and "грати в 1/8 фіналу" a place. "1/8 Євро" is one eighth too.
FINALS = re.compile(
    r"((?<!\w)(?i:ви(?:й[тш]|ход)|потрап|проб[ие]|про(?:йт|йш|ход)|перейш|путівк|виве[лд])\w*(?: [^\W\d]+){0,4} )?"
    r"((?<!\w)[УуВв] )1/(2|4|8|16|32)(?= (?:фінал|Євро|Куб|Ліг|ЛЧ|ЛЄ|ЧС|ЧЄ|чемпіонат|плей))"
)
EIGHTHS = {"2": "друг", "4": "четверт", "8": "восьм", "16": "шістнадцят", "32": "тридцять друг"}
NAMED_VERSION = re.compile(
    r"(?<!\w)(iOS|MIUI|Android|macOS|watchOS|Windows|Bluetooth|HDMI|USB|Wi-Fi|PHP|Python"
    r"|DirectX) (\d{1,3})\.(\d{1,2})(?![\w.]|,\d)"
)
# "змішати з сіллю (1:4)": a ratio, never a score.
RATIO = re.compile(
    r"((?i:зміш|розв[іе][дс]|розбав|розчин|пропорц|співвіднош|масштаб)[^\d\n]{0,40}?)"
    r"(\d{1,2}) ?: ?(\d{1,4})(?![\d:]|[.,]\d)"
)
RIVER = re.compile(r"(?:(?<!\w)([а-яіїєґА-ЯІЇЄҐ]+) )?(?<!\w)(?<!\d )р\. ?(?=[А-ЯІЇЄҐ][а-яіїєґ'])")
RIVERS = {**dict.fromkeys(("з", "із", "зі", "від", "до", "біля", "вздовж", "уздовж", "басейну", "берегах"), "річки")}
RIVERS |= {**dict.fromkeys(("на", "у", "в", "по"), "річці"), "через": "річку", "над": "річкою", "за": "річкою"}
ARTICLE_RANGE = re.compile(r"(?<!\w)[Сс]т\. ?(\d{1,4}) ?[-–—] ?(\d{1,4})(?![\w-]|[.,]\d)")
CENTURIES = re.compile(r"(?:(?<!\w)([УуВв]) )?(?<![\d.,–—-])(\d{1,2}) ?[-–—] ?(\d{1,2}) вв\.")
# "I.Звіт директора": a list, not the initial of a name, which is a Cyrillic letter.
HEADING = re.compile(r"^([IVX]{1,5})\. ?(?=[А-ЯІЇЄҐ][а-яіїєґ'])", re.MULTILINE)
MEGAPIXELS = re.compile(r"(\d+) ?(?:Мпікс|Мпкс|Мп|МП|Mpx|MP)\.?(?!\w)")
DAYS_LISTED = re.compile(r"((?<!\w)(?:[Дд]ні|[Чч]исла)(?:(?: [ву])? \w+)?: )(\d{1,2}(?:, \d{1,2})+)(?![\w,]|\.\d)")
JUBILEE = re.compile(r"(?<![\w.,-])1(\d{3})-річ")
OLD_YEAR = re.compile(r"(?<=\()[3-9]\d\d р\.(?=\))")
# "3 р. на день": how often.
OFTEN = re.compile(r"(?<![\w.,-])(\d{1,2}) ?р\.? (?=(?:на|в|у) (?:день|добу|тиждень|місяць|рік)(?!\w))")
# "аудиторія 20+" bends no more than "С-300" does.
PLUS = re.compile(r"(?<![\w.,+/-])(\d{1,4})\+(?=[\s.,;:!?»\")]|$)")
MODEL = re.compile(r"(?<=[\s(«\"][А-ЯІЇЄҐA-Z]-)[1-9]\d{1,3}(?![\w-]|[.,]\d)")
SCHOOL_YEAR = re.compile(
    r"(?:(?<!\w)([А-ЯІЇЄҐа-яіїєґ]+) )?((?:19|20)\d\d ?[-–—/] ?(?:19|20)?\d\d) ?н\. ?р(?:\.|(?!\w))"
)
# "День Валентина (14.02)".
DAY = re.compile(r"(?:(?<=\()|(?<=, ))(0[1-9]|[12]\d|3[01])\.(0[1-9]|1[0-2])(?=\)|$)", re.MULTILINE)
# "(ч. 2 ст. 364, ч. 2 ст. 366)" and "- п. 3 ст. 5 Закону": nothing governs the part.
LISTED_PART = re.compile(r"((?:^[-–—•* ]*|\((?:[^()\n]*[,;] )?))([чп])\. ?(\d{1,3})(?= ст\. ?\d)", re.MULTILINE)
UNITS_OF_MONEY = re.compile(r"(?<=\d) ?у\. ?[ое]\.?(?!\w)")

# "27.12" after these words is a day.
DAY_BEFORE = (
    "на|за|по|про|перед|до|від|з|із|після|через|сьогодні|завтра|післязавтра|вчора|учора|дата|понеділок|вівторок|середу"
)
DAY_BEFORE += "|середа|четвер|п'ятницю|п'ятниця|суботу|субота|неділю|неділя"
DAY_NAMES = "запис|зустріч|концерт|іспит|заїзд|виїзд|приїзд|від'їзд"
DAY_NAMES += "|понеділок|вівторок|середа|середу|четвер|п'ятниця|п'ятницю|субота|суботу|неділя|неділю"
DAY_FOLLOWS = (
    "і|й|та|чи|або|о|об|в|у|на|з|із|до|після|для|ще|вже|уже|є|немає|нема|не|бо|а|але|буде|був|було|вільно|вихідний"
)
NO_DAYS = (
    r"(?:зріс|зрос|вирос|виріс|впа|знизи|зниже|підвищ|збільш|зменш|помнож|множ|поділ|діли|скоро[тч]|онов|"
    r"верс|курс|більш|менш|рахун)\w*"
)
CONTRACT = (
    r"(?:номер\w*|код\w*|рахун(?:ок|ку)|особов\w+ рахун\w+|договор\w*|договір|замовлення|накладн\w+|паспорт\w*|"
    r"лічильник\w*)"
    r"(?: (?:договору|замовлення|рахунку|накладної|паспорта|лічильника|картки|полісу?|телефону))?(?: ?№)?"
)
PAY = r"(?:сплат|оплат|заплат|здат|здай|пода[тй]|внес|повернут|поверн|надісла|надішл|прийм)\w*"
RECORDED = (
    ("знижка|гарантія|ставка|передоплата|оплата|комісія|націнка|надбавка|бавовна|вовна", "а"),
    ("знижку|гарантію|ставку|передоплату|оплату|комісію|націнку|надбавку", "у"),
    ("знижкою|гарантією|ставкою|передоплатою|оплатою|комісією|націнкою|надбавкою|ймовірністю|точністю|явкою", "ою"),
    ("результат|кешбек|розчин|кредит|податок|внесок|приріст", "ий"),
    ("результатом|кешбеком|розчином|податком|внеском|приростом", "им"),
)
TAKES = re.compile(
    r"(?i)(?<!\w)(?:(?:с?кинь|пере(?:каж|дай|ве[дс])|відправ|поверн|пози[чк]|пришл|надішл|сплат|заплат|оплат|"
    r"вн[іе]с|отрима|вигра"
    r"|зароб|витра[тч]|поглину|переказа|залучи|вклал|виділи|зібра|переда|купи|куплю|додай|візьм|взя)\w*(?<!но|"
    r"ся|ка|на|ий)(?<!ого)|с?кинь)"
    r"(?: (?:торік|вчора|учора|сьогодні|завтра|ще|вже|лише|тільки|мені|нам|йому|їй|їм|їх|цьогоріч|майже|загалом|"
    r"понад|разом)){0,2}"
    r"(?:,? будь ласка,?)? $"
)
PRICED = re.compile(r"(?<!\w)\w{3,}(?:ння|ття|ка|ція) $")
SUBJECTS = re.compile(
    r" ?(?:тис|млн|млрд)?\.? ?(?:осіб|людей|люд|чоловік|українц|жител|учасник|переможц|родин|сім|компан)"
)
# "2-к. квартира", "2к кв.", "3-х кімн. квартиру"
FLAT = re.compile(
    r"(?<![\w.,/-])([1-9])(?:-?х)?[- ]?(?:к|k|кімн)(?:\. ?| |-)(?:(квартир(?:а|у|и|і|ою)?)|(кв)\.?)(?!\w)"
)
FLAT_AFTER = re.compile(r"(?<!\w)([Кк]вартир(а|у|и)) ([1-9])-?(?:к|k|кімн)(?:\.(?=[,;)]))?(?!\w)")
FLATS = {"а": "а", "у": "у", "и": "ої", "і": "ій", "ою": "ою", "": "их"}
# "Здам 2-к кв." is a flat in the accusative.
SELLS = re.compile(
    r"(?i)(?<!\w)(?:зда(?:м|ю|ємо|є)|прода(?:м|ю|ємо|є)|купл(?:ю|ять)|зніму|знімемо|шука(?:ю|ємо)|міняю|орендую)"
    r"(?: [а-яіїєґ']{4,}[ую])? $"
)
HOUR_OF_DAY = re.compile(
    r"(?:(?<!\w)([^\W\d_]+) )?(?<![\w.,:–—-])(1[0-2]|[1-9]) ?год\.? (?=(?:ночі|ранку|дня|вечора)(?!\w))"
)
DOOR = re.compile(r"(?<![\w-])(\d{1,3})([КKВB])(\d{3,4})(?!\w)")
DATED = re.compile(rf"((?<!\w)датован\w+ )(\d{{1,2}}) (?={MONTHS})")
PROVIDED = re.compile(
    r"((?<!\w)передбачен\w+,? )(ч|ст)\. ?(\d{1,3})(?=(?P<of> ?ст\. ?\d)|(?! ?[-–,/]| (?:і|та|або) \d)(?!\w))"
)
CLASS = re.compile(
    r"(?:(?<!\w)([УуВв]|[Зз]|[Іі]з|[Дд]о|[Дд]ля|[Вв]ід|та|і|й) )?(?<![\w.,/-])([1-9]|1[01])( ?[«\"„]|"
    r"-)?([А-Д])(?![\w'’-])(?!\d)"
)
CLASS_CASES = {**dict.fromkeys(("з", "із", "до", "для", "від"), "genitive"), "у": "locative", "в": "locative"}
CLASSES = re.compile(r"(?i)клас|учн|учен|урок|школ|вчител|контрольн|[1-9] ?[«\"„][а-д][»\"“]")
WHICH = re.compile(
    r"((?:[уУвВ] якій (?P<woman>квартирі|школі|палаті|групі|аудиторії)|[уУвВ] яко?му (?:будинку|кабінеті|"
    r"під'їзді|класі|вагоні|номері))"
    r"[^.!?\n\d]{0,30}[ ,](?:у|в) )(\d{1,3})( (?:чи|або) (?:у |в )?)(\d{1,3})(?!\w|[.,:]\d)"
)
SHORT_SEASON = re.compile(r"(?<![\w.,/-])((?:19|20)\d\d)[-–](\d\d)(?![\w/-]|[.,]\d)")
DAY_GOES_ON = (
    r"\.?(?:\s*$|[,;)!?]| (?:о|об|в|у|з|до|після|зранку|вранці|ввечері|ранок|і|та|й|або|чи|\d{1,2}[:.]\d\d)(?!\w))"
)
SHORT_MONTHS = {"січ": 1, "лют": 2, "бер": 3, "кві": 4, "квіт": 4, "трав": 5, "тра": 5, "чер": 6, "черв": 6, "лип": 7}
SHORT_MONTHS |= {
    "сер": 8,
    "серп": 8,
    "вер": 9,
    "верес": 9,
    "жов": 10,
    "жовт": 10,
    "лис": 11,
    "лист": 11,
    "гру": 12,
    "груд": 12,
}

# Where the rules of choose.py differ from the model, both answers are offered. Measured on 251 web texts: under 0.8 of
# the model the rules were right in 43 places and the model in 20, over it the model in 62 and the rules in 24; from
# 0.99 on the rules were right too seldom to be worth a mark.
WEAK, CERTAIN = 0.8, 0.99
FIRST_SHARE, SECOND_SHARE = 0.55, 0.35


class Rules(rules.Rules):
    def __init__(self, language: Language) -> None:
        super().__init__(language)
        self.chooser = rules.module(language, "choose").Chooser(language)
        self.weekdays = slavic.Weekdays(language, (), DAY_GOES_ON, by_hour=True)
        self.notes = slavic.Notes(language, rules.module(language, "notes"))
        self.days = slavic.Days(language, DAY_BEFORE, DAY_NAMES, DAY_FOLLOWS, "і|й|та|чи|або", NO_DAYS)
        self.others = rules.module(language, "doubts").others

    def second(
        self, text: str, places: list[tuple[int, int, Key]], picked: list[list[tuple[str, float]]]
    ) -> list[list[tuple[str, float]]]:
        own = self.chooser.pick(text, places)
        # "Близько 1900 р." is a year, whatever the rules count.
        both = [
            options
            if key[0] != "w" and key[2] == "duration-year" and 1000 <= key[0] <= 2100
            else self._both(options, one)
            for (_, _, key), options, one in zip(places, picked, own, strict=True)
        ]
        return [
            slavic.taken(text, start, end, self._priced(text, start, key, options), TAKES, SUBJECTS)
            for (start, end, key), options in zip(places, both, strict=True)
        ]

    @staticmethod
    def _both(model: list[tuple[str, float]], own: list[tuple[str, float]]) -> list[tuple[str, float]]:
        if not model or not own or model[0][0] == own[0][0] or model[0][1] >= CERTAIN:
            return model
        first, second = model[0][0], own[0][0]
        if model[0][1] < WEAK:
            first, second = second, first
        rest = [(said, share) for said, share in model if said not in {first, second}]
        left = (1 - FIRST_SHARE - SECOND_SHARE) / (sum(share for _, share in rest) or 1)
        both = [(first, FIRST_SHARE), (second, SECOND_SHARE), *((said, share * left) for said, share in rest)]
        whole = sum(share for _, share in both)
        return [(said, share / whole) for said, share in both]

    def prepare(self, text: str) -> str:
        text = re.sub("[\u00a0\u202f]", " ", text)
        # The modifier letter apostrophe counts as a letter, so "56 обʼєктів" had the unit "об".
        text = re.sub(r"(?<=[^\W\d_])[ʼ’‘`´](?=[^\W\d_])", "'", text)
        # Before "2к" is two thousand.
        text = FLAT.sub(self._flat, text)
        text = FLAT_AFTER.sub(lambda m: f"{m[1]} {self._stem(int(m[3]))}кімнатн{FLATS[m[2]]}", text)
        links = [0, *(at for m in LINK.finditer(text) for at in m.span()), len(text)]
        spans = itertools.pairwise(links)
        text = "".join(text[a:b] if n % 2 else self._read(self.notes.read(text[a:b])) for n, (a, b) in enumerate(spans))
        text = self._slavic(text)
        text = re.sub(r"(?<!\w)([УуВв]) т\. ?ч\.", r"\1 тому числі", text)
        text = re.sub(r"(?<!\w)([Дд])ив\. ?(?=(?:с|стор|рис|мал|табл|п|ст|ч)\. ?\d)", r"\1ивись ", text)
        # "Матв.1:6" has no space after the book.
        text = re.sub(rf"(?<!\w)({rules.either(self.language.books)})\.?(?<=\.)(?=\d+:\d)", r"\g<0> ", text)
        text = PAGES.sub(r"\1 стор.", text)
        text = PAGE.sub(lambda m: "Стор. " if m[1] in "СC" else "стор. ", text)
        text = STUCK.sub(r"\1 ", text)
        text = SIGNED_BIG.sub(lambda m: f"{re.sub('тисяч[а-яії]*', 'тис.', m[2])} {MONEY[m[1]]}", text)
        text = SIGNED_RANGE.sub(self._signed_range, text)
        text = re.sub(r"(?<=\.\.\.)(?=\d\d\.\d\d[ .]\d{4})", " ", text)
        text = SPACED_YEAR.sub(r"\1.\2.\3", text)
        text = SPACED_DATE.sub(lambda m: f"{m[1]}.{m[2]}.{m[3]}" + "р." * (" р" in m[0] or m[0][-1] in "р."), text)
        text = DAYS.sub(lambda m: f"{m[1]}-{m[2]}" if int(m[2]) == int(m[1]) + 1 <= 31 else m[0], text)
        text = APART.sub(r"\1-", text)
        text = COUNTED.sub(r"\1 ", text)
        text = FORM.sub(lambda m: m[0] if ADJECTIVE.fullmatch(m[2].lower()) else f"{m[1]} ", text)
        text = HALF.sub(self._half, text)
        text = UNSIZED.sub(" ", SIZED.sub("\\1\ue010\\2", text)).replace("\ue010", "-")
        text = GLUED.sub(self._glued, text)
        text = ADDED.sub(lambda m: f"{m[1]}{m[2]} дефіс {m[3]}" if int(m[3]) < int(m[2]) else m[0], text)
        text = SEASON.sub(self._season, text)
        return PARTS.sub(self._parts, text)

    def _priced(self, text: str, start: int, key: Key, options: list[tuple[str, float]]) -> list[tuple[str, float]]:
        if key[0] == "w" or key[1] or not str(key[2]).startswith("x-"):
            return options
        return slavic.priced(text, start, options, PRICED, self.language.unbent(key[0]))

    def _slavic(self, text: str) -> str:
        """Days, hours, classes and flats as people write them in messages and small ads."""
        language, genitive = self.language, lambda number: self.language.ordinal(number, "masculine", "genitive")
        text = self.days.read(self.weekdays.read(text))
        text = slavic.short_months(language, text, SHORT_MONTHS)
        text = slavic.below_zero(language, text, "від")
        text = slavic.prices(language, text, "грн", "гривень")
        text = slavic.between(
            text, "між", "дзвон|прийд|приход|зустрі", lambda n: language.ordinal(n, "feminine", "instrumental")
        )
        text = slavic.midnight(text, "з", "до півночі")
        text = slavic.times(language, text, "на", "раза")
        text = slavic.numbers(language, text, f"(?i:{CONTRACT})")
        text = slavic.deadlines(text, PAY, genitive)
        text = slavic.per_cents(
            text, RECORDED, lambda number: f"{stem}відсотков" if (stem := self._stem(number)) else ""
        )
        text = DOOR.sub(lambda m: f"{language.unbent(int(m[1]))} {m[2]} {slavic.digits(language, m[3])}", text)
        text = HOUR_OF_DAY.sub(self._hour_of_day, text)
        text = DATED.sub(lambda m: f"{m[1]}{language.ordinal(int(m[2]), 'masculine', 'instrumental')} ", text)
        text = PROVIDED.sub(self._provided, text)
        if CLASSES.search(text):
            text = CLASS.sub(self._class, text)
        text = WHICH.sub(self._which, text)
        return SHORT_SEASON.sub(self._short_season, text)

    def _flat(self, found: re.Match[str]) -> str:
        ending, noun = FLATS[found[2][7:]] if found[2] else "а", found[2] or "квартира"
        if not found[2] and SELLS.search(ahead(found.string, found.start())):
            ending, noun = "у", "квартиру"
        elif not found[2] and re.search(r"(?<!\w)[УуВв] $", ahead(found.string, found.start())):
            ending, noun = "ій", "квартирі"
        said = f"{self._stem(int(found[1]))}кімнатн{ending} {noun}"
        return said if found.string[: found.start()].strip(" -–—•*") else self.language.capital(said)

    def _hour_of_day(self, found: re.Match[str]) -> str:
        """The hour in "3 год ночі", where no word before it asks for a case."""
        word = (found[1] or "").lower()
        if word in {"до", "після", "з", "від"}:
            return f"{found[1]} {self.language.ordinal(int(found[2]), 'feminine', 'genitive')} години "
        if word not in {"", "вже", "уже", "ще", "це", "а", "бо", "зараз"}:
            return found[0]
        said = f"{self.language.ordinal(int(found[2]), 'feminine', '')} година "
        return f"{found[1]} {said}" if found[1] else said if found.start() else self.language.capital(said)

    def _provided(self, found: re.Match[str]) -> str:
        if found[2] == "ч" and not found["of"]:
            return found[0]
        noun = "частиною" if found[2] == "ч" else "статтею"
        return f"{found[1]}{noun} {self.language.ordinal(int(found[3]), 'feminine', 'instrumental')}"

    def _class(self, found: re.Match[str]) -> str:
        """The number of a class with its letter: "в 8 «А» та 9Б"."""
        word, before = (found[1] or "").lower(), found.string[: found.start()]
        if word in {"та", "і", "й"} and (first := re.search(rf"{CLASS.pattern}[»\"“]? $", before)):
            word = (first[1] or "").lower()
        if re.match(r"[»\"“]? ?клас", found.string[found.end() :]) or not (word in CLASS_CASES or found[3]):
            return found[0]
        said = self.language.ordinal(int(found[2]), "masculine", CLASS_CASES.get(word, ""))
        return f"{found[1] + ' ' if found[1] else ''}{said}{(found[3] or ' ').replace('-', ' ')}{found[4]}"

    def _which(self, found: re.Match[str]) -> str:
        one, two = (
            self.language.ordinal(int(found[n]), "feminine" if found["woman"] else "masculine", "locative")
            for n in (3, 5)
        )
        return f"{found[1]}{one}{found[4]}{two}"

    def _short_season(self, found: re.Match[str]) -> str:
        first, second, before = int(found[1]), int(found[2]), ahead(found.string, found.start())
        if second != first % 100 + 1:
            return found[0]
        if re.search(r"(?i)(?<!\w)сезон\w* $", before):
            one, two = (self.language.ordinal(year, "masculine", "genitive") for year in (first, second))
            return f"{one} – {two}"
        # "2011-12" may be a month.
        return f"{first}–{found[1][:2]}{found[2]}" if second > 12 else found[0]

    def _read(self, text: str) -> str:
        """Signs, Roman numbers and short forms that have one reading here."""
        text = ROMAN_MONTH.sub(self._roman_month, text)
        text = CYRILLIC_ROMAN.sub(self._latin, text)
        text = ROMAN_RANGE.sub(r"\1 – \2", text)
        text = LAW.sub(self._law, text)
        for what, by in READ:
            text = what.sub(by, text)
        text = VERSIONS.sub(lambda m: f"{self._digits(m[1])} крапка {self._digits(m[2])} ", text)
        text = FINALS.sub(
            lambda m: f"{m[1]}{m[2]}одну {EIGHTHS[m[3]]}у" if m[1] else f"{m[2]}одній {EIGHTHS[m[3]]}ій", text
        )
        text = NAMED_VERSION.sub(lambda m: f"{m[1]} {self._digits(m[2])} крапка {self._digits(m[3])}", text)
        text = RATIO.sub(self._ratio, text)
        text = RIVER.sub(self._river, text)
        text = ARTICLE_RANGE.sub(self._article_range, text)
        text = CENTURIES.sub(self._centuries, text)
        text = HEADING.sub(self._heading, text)
        text = MEGAPIXELS.sub(self._megapixels, text)
        text = DAYS_LISTED.sub(self._days_listed, text)
        text = JUBILEE.sub(lambda m: f"тисяча{self._stem(int(m[1]))}річ", text)
        text = OLD_YEAR.sub(
            lambda m: f"{self.language.ordinal(int(m[0].split()[0]), 'masculine', 'genitive')} року", text
        )
        text = OFTEN.sub(self._often, text)
        text = PLUS.sub(lambda m: f"{self.language.unbent(int(m[1]))} плюс", text)
        text = MODEL.sub(lambda m: self.language.unbent(int(m[0])), text)
        text = SCHOOL_YEAR.sub(self._school_year, text)
        text = DAY.sub(lambda m: f"{int(m[1])} {MONTHS.split('|')[int(m[2]) - 1]}" if int(m[1]) else m[0], text)
        while (named := LISTED_PART.sub(self._listed_part, text)) != text:
            text = named
        text = UNITS_OF_MONEY.sub(" умовних одиниць", text)
        text = MEASURED.sub(lambda m: f"{m[1]}{MEASURES.get(m[2]) or MEASURES[m[2].replace('.', '. ')]}{m[3]}", text)
        text = PER.sub(lambda m: f"{MANY[m[1]]} на {PER_UNIT[m[2]]}", text)
        text = re.sub(r"(?<!\w)[вВ]/ч(?!\w)", self._army, text)
        text = re.sub(r"(?:(?<!\w)(\w+) )?(?<!\w)[Сс]т\. ?ст\. ?(?=\d)", self._articles, text)
        if re.search(r"[=²³]", text):
            plain = text
            text = VARIABLE.sub(lambda m: VARIABLES[m[0]], self._powers(text))
            text = LAST_VARIABLE.sub(lambda m: VARIABLES[m[0]], text)
            text = re.sub(r"(?<=ікс|рек|аті|убі) [-−] (?=\d|ікс|ігрек|[a-z](?!\w))", " мінус ", text)
            if text != plain:
                text = re.sub(r" ?([+=]) ?(?=[\w(-])", lambda m: SUMS[m[1]], text)
        return text

    @staticmethod
    def _powers(text: str) -> str:
        return POWER.sub(lambda m: f"{m[0][:-1]} {POWERS[m[1]]}", text)

    @staticmethod
    def _roman_month(found: re.Match[str]) -> str:
        month = from_roman(found[2].translate(LATIN))
        return f"{int(found[1]):02}.{month:02}.{found[3]}" if 0 < month < 13 else found[0]

    @staticmethod
    def _latin(found: re.Match[str]) -> str:
        digits = found[0].translate(LATIN)
        if roman(from_roman(digits)) != digits:
            return found[0]
        after = found.string[found.end() :]
        if (
            found[0] == "І"
            and after[:1] == " "
            and after[1:2].isalpha()
            and not (
                FIRST.match(after[1:].lower())
                or re.match(r" (?:Всеукраїнськ|Міжнародн|Всесвітн|Обласн|Відкрит)", after)
            )
        ):
            return found[0]
        return digits

    def _law(self, found: re.Match[str]) -> str:
        """The number "1700-VII" is a law of the seventh convocation: people say the bare number."""
        digits = found[2].translate(LATIN)
        if roman(from_roman(digits)) != digits:
            return found[0]
        return f"{self.language.unbent(int(found[1]))} дефіс {self.language.unbent(from_roman(digits))}"

    def _digits(self, digits: str) -> str:
        """A part of a version, with its zero: "0" and "05"."""
        return " ".join(
            [self.language.unbent(0)] * (digits[0] == "0" and len(digits) > 1) + [self.language.unbent(int(digits))]
        )

    def _ratio(self, found: re.Match[str]) -> str:
        table = next(
            name for name, about in self.language.tables.items() if about[:3] == (False, "masculine", "genitive")
        )
        return f"{found[1]}{self.language.unbent(int(found[2]))} до {self.language.say(table, int(found[3]))}"

    @staticmethod
    def _river(found: re.Match[str]) -> str:
        word = found[1] or ""
        return f"{word} {RIVERS.get(word.lower(), 'річка')} ".lstrip()

    def _article_range(self, found: re.Match[str]) -> str:
        low, high = int(found[1]), int(found[2])
        if low >= high:
            return found[0]
        said = [self.language.ordinal(number, "feminine", "genitive") for number in (low, high)]
        return f"статей {said[0]} – {said[1]}"

    def _centuries(self, found: re.Match[str]) -> str:
        case, noun = ("locative", "століттях") if found[1] else ("genitive", "століть")
        said = [self.language.ordinal(int(number), "neuter", case) for number in (found[2], found[3])]
        return f"{found[1] or ''} {said[0]} – {said[1]} {noun}".lstrip()

    def _heading(self, found: re.Match[str]) -> str:
        number = from_roman(found[1])
        return f"{self.language.capital(self.language.unbent(number))}. " if roman(number) == found[1] else found[0]

    @staticmethod
    def _megapixels(found: re.Match[str]) -> str:
        number = int(found[1])
        few = number % 10 in {2, 3, 4} and number % 100 not in {12, 13, 14}
        ending = "і" if few else "ь" if number % 10 == 1 and number % 100 != 11 else "ів"
        return f"{number} мегапіксел{ending}"

    def _days_listed(self, found: re.Match[str]) -> str:
        days = [int(day) for day in found[2].split(", ")]
        if not all(0 < day < 32 for day in days):
            return found[0]
        return found[1] + ", ".join(self.language.ordinal(day, "neuter", "") for day in days)

    @staticmethod
    def _often(found: re.Match[str]) -> str:
        number = int(found[1])
        few = number % 10 in {2, 3, 4} and number not in {12, 13, 14}
        return f"{found[1]} {'рази' if few else 'раз' if number % 10 == 1 and number != 11 else 'разів'} "

    @staticmethod
    def _school_year(found: re.Match[str]) -> str:
        word = (found[1] or "").lower()
        noun = {"у": "навчальному році", "в": "навчальному році", "на": "навчальний рік", "": "навчальний рік"}
        before = f"{found[1]} " if found[1] else ""
        return f"{before}{found[2]} {noun.get(word, 'навчального року')}"

    def _listed_part(self, found: re.Match[str]) -> str:
        number, start = int(found[3]), not found[1]
        if found[2] == "п":
            return f"{found[1]}{'П' if start else 'п'}ункт {self.language.unbent(number)}"
        return f"{found[1]}{'Ч' if start else 'ч'}астина {self.language.ordinal(number, 'feminine', '')}"

    @staticmethod
    def _army(found: re.Match[str]) -> str:
        before = ahead(found.string, found.start())
        return UNIT_OF_ARMY[next((case for what, case in IN_CASE if what.search(before)), 0)]

    @staticmethod
    def _articles(found: re.Match[str]) -> str:
        word = found[1] or ""
        return f"{word} {ARTICLES.get(word.lower(), 'статті')} ".lstrip()

    @staticmethod
    def _season(found: re.Match[str]) -> str:
        first, second = found[1], found[2]
        if len(second) == 2:
            second = first[:2] + second
        return f"{first}–{second}" if int(second) == int(first) + 1 else found[0]

    @staticmethod
    def _signed_range(found: re.Match[str]) -> str:
        low, high = (float(re.sub(r"[ ]", "", n).replace(",", ".")) for n in (found[2], found[3]))
        return f"{found[2]}-{found[3]}{found[4] or ''} {found[1]}" if low < high else found[0]

    @staticmethod
    def _half(found: re.Match[str]) -> str:
        return "півтора" if found.string[: found.start()].strip(" -–—•*") else "Півтора"

    def fixed(self, text: str) -> list[Found]:
        out = []
        for m in (*SIZED.finditer(text), *CALIBRE.finditer(text)):
            stem = self._stem(int(m[1]))
            if not stem or (m.re is CALIBRE and OF_CALIBRE.search(ahead(text, m.start()))):
                continue
            # The adjective is a word of its own for the model: "вісімдесятидвоміліметрового".
            word = re.match(r" ([\w'’]+)", text[m.end() :])[1]
            endings = next(by for what, by in AGREES if re.search(f"(?:{what})$", word))
            forms = [f"{stem}{STEMS[m[2]]}{ending}" for ending in endings.split()]
            if len(forms) == 1:
                out.append(Found(m.start(), m.end(), None, forms[0]))
                continue
            name = f"{m[1]}-{m[2]} {endings}"
            self.language.words.setdefault(name, {"short": [], "where": "", "forms": forms})
            out.append(Found(m.start(), m.end(), ("w", name)))
        for m in HOUSE_NUMBER.finditer(text):
            if HOUSE.search(ahead(text, m.start())):
                said = self.language.say(self.language.first, int(m[0]))
                out.append(Found(m.start(), m.end(), None, f"{said} "))
        return out

    def _stem(self, number: int) -> str:
        """The first part of an adjective: "вісімдесятидво"."""
        said = ""
        for part, word in sorted(self.language.joined.items(), reverse=True):
            if part <= number:
                said, number = said + word, number - part
        return "" if number else said

    def finish(self, text: str, place: Found) -> Found:
        language, before = self.language, ahead(text, place.start)
        after = text[place.end : place.end + 80]
        if place.key and place.key[0] == "w":
            if place.key[1] == "том" and not VOLUME.match(after):
                return place._replace(key=None, said="телефон")
            if place.key[1] == "сторінка" and SEVERAL.match(after):
                return place._replace(key=None, said="сторінки")
            if place.key[1] == "сторінка" and before.lower().endswith("дивись "):
                return place._replace(key=None, said="сторінку")
            if place.key[1] == "сторінка" and re.search(r"[(\[](?:[^)\]]*[,;] )?$", before):
                return place._replace(key=None, said="сторінка")
            if place.key[1] == "стаття" and INTO.search(before):
                return place._replace(key=None, said="статтю")
        elif place.key:
            place = self._kind(place, before, after)
        if (
            place.key
            and place.key[0] == "w"
            and place.key[1] in {"стаття", "частина", "пункт"}
            and OF_PART.search(before)
        ):
            form = language.words[place.key[1]]["forms"][1]
            return place._replace(key=None, said=form)
        if place.key and place.key[1:] == ("", "", "") and OF_PART_NUMBER.search(before):
            said = language.ordinal(place.key[0], "feminine", "genitive")
            return place._replace(key=None, said=said) if said else place
        if place.minutes and place.key and place.key[1:] == ("", "", "") and place.key[0] % 10 in {1, 2}:
            # Minutes are "хвилини": "15:52" is "п'ятнадцята п'ятдесят дві", "9:01" is "дев'ята нуль одна".
            minutes = place.key[0]
            feminine = next(n for n, about in language.tables.items() if about[:3] == (False, "feminine", ""))
            said = language.say(feminine, minutes)
            zero = f"{language.say(language.first, 0)} " if minutes < 10 else ""
            return place._replace(key=None, said=f" {zero}{said}") if said else place
        return place

    def _kind(self, place: Found, before: str, after: str) -> Found:
        """A number that the words around it make an ordinal, a count or a mere name."""
        language, (number, decimals, _, ending) = self.language, place.key
        if ending == "§" and re.search(rf"(?<!\w)(?:{language.numbered}) ?$", before):
            # "Рисунок 2.2" is no decimal.
            return place._replace(key=None, said=language.section(number, decimals))
        if ending == "х" and number % 10 in {2, 3, 4} and number % 100 not in {12, 13, 14}:
            # "із 32-х" is "тридцяти двох": "других" is hardly ever written so.
            options = language.options(*place.key).items()
            counts = [said for said, tables in options if not all(language.tables[t][0] for t in tables)]
            return place._replace(key=None, said=counts[0]) if len(counts) == 1 else place
        if place.key[1:] != ("", "", ""):
            return place
        if INTO_NUMBER.search(before) and (said := language.ordinal(number, "feminine", "accusative")):
            return place._replace(key=None, said=said)
        if before.lower().endswith("стор. ") and not re.search(r"\d ?стор\. $", before):
            # The number of a page names it: "сторінка двадцять сім".
            return place._replace(key=None, said=language.unbent(number))
        if DRAFT.search(before) and not re.match(r" ?р(?:\.|о?к)", after):
            return place._replace(key=None, said=language.unbent(number))
        if (1 < number < 100 and number % 10 != 1 and SINGULAR.match(after)) or SEPARATE.match(after):
            return place._replace(key=(number, "", "", "o"))
        if PEOPLE.match(after):
            return place._replace(key=(number, "", "", "#"))
        if (
            4 < number < 1000
            and (number % 10 not in {1, 2, 3, 4} or 10 < number % 100 < 15)
            and NUMBERED_NOUN.match(after)
        ):
            return place._replace(key=(number, "", "", "o"))
        few = 0 < number < 4 and FEW_DAYS.match(after) and not before.endswith("з ")
        few = few or (1 < number < 5 and FEW_DAYS_END.match(after) and FEW_BEFORE.search(before))
        if few or (before.endswith("(") and re.match(r" (?:фото|відео)\)", after)):
            return place._replace(key=(number, "", "", "#"))
        return place

    def _glued(self, found: re.Match[str]) -> str:
        """A word glued to the digits stands apart: "7каналу" is "сьомого каналу"; an adjective grows together."""
        digits, word = found.groups()
        if word in self.language.short or word in self.language.scales:
            return found[0]
        if ADJECTIVE.fullmatch(word):
            return f"{digits}-{word}"
        if ENDING.fullmatch(word):
            # "1ого" is "1-ого", "першого".
            return f"{digits}-{word}"
        return f"{digits} {word}"

    @staticmethod
    def _parts(found: re.Match[str]) -> str:
        """One number for the whole sum, when each part is smaller than the one before."""
        parts = re.findall(r"(\d+)(?: (млрд|млн|тис)\.?)?", found[0])
        total, last = 0, 10**12
        for digits, scale in parts:
            size = SCALES[scale] if scale else 1
            if size >= last or (scale and int(digits) >= 1000) or (size == 1 and last != 1000):
                return found[0]
            total, last = total + int(digits) * size, size
        # "тис." at the end of a sentence keeps its full stop.
        stop = found[0].endswith(".") and re.match(r"\s*(?:$|[^\W\d_a-zа-яґєії])", found.string[found.end() :])
        return str(total) + ("." if stop else "")

    def roman(self, found: re.Match[str], _noun: str, _dot: int) -> list[Found] | None:
        digits, before = found["digits"], ahead(found.string, found.start())
        number = from_roman(digits)
        if roman(number) != digits:
            return None
        ordinal = [Found(found.start(), found.end(), (number, "", "", "o"))]
        noun = (re.match(r" ([^\W\d_]+(?:'[^\W\d_]+)?)", found.string[found.end() :]) or ["", ""])[1]
        if re.match(RANKED, noun.lower()) or (
            (len(digits) > 1 or digits in {"V", "X"})
            and noun[:1].isupper()
            and ADJECTIVE.fullmatch(noun.lower())
            and not LATIN_NAME.search(before)
        ):
            return ordinal
        if re.match(rf" ?[-–—] ?[IVX]+ (?i:{RANKED})", found.string[found.end() :]):
            return ordinal
        named = AFTER_NOUN.search(before)
        numbered = named and re.match(r"(?i)розділ|том|частин|глав|книг", named[0].strip())
        if (numbered and not re.match(r" ?[-–—]? ?[IVX]", found.string[found.end() :])) or (
            named and re.match(r"[.,;:)»]|$| [-–—]", found.string[found.end() :])
        ):
            gender = "masculine" if named["man"] else "feminine"
            case = (MAN_ENDS if named["man"] else WOMAN_ENDS).get(named["end"].lower())
            said = case is not None and self.language.ordinal(number, gender, case)
            return [Found(found.start(), found.end(), None, said)] if said else ordinal
        if len(digits) < 2 or not LATIN_NAME.search(before):
            return None
        return [Found(found.start(), found.end(), (number, "", "", ""))]
