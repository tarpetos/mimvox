"""Short forms, days and hours of Polish messages, notes and small ads, written out before everything else is read."""

import re
from typing import TYPE_CHECKING

from mimvox_normalizer import slavic
from mimvox_normalizer.rules import ahead
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from mimvox_normalizer.language import Language

SMALL, CAPITAL = "[a-ząćęłńóśźż]", "[A-ZĄĆĘŁŃÓŚŹŻ]"
# The word before a short form, which asks for its case.
WORD = rf"[^\W\d_]{SMALL}*"
END = rf"(?=\s*$|[,;:!?)]|\.(?:\s|$)|\s+(?:{SMALL}|[-–—(]))"
# Nothing of an amount follows: "do 15.40 zł".
NO_UNIT = (
    r"(?![\w%°/]|[.,:]\d| ?(?:zł|PLN|€|\$|%|°|[kcmd]?m[²³23]?|k?g|dag|[md]?l|tys|mln|mld|proc|pkt|punkt\w*|pp|"
    r"GB|MB|cal\w*|"
    r"inch|euro|złot\w+|razy|stopni\w*|st|kW|KM|V|W|A|B|ha|t)(?!\w))"
)
DAY, MONTH = r"(0?[1-9]|[12]\d|3[01])", r"(0[1-9]|1[0-2])"
HOUR = r"([01]?\d|2[0-4])"
MINUTES = r"(00|1[3-9]|[2-5]\d)"
MONTHS = "stycznia|lutego|marca|kwietnia|maja|czerwca|lipca|sierpnia|września|października|listopada|grudnia"
WEEK = "poniedziałek|wtorek|środ[aęy]|czwartek|piątek|sobot[aęy]|niedziel[aęi]|pon|pn|wt|śr|czw|pt|sob|sb|niedz|ndz|nd"
DAYS = "(?i:pon|pn|wt|śr|czw|pt|sob|sb|niedz|ndz|nd)"
AMOUNT = re.compile(
    r"(?i)(?<!\w)(?:(?:wzr[oó]s|rośn|spad|zmniejsz|zwiększ|pomn|dziel|podziel|wersj|cen[aęyią]|koszt|kwot|średni|skróc|"
    r"obniż|podwyż|win(?:dows|\w*sz)|android|python|rozdz|punkt|bilet\w* po|sztuk\w* po)\w*|"
    r"kurs|ios|pkt|art|ust|zad|tab|rys|ver|v|nr|cen)\.?[^.!?\n\d]{0,20}$"
)
EVENTS = (
    r"powr[oó]\w+|dawk\w+|termin\w*|wizyt\w+|zebrani\w+|spotkani\w+|egzamin\w*|sprawdzian\w*|kartkówk\w+|klasówk\w+|"
    r"kolokwium|wycieczk\w+|mecz\w*|start\w*|rozpoczęcie|zakończenie|odbiór|dostaw\w+|wyjazd\w*|przyjazd\w*|przylot|"
    r"wylot|urodziny|imieniny|ślub\w*|wesel\w+|komuni\w+|impreza|imprezę|konsultacj\w+|szkoleni\w+|warsztat\w*|"
    r"wywiadówk\w+|rozpraw\w+|zabieg\w*|operacj\w+|badani\w+|szczepieni\w+|kontrol\w+|premier\w+|finał\w*|będzie|będę|"
    r"będziemy|się|nieczynn\w+|zamknięt\w+|wolne|najbliższ\w+|wystawa|kiermasz|festyn|piknik|próba|trening\w*|urlop"
)
EVENT_DAY = re.compile(rf"(?<!\w)((?i:{EVENTS}):? \(?){DAY}\.{MONTH}(\.(?= {SMALL}))?{NO_UNIT}")
DAY_AT = re.compile(
    rf"(?<![\w.,:/-]){DAY}\.{MONTH}(?=,? (?:(?:o|od|w|ok\.|około|po|przed) )?(?:godz\w*\.? ?)?\d{{1,2}}(?:[:.]\d\d"
    rf"(?!\.?\d))?(?: ?[-–] ?\d{{1,2}}(?:[:.]\d\d)?| (?:do|a|w|na|u)(?!\w)|\s*$|[,;!?.)])|,? \(?(?:{WEEK})(?!\w))"
)
# From this day on "27.12" is no hour either.
LATE_DAY = re.compile(rf"(?<![\w.,:/§-])(2[5-9]|3[01])\.{MONTH}{NO_UNIT}(?!\.\d)")
# "Bp Nowak poświęcił kaplicę 8.09": nothing else ends a sentence so.
LAST_DAY = re.compile(rf"(?<=[a-ząćęłńóśźż]{{3}} )(?<!około ){DAY}\.{MONTH}(?=\s*$|[,;!?)](?!\d)|\.\s*$)")
DAYS_OF = re.compile(
    rf"(?<![\w.,:/-])((?P<word>{WORD}) )?{DAY}(?:\.{MONTH})?\.? ?[-–] ?{DAY}(?:\.? ?(?P<month>{MONTHS})(?!\w)"
    rf"|\.{MONTH}(?P<stop>\.?){NO_UNIT})"
)
OWN_CASE = {"od", "do", "z", "ze", "po", "przed", "między", "na", "dla", "około", "nr", "zad", "str", "roku", "dniach"}
CASE_OF = {
    **dict.fromkeys(("ok", "około", "koło", "od", "do"), "genitive"),
    **dict.fromkeys(("po",), "locative"),
    **dict.fromkeys(("przed", "między"), "instrumental"),
    "na": "accusative",
}
CLOCK = re.compile(
    rf"(?<!\w)(?P<word>(?i:ok\.|około|koło|od|do|po|przed|na)) {HOUR}\.{MINUTES}"
    rf"(?P<more>(?:(?:, | i | oraz | lub | albo | czy ){HOUR}[.:][0-5]\d(?![\d:]|[.,]\d))*){NO_UNIT}(?! ?[-–] ?\d)"
)
CLOCKS = re.compile(
    r"(?<!\w)(?P<word>[Oo]) (?P<hour>[01]?\d|2[0-4])[.:](?P<minutes>[0-5]\d)"
    r"(?P<more>(?:(?:, | i | oraz | lub | albo | czy )(?:[01]?\d|2[0-4])[.:][0-5]\d(?![\d:]|[.,]\d))+)"
)
# Hours with nothing before them, in a line that speaks of a day or of the clock.
PLAIN_CLOCK = re.compile(
    rf"(?<![\w.,:/§-])(?<!godz\. )(?<!godzinie )(?<!godziny )(?<!godziną )(?<!\bo )(?<!do )(?<!od )(?<!po "
    rf")(?<!ok\. ){HOUR}\."
    rf"{MINUTES}{NO_UNIT}"
)
CLOCK_RANGE = re.compile(
    rf"(?<![\w.,:/§-])(?<!godz\. )(?<!godzinach )(?<!godzinie )(?<!od ){HOUR}([.:])([0-5]\d) ?[-–—] "
    rf"?{HOUR}\2([0-5]\d){NO_UNIT}"
)
OF_THE_CLOCK = re.compile(
    rf"(?i)(?<!\w)(?:{WEEK}|zbiórk\w+|start\w*|początek|odjazd\w*|przyjazd\w*|wylot\w*|przylot\w*|zajęci\w+|gr\. ?\w|"
    r"grup\w+|trening\w*|prób\w+|msz[aeęy]|obiad\w*|śniadani\w+|kolacj\w+|rano|wieczor\w+|jutro|dziś|dzisiaj|"
    r"pojutrze|lekcj\w+|"
    r"otwarcie|zamknięcie|wejście od|przerw\w+|autobus\w*|pociąg\w*|bus\w*|godz\w*)(?!\w)"
)
OF_MONEY = re.compile(
    r"(?i)(?<!\w)(?:zł\w*|pln|cen\w+|koszt\w*|kwot\w+|płac\w*|zapła\w*|rabat\w*|kurs|euro|eur)(?!\w)|\d ?zł|€|\$"
)
# "Nocna zmiana 22-6" and "śniadanie 7.30-10"
AT_HOURS = re.compile(
    rf"(?<!\w)(?P<word>(?i:zmian\w+|dyżur\w*|noc\w*|śniadani\w+|obiad\w*|przerw\w+|nocna|praca|zajęci\w+|jutro|"
    rf"dziś|dzisiaj|"
    rf"codziennie|odbiór|wizyt\w+):?,? )(?P<first>{HOUR})(?P<m1>[.:][0-5]\d)? ?[-–—] "
    rf"?(?P<last>{HOUR})(?P<m2>[.:][0-5]\d)?{NO_UNIT}"
    rf"(?!\.\d| (?:os\w*|dni|lat|min|godz\w*|raz\w*|{MONTHS})(?!\w))"
)
CLOCK_TO_HOUR = re.compile(
    rf"(?<![\w.,:/§-])(?<!od )(?<!godz\. )(?<!godzinach )(?P<word>)(?P<first>{HOUR})(?P<m1>[.:][0-5]\d) ?[-–—] "
    rf"?(?P<last>{HOUR})(?P<m2>)"
    rf"{NO_UNIT}(?!\.\d)"
)
# "od 8 do 16" are hours where somebody works or comes then: "Lekarz będzie od 8 do 12".
FROM_TO = re.compile(
    rf"(?<!\w)([Oo]d) {HOUR}(?::00)? do {HOUR}(?::00)?(?=\s*$|[,;!?)](?!\d)|\.(?:\s|$)| (?:i|a|ale|lub|w|we|na|"
    rf"u|z|bo|jest|"
    rf"jestem|jesteśmy|mam|mamy|pracuj\w+|będę|będzie|tylko|codziennie|rano|oprócz|bez|po|przy|{WEEK}|{MONTHS})(?!\w))"
)
AT_WORK = re.compile(
    rf"(?i)(?<!\w)(?:{WEEK}|lekarz|dentyst\w+|jestem|będę|będzie|będziemy|pracuj\w+|pracy|praca|czynn\w+|otwart\w+|"
    r"przyjmuj\w+|dyżur\w*|zapraszam\w*|dostępn\w+|jutro|dziś|dzisiaj|codziennie|zmian\w+|biuro|sklep|recepcja|"
    r"sekretariat|"
    r"kasa|gabinet\w*|poradni\w+|zajęci\w+|dzwoni\w+|zadzwoni\w+|szkole|przedszkol\w+|warsztat\w*|remont|"
    r"hałas\w*|wody|prądu)(?!\w)"
)
# "Odpisz do 12", "Paczka będzie między 10 a 14".
TILL = re.compile(
    rf"(?i)(?<!\w)((?:odpisz|odpowiedz|daj znać|przyjd\w+|przyjedź|przyjad\w+|bądź|będę|wróc\w+|wracam|zdąż\w*|"
    rf"skończ\w+|"
    rf"kończ\w+|(?:nie)?czynn\w+|otwart\w+|zamknięt\w+|(?:za|wy)meldowani\w+|śniadani\w+|obiad\w*|przyjęci\w+|"
    rf"cisza nocna|"
    rf"wejście|sprzedaż|pracuj\w+|śpi\w*|czeka\w+|siedz\w+|zostan\w+|odbi\w+|oddaj|wyśl\w+|"
    rf"potwierdź\w*)(?: {SMALL}+){{0,3}} "
    rf"(?:do|od|po)) ([5-9]|1\d|2[0-4])(?=\s*$|[,;!?)](?!\d)|\.(?:\s|$)| (?:rano|wieczorem|w|bo|a|i|jutro|dziś)(?!\w))"
)
BETWEEN = re.compile(
    r"(?<!\w)([Mm]iędzy|[Pp]omiędzy) ([5-9]|1\d|2[0-4])(?:[:.]00)? a ([5-9]|1\d|2[0-4])(?:[:.]00)?"
    r"(?=\s*$|[,;!?)](?!\d)|\.(?:\s|$)| (?:rano|wieczorem|w|na|u|bo|jutro|dziś|po|przed)(?!\w))"
)
OF_DAY = re.compile(
    rf"(?i)(?<!\w)(?:{WEEK}|jutro|dziś|dzisiaj|paczk\w+|kurier\w*|będ\w+|przyj\w+|spotka\w+|wizyt\w+|dzwoni\w*|"
    rf"zadzwoni?\w*|"
    r"wpad\w+|odbi\w+|dostaw\w*|przerw\w+|wróc\w+|jestem|cisz\w+|godzin\w*)(?!\w)"
)
AGE = re.compile(
    r"(?i)(?<!\w)(?:wiek\w*|dzie(?:ci|cko|cka|ciom)|mam?|miał\w*|kobiet\w+|mężczyzn\w+|pan|pani|syn\w*|córk\w+|"
    r"uczeń|uczni\w+|"
    r"chłop\w+|dziewczyn\w+|urodz\w+|osob\w+|osób|pies|psa|kot\w*|emeryt\w*|brat\w*|siostr\w+|wnu\w+|"
    r"seniorz\w*)(?!\w)[^.!?\n]{0,25}$"
)
LETTERS = {"a": "a", "b": "be", "c": "ce", "d": "de", "e": "e", "f": "ef", "g": "gie", "h": "ha"}
CLASS_CASES = {
    "klasa": "",
    "klasy": "genitive",
    "klas": "genitive",
    "klasie": "locative",
    "klasach": "locative",
    "klasę": "accusative",
    "klasą": "instrumental",
    "klasami": "instrumental",
}
CLASS_AFTER = {
    **dict.fromkeys(("z", "ze", "do", "od", "dla", "u"), "klasy"),
    **dict.fromkeys(("w", "we", "o", "po", "przy"), "klasie"),
    **dict.fromkeys(("na", "przez"), "klasę"),
}
PUPILS = re.compile(
    r"(?i)(?<!\w)(?:uczni\w+|uczeń|uczennic\w+|rodzic\w*|dzieci|wychowawc\w+|zebrani\w+|lekcj\w+|plan\w*|"
    r"wycieczk\w+|sala|"
    r"książk\w+|podręcznik\w*|podręczniki|zeszyt\w*|sprawdzian\w*|matematyk\w+|absolwen\w+|program\w*) $"
)
CLASS = re.compile(
    r"(?<!\w)(?P<word>[Kk]l\.|[Kk]las(?:a|y|ie|ę|ą|ach|ami)?) ?(?P<list>[1-8] ?[a-hA-H]?(?!\w)(?:(?:, ?| i | "
    r"oraz | lub | a )"
    r"[1-8] ?[a-hA-H](?!\w))*)(?![.,:]\d| ?[-–/] ?\w| ?(?:zł|os|szt|pkt)(?!\w))"
)
BARE_CLASS = re.compile(
    r"(?<!\w)((?:[WwZzUu]|[Dd]o|[Dd]la|[Oo]d|uczni\w+|rodzic\w+) )([1-8])([a-f])(?![\w/]|[.,-]\w| ?\d)"
)
NO_CLASS = re.compile(
    r"(?i)(?<!\w)(?:ul\.|ulic|mieszk|blok|klat|adres|sal[aęi]|pok|bram|peron|lokal|§|pkt|art|ust|zał|wersj|grup)"
)
SCHOOL = re.compile(
    r"(?i)szko[łl]|lekcj|ucz[neę]|rodzic|klas|wychowawc|nauczyciel|sprawdzian|kartkówk|wycieczk|zebrani|zbiórk"
)
GRADES = re.compile(
    r"(?i)ocen|dostał|matm|matem|polski|angiel|sprawdzian|kartkówk|klasów|test|szko[łl]|matur|średni|stopni|fizyk|chemi"
)
GRADE = re.compile(r"(?<![\w.,/-])([1-6])-(?=[,;!?)]|\.?\s*$|\. | (?:z|za|i|a|od|bo|w|to)(?!\w))")
ADDRESS = re.compile(
    r"(?<!\w)(?:(?i:ul|al|os|pl|bl)\.|[Uu]lic\w|[Oo]siedl\w|[Aa]lej\w|[Bb]lok\w*|[Kk]lat\w+|[Aa]dres|\d\d-\d{3})"
)
MR = re.compile(
    rf"(?<!\w)(?<!\{{ )(?<!\d )(?<![XVI] )(?:(?P<word>{WORD}) )?p\. ?(?P<name>{CAPITAL}{SMALL}+(?:-{CAPITAL}{SMALL}+)?"
    rf"(?: {CAPITAL}{SMALL}+(?:-{CAPITAL}{SMALL}+)?)?|(?:dyrektor|doktor|kierowni|profesor|prezes|dr|mgr|inż)\w*)"
)
MEN = {
    "Jerzy",
    "Antoni",
    "Ignacy",
    "Kuba",
    "Barnaba",
    "Wójcik",
    "Andrzej",
    "Maciej",
    "Bartłomiej",
    "Matiej",
    "Siergiej",
}
# Each in the nominative, the genitive, the dative, the instrumental and the locative.
RANKS = {
    short: [one, *(one[: len(one) - cut] + end for end in ends.split())]
    for short, one, cut, ends in (
        ("bp", "biskup", 0, "a owi em ie"),
        ("abp", "arcybiskup", 0, "a owi em ie"),
        ("kard", "kardynał", 0, "a owi em e"),
        ("płk", "pułkownik", 0, "a owi iem u"),
        ("ppłk", "podpułkownik", 0, "a owi iem u"),
        ("mjr", "major", 0, "a owi em ze"),
        ("kpt", "kapitan", 0, "a owi em ie"),
        ("sierż", "sierżant", 1, "ta towi tem cie"),
        ("mec", "mecenas", 0, "a owi em ie"),
        ("adw", "adwokat", 1, "ta towi tem cie"),
        ("dyr", "dyrektor", 0, "a owi em ze"),
        ("o", "ojciec", 4, "ca cu cem cu"),
    )
}
RANKED = re.compile(
    rf"(?<![\w.])(?<!\d )(?:(?P<word>{WORD}) )?(?P<short>[Bb]p\.?|[Aa]bp\.?|p?płk\.?|Płk\.?|[Mm]jr\.?|(?:[Kk]ard|"
    rf"[Kk]pt|[Ss]ierż|[Mm]ec|"
    rf"[Aa]dw|[Dd]yr|o)\.) (?P<name>{CAPITAL}{SMALL}+(?: {CAPITAL}{SMALL}+(?:-{CAPITAL}{SMALL}+)?)?)"
)
OF_ONE = {"od", "do", "dla", "u", "bez", "obok", "oprócz", "około", "wobec", "według"}
# After "1" the count agrees with the noun: "1 cebula".
FEMININE = (
    r"(?:cebul|cytryn|marchew|papryk|łyż|szklan|kost|pacz|pusz|pietrusz|pomarańcz|limon|grusz|śliw|butel|toreb|"
    r"osob|godzin|"
    r"minut|sztuk|sypial|łazien|kuchni|kaw|herbat|buł|pizz|zup|waliz|torb|szuflad|szaf|lamp|książ|koszul|bluz|"
    r"kurt|porcj|krom|"
    r"gałąz|głów|lask|szczypt|tablicz|dob|rat|saszet|tablet|kapsuł|kropl|czekolad|śmietan|karton?k|stron|sukien|"
    r"czap|płyt|"
    r"półk|stop|rolk|sałat|kiełbas|szynk|przyczep|umow|wiadomoś|noc|wiz)"
)
FEW_FEMININE = (
    r"godziny|minuty|sekundy|osoby|sztuki|łyżki|łyżeczki|szklanki|krople|tabletki|kapsułki|strony|porcje|noce|"
    r"doby|książki|"
    r"rundy|cebule|kostki|paczki|butelki|marchewki|kromki|garście|klasy|oferty|próby|wizyty|wersje|pary|raty"
)
FEW_OTHER = (
    r"dni|lata|miesiące|tygodnie|razy|miejsca|kilogramy|kilometry|metry|litry|złote|pokoje|stopnie|punkty|ząbki|"
    r"plasterki|"
    r"jajka|jabłka|ziemniaki|pomidory|ogórki|kawałki|krzesła|bilety|dzieciaki|odcinki|zdania|zadania|pytania|"
    r"zdjęcia|piwa|"
    r"kieliszki|kubki|zestawy|semestry|kwartały|etapy|egzemplarze"
)
ORDER = {
    "polsk": "polski",
    "pol": "polski",
    "ang": "angielski",
    "niem": "niemiecki",
    "hiszp": "hiszpański",
    "fr": "francuski",
    "franc": "francuski",
    "ros": "rosyjski",
    "wł": "włoski",
    "łac": "łaciński",
    "obc": "obcy",
    "ukr": "ukraiński",
}
LANGUAGE = re.compile(
    rf"(?<!\w)(?:(?P<word>{WORD}) )?(?P<j>[Jj]|[Jj]ęz)\. ?(?P<which>(?:polski|angielski|niemiecki|hiszpański|francuski|"
    rf"rosyjski|włoski|łaciński|obcy|ukraiński|migowy)(?:ego|emu|m)?|obc(?:ego|ych|ym)|(?:{'|'.join(ORDER)})\.)(?!\w)"
)
LANGUAGE_OF = {
    **dict.fromkeys(
        (
            "z",
            "do",
            "od",
            "lekcja",
            "lekcje",
            "lekcji",
            "nauka",
            "nauki",
            "kurs",
            "kursy",
            "nauczyciel",
            "nauczycielka",
            "korepetycje",
            "test",
            "zeszyt",
            "egzamin",
            "matura",
            "sprawdzian",
            "podręcznik",
            "znajomość",
        ),
        "genitive",
    ),
    **dict.fromkeys(("w", "o", "po"), "locative"),
}
OF_ENGLISH = re.compile(
    r"(?<!\w)((?i:kurs\w*|lekcj\w+|nauk\w+|nauczyciel\w*|korki z|korepetycje z|zajęcia z|sprawdzian z|kartkówka "
    r"z|test z|"
    r"matura z|zeszyt do|książka do|ćwiczenia z|egzamin z|grupa|konwersacje z)) (ang|niem|hiszp|fr|franc|ros|wł|"
    r"pol)\.(?!\w)"
)
PLURALS = {
    "zad": ("zadania", "zadań", "zadaniach"),
    "ćw": ("ćwiczenia", "ćwiczeń", "ćwiczeniach"),
    "str": ("strony", "stron", "stronach"),
    "s": ("strony", "stron", "stronach"),
    "rozdz": ("rozdziały", "rozdziałów", "rozdziałach"),
    "poz": ("pozycje", "pozycji", "pozycjach"),
    "pyt": ("pytania", "pytań", "pytaniach"),
    "rys": ("rysunki", "rysunków", "rysunkach"),
    "lekc": ("lekcje", "lekcji", "lekcjach"),
}
SEVERAL = re.compile(
    rf"(?<!\w)(?:(?P<word>{WORD}) )?(?P<short>(?i:{'|'.join(PLURALS)}))\. ?(?P<list>\d{{1,3}}(?:, ?\d{{1,3}})*"
    r"(?: i | oraz | lub |, ?)\d{1,3})(?![\w%]|[.,:/]\d| ?(?:zł|szt|os|kg)(?!\w))"
)
NUMBER = re.compile(
    rf"(?<!\w)(?:(?P<word>{WORD}) )?(?P<short>[Nn]r\.?) ?(?:(?P<roman>[IVX]+)(?!\w)|(?=\d|{SMALL}{{2}}))"
)
NUMBER_IN = {
    **dict.fromkeys(("pod", "za", "przed", "nad"), "numerem"),
    **dict.fromkeys(("do", "od", "bez", "według"), "numeru"),
    **dict.fromkeys(("w", "o", "przy"), "numerze"),
}
QUARTER = re.compile(
    rf"(?<!\w)(?:(?P<word>{WORD}) )?(?P<number>[1-4]\.?|I{{1,3}}|IV) ?(?:(?P<short>kw|poł|sem)\.(?=[ ,;)]|$)|"
    rf"(?P<bare>kw)(?= \d{{4}}))"
)
QUARTERS = {
    "kw": ("masculine", "kwartał", "kwartału", "kwartale"),
    "sem": ("masculine", "semestr", "semestru", "semestrze"),
    "poł": ("feminine", "połowa", "połowy", "połowie"),
}
PLACE = {
    **dict.fromkeys(("w", "we", "po"), "locative"),
    **dict.fromkeys(("z", "od", "do", "koniec", "początek", "wyniki", "końca", "początku"), "genitive"),
}
FLOOR = re.compile(
    rf"(?<!\w)(?:(?P<word>{WORD}) )?(?<![\w.,/-])(?P<number>[1-9]\d?|[IVX]+)\.? ?(?P<short>p|pięt)\.(?=[,;)]|"
    rf"\s*$|\s+(?:bez|z|w|"
    r"od|bl|blok|po|pok|na|jest|do|i|lub|m|kl)(?!\w))"
)
NOUNS = (
    (
        "kr|kropl",
        "feminine",
        "kropla|kropli|kropli|kroplę|kroplą|kropli|krople|kropli|kroplom|krople|kroplami|kroplach",
    ),
    (
        "szkl",
        "feminine",
        (
            "szklanka|szklanki|szklance|szklankę|szklanką|szklance|szklanki|szklanek|szklankom|szklanki|"
            "szklankami|szklankach"
        ),
    ),
    ("łyżk|łyż", "feminine", "łyżka|łyżki|łyżce|łyżkę|łyżką|łyżce|łyżki|łyżek|łyżkom|łyżki|łyżkami|łyżkach"),
    (
        "łyżecz",
        "feminine",
        (
            "łyżeczka|łyżeczki|łyżeczce|łyżeczkę|łyżeczką|łyżeczce|łyżeczki|łyżeczek|łyżeczkom|łyżeczki|"
            "łyżeczkami|łyżeczkach"
        ),
    ),
    (
        "sasz",
        "feminine",
        (
            "saszetka|saszetki|saszetce|saszetkę|saszetką|saszetce|saszetki|saszetek|saszetkom|saszetki|"
            "saszetkami|saszetkach"
        ),
    ),
    (
        "op|opak",
        "neuter",
        (
            "opakowanie|opakowania|opakowaniu|opakowanie|opakowaniem|opakowaniu|opakowania|opakowań|"
            "opakowaniom|opakowania|opakowaniami|opakowaniach"
        ),
    ),
    (
        "but",
        "feminine",
        "butelka|butelki|butelce|butelkę|butelką|butelce|butelki|butelek|butelkom|butelki|butelkami|butelkach",
    ),
    ("porc", "feminine", "porcja|porcji|porcji|porcję|porcją|porcji|porcje|porcji|porcjom|porcje|porcjami|porcjach"),
    (
        "egz",
        "masculine",
        (
            "egzemplarz|egzemplarza|egzemplarzowi|egzemplarz|egzemplarzem|egzemplarzu|egzemplarze|egzemplarzy|"
            "egzemplarzom|egzemplarze|egzemplarzami|egzemplarzach"
        ),
    ),
    (
        "kpl",
        "masculine",
        (
            "komplet|kompletu|kompletowi|komplet|kompletem|komplecie|komplety|kompletów|kompletom|komplety|"
            "kompletami|kompletach"
        ),
    ),
    (
        "st",
        "masculine",
        "stopień|stopnia|stopniowi|stopień|stopniem|stopniu|stopnie|stopni|stopniom|stopnie|stopniami|stopniach",
    ),
)
NOUN_CASES = {
    **dict.fromkeys(("od", "do", "dla", "bez", "około", "ok", "koło", "powyżej", "poniżej", "z", "ze"), "genitive"),
    **dict.fromkeys(("w", "we", "przy"), "locative"),
    **dict.fromkeys(("po", "na", "za", "przez", "co", "ponad"), "accusative"),
}
HALVES = {"half": "pół", "masculine": "półtora", "neuter": "półtora", "feminine": "półtorej"}
UNITS_OF_AGE = {"genitive": "lat", "": ("lata", "lat")}


class Messages:
    def __init__(self, language: Language) -> None:
        self.language = language
        # "2 kr." and "180 st.", but "5 st. sierż." and "2 op. mocy" are something else.
        self.nouns = slavic.Counted(language, NOUNS, NOUN_CASES, HALVES, "genitive")
        self.said = slavic.spoken(language, self._table())

    def read(self, text: str) -> str:
        """The text with its short forms, days and hours in words."""
        text = RANKED.sub(self._ranked, MR.sub(self._person, text))
        text = NUMBER.sub(self._number, self.said(self._weekdays(text)))
        if re.search(r"\d|(?<!\w)[IVX]+ ", text):
            text = self._numbers(text)
        return text

    def _table(self) -> list:
        """What stands for the same words wherever it is, with its numbers in one case."""
        few = {FEW_FEMININE: "feminine", FEW_OTHER: "masculine"}
        no_case = r"(?<![\w.,/:-])(?<!od )(?<!do )(?<!ok\. )(?<!około )(?<!z )(?<!dla )(?<!po )(?<!bez )(?<!\d )"
        return [
            (r"(?<=\d) ?st\. ?C(?!\w)", "°C"),
            # The full stop of a unit before the next number: "1 tabl. 3 x dz.".
            (r"(\d ?(?:tabl|kaps|szt|godz|min|tyg|mies|os|op))\.(?= \d)", "{1}"),
            (r"(?<!\w)([Ll])ek\. med\.", "{1}ekarz medycyny"),
            (r"(?<!\w)([Ll])ek\. (?:dent|stom)\.", "{1}ekarz dentysta"),
            (r"(?<!\w)([Ll])ek\. wet\.", "{1}ekarz weterynarii"),
            (r"(?<!\w)(?<!\d )s\. (?=[A-Z][a-ząćęłńóśźż]+(?:a|ia)(?!\w))", "siostra "),
            (r"(?<!\w)(?<!\d )s\. (?=[A-Z][a-ząćęłńóśźż]+[yi](?!\w))", "siostry "),
            (r"(?<!\w)[śŚ]\.? ?p\. ?(?=[A-ZŁŚŻ])", "świętej pamięci "),
            (r"(?<!\w)Sz\. ?P\.(?!\w)", "Szanowni Państwo"),
            # Schools.
            (r"(?<!\w)([Rr]ok) szk\.", "{1} szkolny"),
            (r"(?<!\w)(w|po) (roku) szk\.", "{1} {2} szkolnym"),
            (r"(?<!\w)([Rr]oku) szk\.", "{1} szkolnego"),
            (r"(?<!\w)([Rr]ok) akad?\.", "{1} akademicki"),
            (r"(?<!\w)(w) (roku) akad?\.", "{1} {2} akademickim"),
            (r"(?<!\w)([Rr]oku) akad?\.", "{1} akademickiego"),
            (r"(?<!\w)[Ss]zk\. (?=[Pp]odst|[Śś]redni|[Mm]uz)", "szkoła "),
            (r"(?<=zkoła )[Pp]odst\.", "podstawowa"),
            (r"(?<!\w)[Pp]w\.? (?=św|Św|NMP|[A-Z])", "pod wezwaniem "),
            (
                r"(?<!\w)(klas) ([1-8]|I{1,3}|IV|VI{0,3}) ?[-–] ?([1-8]|I{1,3}|IV|VI{0,3})(?![\w/-]|[.,]\d)",
                "{1} od {2:ordinal feminine genitive} do {3:ordinal feminine genitive}",
            ),
            (r"(?<!\w)(\d{1,2})\. ?r\. ?ż\.?(?!\w)", "{1:ordinal masculine genitive} roku życia"),
            # How often.
            (r"(?<=\dx )dz\.", "dziennie"),
            (r"(?<=\d x )dz\.", "dziennie"),
            (r"(?<=razy )dz\.", "dziennie"),
            (
                r"(?<!\w)(w(?: (?:tym|przyszłym|zeszłym|następnym|ubiegłym|każdym|jednym))?) tyg\.?(?!\w)",
                "{1} tygodniu",
            ),
            (
                r"(?<!\w)(w(?: (?:tym|przyszłym|zeszłym|następnym|ubiegłym|każdym|jednym))?) mies\.?(?!\w)",
                "{1} miesiącu",
            ),
            (r"(?<!\w)(na|co) tydz\.?(?!\w)", "{1} tydzień"),
            (r"(?<!\w)(na|co) mies\.?(?!\w)", "{1} miesiąc"),
            (
                r"(?<!\w)([Dd]ni|dniach|dnia) rob\.",
                lambda m: f"{m[1]} {'roboczego' if m[1] == 'dnia' else 'roboczych'}",
            ),
            (r"(?<!\w)(\w+) nast\. (dnia|tygodnia|miesiąca|roku)", "{1} następnego {2}"),
            # Medicine, goods and work.
            (r"(?<!\w)(dawk[ai]) przyp\.", "{1} przypominająca"),
            (r"(?<!\w)(dawk[ęi]) przyp\.", "{1} przypominającą"),
            (
                r"(?<!\w)([Ss]tan|[Ss]tanie) (?:bdb|b\. ?db)\.?(?!\w)",
                lambda m: f"{m[1]} bardzo {'dobrym' if m[1].endswith('ie') else 'dobry'}",
            ),
            (
                r"(?<!\w)([Ss]tan|[Ss]tanie) db\.?(?!\w)",
                lambda m: f"{m[1]} {'dobrym' if m[1].endswith('ie') else 'dobry'}",
            ),
            (r"(?<!\w)([Oo]dbiór) os\.", "{1} osobisty"),
            (r"(?<!\w)(?<!\d )([Rr])\. ?(?=\d{2,3}(?![\d/]|[.,]\d))", lambda m: f"{m[1]}ozmiar "),
            (r"(?<!\w)([Uu]mowa) o pr\.", "{1} o pracę"),
            (r"(?<!\w)([Tt]el)\. sł(?:uż)?\.", "{1}efon służbowy"),
            (r"(?<!\w)([Tt]el)\. dom\.", "{1}efon domowy"),
            (r"(?<!\w)[Dd]z\. ?(?=\d+ ?(?:m|ar|ha)|bud|nr|roln|rekr)", "działka "),
            (r"(?<=działka )bud\.", "budowlana"),
            (r"(?<!\w)([Mm])ieszk\. (?=\d|na )", "{1}ieszkanie "),
            (r"(?<!\w)([Gg])r\. (?=[A-Z](?!\w)|\d)", "{1}rupa "),
            (r"(?<!\w)([Ss])-ka(?!\w)", "{1}półka"),
            (r"(?<!\w)sp\. ?k\.(?!\w)", "spółka komandytowa"),
            (r"(?<!\w)sp\. ?j\.(?!\w)", "spółka jawna"),
            (r"(?<!\w)([Zz])ob\. (?:s|str)\. ?(?=\d)", "{1}obacz stronę "),
            (r"(?<!\w)k\. ?(?=[A-ZŁŚŻ][a-ząćęłńóśźż]+(?:a|y|i|ia|owa)(?!\w))", "koło "),
            (r"(?<!\w)([Pp])ocz\. (?=[XVI\d])", lambda m: f"{m[1]}ocząt{'ku' if self._after_na(m) else 'ek'} "),
            (r"(?<!\w)([Kk])on\. (?=[XVI\d])", lambda m: f"{m[1]}on{'cu' if self._after_na(m) else 'iec'} "),
            (r"(?<!\w)do neg\.", "do negocjacji"),
            (r"(?<!\w)(?<!\d )([Kk])pl\. (?=\d|[a-z])", "{1}omplet "),
            (r"(?<=, )r\. ?(?=(?:19|20)\d\d(?!\d))", "rok "),
            (r"(?<!\w)(?<!\d )([Rr])\. ?(?=\d{2,3}/\d{2,3}(?!\d))", "{1}ozmiar "),
            (r"(?<=\d )m-ce(?!\w)", "miesiące"),
            (r"(?<=\d )m-cy(?!\w)", "miesięcy"),
            (r"(?<![\w.,/-])0 ?[-–] ?(\d{1,2}) (?=miesi|m-c|lat)", "0 do {1:count masculine genitive} "),
            (r"(?<=\bdo dwóch )miesiące|(?<=\bdo trzech )miesiące|(?<=\bdo czterech )miesiące", "miesięcy"),
            (r"(?<=(?:tabl|kaps)\. rano, )([1-9]) wiecz\w*\.?", "{1:count feminine } wieczorem"),
            (r"(?<=\d )wiecz\.", "wieczorem"),
            (r"(?<!\w)kl\. pier\w*", "klatki piersiowej"),
            (r"(?<!\w)([Uu])lg\.(?= |:)", "{1}lgowy"),
            (r"(?<!\w)([Nn])orm\.(?= ?\d|:)", "{1}ormalny"),
            (r"(?<!\w)(czas) (nie)?okr\.", "{1} {2}określony"),
            (
                r"(?<!\w)([Tt])el\. (?=(?:po|od|do|w|pod|kontaktowy|grzecznościowy|prywatny|wieczorem|rano)(?!\w))",
                "{1}elefon ",
            ),
            (r"(?<!\w)([Kk]ontakt) tel\.", "{1} telefoniczny"),
            (r"(?<!\w)([Ww])ew\. ?(?=\d)", "{1}ewnętrzny "),
            (r"(?<!\w)([Pp])rzyst\. ", "{1}rzystanek "),
            (r"(?<!\w)(w) zał\. (?=nr|\d)", "{1} załączniku "),
            (r"(?<!\w)([Zz])ał\. (?=nr|\d)", "{1}ałącznik "),
            (r"(?<!\w)([Ww]) l\. (?=\d)", "{1} latach "),
            (r"(?<!\w)([Zz]) l\. (?=\d)", "{1} lat "),
            (r"(?<!\w)([Ww]) (\d{1,4}) r\. ?p\. ?n\. ?e\.", "{1} {2:ordinal masculine locative} roku przed naszą erą"),
            (r"(?<!\w)(?:([Oo])k\.|([Oo])koło) (?=\d{1,4} r\. ?p?\.? ?n\. ?e)", lambda m: f"{m[1] or m[2]}koło "),
            (r"(?<!\w)(\d{1,4}) r\. ?p\. ?n\. ?e\.", "{1:ordinal masculine genitive} roku przed naszą erą"),
            (r"(?<!\w)([Ww]) (\d{1,4}) r\. ?n\. ?e\.", "{1} {2:ordinal masculine locative} roku naszej ery"),
            (r"(?<!\w)([Zz] okazji|od|do|po) (\d{1,3})\. ur\.", "{1} {2:ordinal plural genitive} urodzin"),
            (r"(?<!\w)(\d{1,3})\. ur\.", "{1:ordinal plural } urodziny"),
            (r"(?m)^Dot\.:? (?=[a-z])", "Dotyczy "),
            (r"(?<=Dotyczy )zam\.", "zamówienia"),
            (r"(?<=Dotyczy )fakt?\.", "faktury"),
            (r"(?<!\w)([Zz])am\. (?=nr|\d)", "{1}amówienie "),
            (r"(?<!\w)([Zz]) pow\. (?=[a-ząćęłńóśźż])", "{1} powodu "),
            (r"(?<!\w)(w|do|z) gab\. (?=[\d])", lambda m: f"{m[1]} gabine{'cie' if m[1] == 'w' else 'tu'} "),
            (r"(?<!\w)([Gg])ab\. (?=[a-ząćęłńóśźż])", "{1}abinet "),
            (r"(?<!\w)(w|z|do) lit\. ?(?=[a-z](?!\w))", lambda m: f"{m[1]} lite{'rze' if m[1] == 'w' else 'ry'} "),
            (r"(?<!\w)lit\. ?(?=[a-z](?!\w))", "litera "),
            (r"( l\. )(\d{1,2}) ?%", "{1}{2:count} procent"),
            (
                (
                    rf"(?<!\w)((?:ul|pl|al|os)\. {CAPITAL}\w+(?: {CAPITAL}\w+)?) (\d{{1,3}}) ?[-–] "
                    rf"?(\d{{1,3}})(?![\w-]|[.,:]\d)"
                ),
                "{1} {2:count}–{3:count}",
            ),
            (r"(?<!\w)c\.? ?d\. ?n\.(?!\w)", "ciąg dalszy nastąpi"),
            (r"(?<!\w)c\.? ?d\.(?= |$)", "ciąg dalszy"),
            (r"(?<!\w)jw\.", "jak wyżej"),
            (r"(?<!\w)([Pp])rawd\. ", "{1}rawdopodobnie "),
            (r"(?<!\w)([Ww])zgl\. ", "{1}zględnie "),
            (r"(?<!\w)([Ww])łaśc\. ", "{1}łaściciel "),
            (r"(?<!\w)([Aa])dr\.:? ", "{1}dres "),
            (r"(?<!\w)([Ww])ym\. ?(?=\d)", "{1}ymiary "),
            (r"(?<!\w)([Pp])oj\. ?(?=\d)", "{1}ojemność "),
            (r"(?<!\w)([Gg])rub\. ?(?=\d)", "{1}rubość "),
            (r"(?<!\w)(?<!\d )([Mm])in\. (?=(?:do|od|za|na|po|przez|co)(?!\w))", "{1}inimum "),
            (r"(?<!\w)(?<!\d )([Mm])a[xk]s?\. (?=(?:do|od|za|na|po|przez|co|o)(?!\w))", "{1}aksymalnie "),
            (
                (
                    r"(?<!\w)([Bb])\. (?=(?:dobr|ładn|mił|duż|mał|prosz|łatw|trudn|ciekaw|szybk|wysok|nisk|tani|"
                    r"drog|fajn|zimn|ciepł))"
                ),
                "{1}ardzo ",
            ),
            *(
                (rf"(?<!\w)(na|od) {short}\.(?![-\w])", lambda m, to=to, of=of: f"{m[1]} {to if m[1] == 'na' else of}")
                for short, to, of in (
                    ("p(?:ł|)n", "północ", "północy"),
                    ("p(?:ł|)d", "południe", "południa"),
                    ("wsch", "wschód", "wschodu"),
                    ("zach", "zachód", "zachodu"),
                )
            ),
            # Addresses.
            (r"(?<!\w)([Bb])l\. ?(?=\d|[A-Z](?!\w))", "{1}lok "),
            (r"(?<!\w)([Dd])om\. ?(?=\d)", "{1}omofon "),
            (r"(?<!\w)([Rr]ynek) Gł\.", "{1} Główny"),
            (r"(?<!\w)([Rr]ynku) Gł\.", "{1} Głównym"),
            (r"(?<!\w)([Dd]worzec) Gł\.", "{1} Główny"),
            (
                rf"(?<!\w)((?i:ul\.|ulic\w|al\.|alej\w|pl\.|plac\w*|os\.)) (\d{{1,2}})\.? ((?i:{MONTHS}))(?!\w)",
                lambda m: (
                    f"{m[1]} {self.language.capital(self.language.ordinal(int(m[2]), 'masculine', 'genitive'))} {m[3]}"
                ),
            ),
            (
                r"(?<!\w)(\d{1,3}[a-zA-Z])/(\d{1,4})(?![\w/]|[.,]\d)",
                lambda m: f"{m[1]} {self.language.unbent(int(m[2]))}",
            ),
            # Prices, signs and codes.
            (r"(?<=\d) ?zł ?/ ?(?=\d)", " zł za "),
            (r"(?<=\d) ?kcal ?/ ?porcj[aęi](?!\w)", " kcal na porcję"),
            (r"(?<=\d) ?kcal ?/ ?100 ?g(?!\w)", " kcal na 100 g"),
            (r"(?<!\w)(\d{1,4})#(\d{1,4})(?!\w)", "{1:count} krzyżyk {2:count}"),
            (r"(?<=\d )ar\.(?=[,;)]| [a-z])", "ar"),
            (r"(?<!\w)(M\d{1,2})[x×](\d{1,3})(?!\w)", "{1} na {2:count}"),
            (r"(?<!\w)S(\d\d)E(\d\d)(?!\w)", "sezon {1:count}, odcinek {2:count}"),
            # Counts that agree with their noun.
            *(
                (
                    rf"{no_case}(\d*(?<!1)[1-9]) ?[-–] ?([2-4]|[2-9][2-4]) (?=(?:{nouns})(?!\w))",
                    f"{{1:count {gender} }}–{{2:count {gender} }} ",
                )
                for nouns, gender in few.items()
            ),
            (
                rf"{no_case}(?<!w )(?<!• )1 (?=(?:{FEMININE})\w*(?:a|noc)(?!\w))",
                lambda m: "Jedna " if not ahead(m.string, m.start()).strip() else "jedna ",
            ),
            (
                (
                    r"(?<![\w.,/:-])(?<!\d )1 (?=(?:pracownik|kucharz|lekarz|elektryk|mechanik|kelner|"
                    r"magazynier|murarz|fryzjer|stolarz|"
                    r"człowiek|chłopak|pan|syn|gości|hydraulik|spawacz|opiekun|nauczyciel|operator|monter|"
                    r"pomocnik|ucznia?|kot|"
                    r"psa?|brat|kierownik|partner|przyjaciel|dorosłeg)[ao]?(?<=[ao])(?!\w))"
                ),
                "jednego ",
            ),
            (
                rf"(?<!\w)(?:({WORD}) )?((?:{DAY}\.?, )*){DAY}\.?( i | oraz | lub | albo ){DAY}\.? ({MONTHS})(?!\w)",
                self._some_days,
            ),
            (r"(?<!\w)([Oo]) 24(?:[:.]00)?(?=\s*$|[,;!?)]|\.(?:\s|$)| (?:i|w|na)(?!\w))", "{1} dwudziestej czwartej"),
            (
                r"(?<!\w)(lat(?:ach)?) (\d0)\.?( i | oraz | lub |, )(\d0)\.?(?=\s*$|[,;)]| [A-Z])",
                lambda m: (
                    f"{m[1]} {self._tens(m[2])}{m[3]}{self._tens(m[4])}"
                    + ("." if m[0].endswith(".") and re.match(r"\s*$|\s+[A-Z]", m.string[m.end() :]) else "")
                ),
            ),
            (
                rf"(?<!\w)([Zz]) {DAY}\.? na {DAY}\.? ({MONTHS})(?!\w)",
                "{1} {2:ordinal masculine genitive} na {3:ordinal masculine } {4}",
            ),
            (
                rf"(?<!\w)([Oo]d) {DAY}\.? do {DAY}\.? ({MONTHS})(?!\w)",
                "{1} {2:ordinal masculine genitive} do {3:ordinal masculine genitive} {4}",
            ),
            (
                rf"(?<!\w)([Mm]iędzy|[Pp]omiędzy) {DAY}\.? a {DAY}\.? ({MONTHS})(?!\w)",
                "{1} {2:ordinal masculine instrumental} a {3:ordinal masculine instrumental} {4}",
            ),
        ]

    def _some_days(self, found: re.Match[str]) -> str:
        """Say "zamknięte 1 i 3 maja" with both days in the genitive."""
        word = found[1] or ""
        if word.lower() in {"na", "za", "przed", "po", "między", "pomiędzy", "przez", "od", "w", "to", "jest"}:
            return found[0]
        days = re.sub(
            r"(\d+)\.?", lambda m: self.language.ordinal(int(m[1]), "masculine", "genitive"), found[0][len(word) :]
        )
        return f"{word}{days}" if found.string[: found.start()].strip() or word else self.language.capital(days)

    @staticmethod
    def _after_na(found: re.Match[str]) -> bool:
        return bool(re.search(r"(?<!\w)(?:[Nn]a|[Ww]|[Pp]o) $", ahead(found.string, found.start())))

    def _tens(self, number: str) -> str:
        return self.language.ordinal(int(number), "plural", "genitive")

    def _numbers(self, text: str) -> str:
        text = QUARTER.sub(self._quarter, text)
        text = FLOOR.sub(self._floor, text)
        text = LANGUAGE.sub(self._school_language, OF_ENGLISH.sub(self._of_english, text))
        text = SEVERAL.sub(self._several, text)
        text = self._ages(text)
        if re.search(r"\d ?st\.? ?(?:sierż|kapr|chor|asp|[XVI]|\d)|\dst(?! ?[.,])", text) is None:
            text = self.nouns.read(text)
        if ADDRESS.search(text):
            text = re.sub(r"(?<!\w)([Mm])\. ?(?=\d{1,3}(?!\d|[.,]\d))", lambda m: f"{m[1]}ieszkanie ", text)
            text = re.sub(
                r"(?<!\w)([Kk])l\. ?([1-9]|I{1,3}|IV|V)(?![\w-])",
                lambda m: f"{m[1]}latka {self.language.ordinal(self._value(m[2]), 'feminine', '')}",
                text,
            )
        text = CLASS.sub(self._class, text)
        if SCHOOL.search(text) or not NO_CLASS.search(text):
            text = BARE_CLASS.sub(lambda m: f"{m[1]}{self._class_name(m[2] + m[3], self._class_case(m[1]))}", text)
        if GRADES.search(text):
            text = GRADE.sub(r"\1 minus", text)
        return self._clocks(self._days(CLOCKS.sub(self._chain, text)))

    @staticmethod
    def _value(number: str) -> int:
        number = number.rstrip(".")
        return int(number) if number.isdigit() else from_roman(number)

    # Persons.

    def _person(self, found: re.Match[str]) -> str:
        """Say "z p. Kowalską" as "z panią Kowalską": the ending of the name tells who it is and the case."""
        word, name = found["word"] or "", found["name"]
        said = self._mr(word.lower(), name)
        if not said:
            return found[0]
        said = said if found.string[: found.start()].strip() or word else self.language.capital(said)
        return f"{word}{' ' if word else ''}{said} {name}"

    @staticmethod
    def _mr(word: str, name: str) -> str:
        last = name.rsplit(maxsplit=1)[-1]
        if last[0].islower():
            # "z p. dyrektor": only a woman's title does not bend.
            bent = next((mr for end, mr in (("owi", "panu"), ("em", "panem"), ("a", "pana")) if last.endswith(end)), "")
            if bent and last != "dyrektorka":
                return bent
            if word in {"z", "do", "od", "u", "dla", "o"} and last not in {"dr", "mgr", "inż"}:
                return "panią" if word == "z" else "pani"
            return "pan" if last not in {"dr", "mgr", "inż"} and not word else ""
        if name in MEN or last in MEN:
            return "pan"
        for ending, said in (
            ("iego", "pana"),
            ("ego", "pana"),
            ("emu", "panu"),
            ("owi", "panu"),
            ("ów", "państwa"),
            ("ich", "państwa"),
            ("ymi", "państwem"),
            ("imi", "państwem"),
            ("ami", "państwem"),
            ("owie", "państwo"),
            ("scy", "państwo"),
            ("em", "panem"),
            ("im", "panem"),
            ("ym", "panem"),
            ("ą", "panią"),
            ("ę", "panią"),
            ("ej", "pani"),
            ("u", "panu"),
        ):
            if last.endswith(ending):
                return said
        if re.search(r"(?:[scd]z?ki|[bcdfghjklłmnprstwzńśćźż]|o)$", last):
            return "pan"
        if last.endswith("a"):
            # "Dla p. Nowaka" is a man, "od p. Kowalska" nobody's words.
            woman = last.endswith(("ska", "cka", "dzka", "wa", "na", "ia", "la"))
            return "pani" if not word or (woman and word not in OF_ONE) else "pana" if word in OF_ONE else ""
        return "pani" if last.endswith(("i", "y", "e")) else ""

    def _ranked(self, found: re.Match[str]) -> str:
        """Say "z kpt. Nowakiem" as "z kapitanem Nowakiem"."""
        word, name = found["word"] or "", found["name"]
        man = self._mr(word.lower(), name)
        forms = RANKS[found["short"].lower().rstrip(".")]
        case = {"pana": 1, "panu": 2, "panem": 3}.get(man, 0)
        if case == 2 and word.lower() in {"o", "w", "przy", "po"}:
            case = 4
        if man.startswith("pani") and word.lower() in OF_ONE and len(forms) > 5:
            case = 1
        said = forms[case]
        begins = found["short"][0].isupper() or not (word or found.string[: found.start()].strip())
        return f"{word}{' ' if word else ''}{self.language.capital(said) if begins else said} {name}"

    def _weekdays(self, text: str) -> str:
        """The short names of days before a number, whose full stop ends no sentence: "we wt. i czw. 16.15"."""

        def two(found: re.Match[str]) -> str:
            return f"{found[1]} {self._weekday(found[2], 'w')}{found[3]}{self._weekday(found[4], 'w')}"

        text = re.sub(rf"(?<!\w)([Ww]e?|[Nn]a) ({DAYS})\.?( i | lub | albo | oraz )({DAYS})\.(?= \d)", two, text)
        listed = (
            rf"(?<![\w.])(?:([Ww]e?|[Nn]a) )?({DAYS}\.?(?:(?:, | i | oraz |/){DAYS}\.?)+)(?= ?(?:\d|od|o|w|:|-|–|$))"
        )
        text = re.sub(
            listed,
            lambda m: (
                f"{m[1] + ' ' if m[1] else ''}"
                + re.sub(rf"({DAYS})\.?", lambda d: self._weekday(d[1], (m[1] or "").lower()), m[2])
            ),
            text,
        )
        text = re.sub(
            rf"(?<![\w.])(?<![-–])(?<![-–] )(?<!w )(?<!we )(?<!na )({DAYS})\.?(?= \d{{1,2}}[:.][0-5]\d(?!\d| "
            rf"?(?:cm|mm|m)(?!\w)))",
            lambda m: self._weekday(m[1], ""),
            text,
        )
        return re.sub(
            rf"(?<![\w.])((?:[Ww]e?|[Nn]a|[Oo]d|[Dd]o|[Zz]|[Pp]o) )?(?<![-–])(?<![-–] )({DAYS})\.(?= \d)(?! \d+ "
            rf"?[-–] ?(?:{DAYS}))",
            lambda m: f"{m[1] or ''}{self._weekday(m[2], (m[1] or '').strip().lower())}",
            text,
        )

    def _weekday(self, short: str, word: str) -> str:
        week = self.language.everyday["week"]
        at = next(n for n, shorts in enumerate(week["short"]) if short.lower() in shorts.split("|"))
        name = week["in_names" if word in {"w", "we", "na"} else "of_names" if word else "names"][at]
        return self.language.capital(name) if short[0].isupper() else name

    # Words with numbers.

    def _number(self, found: re.Match[str]) -> str:
        word = found["word"] or ""
        said = NUMBER_IN.get(word.lower(), "numer")
        said = self.language.capital(said) if found["short"][0] == "N" else said
        roman = self.language.unbent(from_roman(found["roman"])) if found["roman"] else ""
        return f"{word}{' ' if word else ''}{said} {roman}"

    def _quarter(self, found: re.Match[str]) -> str:
        word = found["word"] or ""
        short = found["short"] or found["bare"]
        gender, *forms = QUARTERS[short]
        case = PLACE.get(word.lower(), "")
        noun = forms[("", "genitive", "locative").index(case)]
        if short == "poł" and word.lower() in {"za", "na", "przez"}:
            case, noun = "accusative", "połowę"
        said = self.language.ordinal(self._value(found["number"]), gender, case)
        said = said if word or found.string[: found.start()].strip() else self.language.capital(said)
        stop = "." if found["short"] and not found.string[found.end() :].strip() else ""
        return f"{word}{' ' if word else ''}{said} {noun}{stop}"

    def _floor(self, found: re.Match[str]) -> str:
        word = found["word"] or ""
        case, noun = {"na": ("locative", "piętrze"), "z": ("genitive", "piętra"), "do": ("genitive", "piętra")}.get(
            word.lower(), ("", "piętro")
        )
        said = self.language.ordinal(self._value(found["number"]), "neuter", case)
        if not said:
            return found[0]
        said = said if word or found.string[: found.start()].strip() else self.language.capital(said)
        stop = "." if not found.string[found.end() :].strip() else ""
        return f"{word}{' ' if word else ''}{said} {noun}{stop}"

    def _school_language(self, found: re.Match[str]) -> str:
        word, which = found["word"] or "", found["which"]
        if which.endswith("."):
            case = LANGUAGE_OF.get(word.lower(), "")
            which = self._bent(ORDER[which[:-1]], case)
        elif which.endswith("ego"):
            case = "genitive"
        elif which.endswith("m"):
            case = "locative" if word.lower() in {"w", "o", "po"} else "instrumental"
        else:
            case = ""
        noun = {"": "ęzyk", "genitive": "ęzyka", "locative": "ęzyku", "instrumental": "ęzykiem"}[case]
        noun = "ęzyków" if which == "obcych" else noun
        return f"{word}{' ' if word else ''}{found['j'][0]}{noun} {which}"

    @staticmethod
    def _bent(which: str, case: str) -> str:
        return (
            which + {"": "", "genitive": "ego", "locative": "m"}[case]
            if which != "obcy" or case != "genitive"
            else "obcego"
        )

    def _of_english(self, found: re.Match[str]) -> str:
        return f"{found[1]} {self._bent(ORDER[found[2]], 'genitive')}"

    def _several(self, found: re.Match[str]) -> str:
        word, short = found["word"] or "", found["short"]
        form = {"locative": 2, "genitive": 1}.get(LANGUAGE_OF.get(word.lower(), "") if word.lower() != "po" else "", 0)
        noun = PLURALS[short.lower()][form]
        numbers = re.sub(r"\d+", lambda m: self.language.unbent(int(m[0])), found["list"])
        return f"{word}{' ' if word else ''}{noun[0].upper() + noun[1:] if short[0].isupper() else noun} {numbers}"

    def _ages(self, text: str) -> str:
        """The years of people: "Córka ma 5 l.", "Kobieta, l. 45"."""

        def years(found: re.Match[str]) -> str:
            if not AGE.search(ahead(text, found.start())):
                return found[0]
            number = int(found[2])
            few = number % 10 in {2, 3, 4} and number not in {12, 13, 14} and not found[1]
            stop = "." if re.match(r"\s*$|\s+[A-ZŁŚŻ]", text[found.end() :]) else ""
            return f"{found[1] or ''}{found[2]} {'lata' if few else 'lat'}{stop}"

        text = (
            re.sub(
                r"(?<![\w.,/:])(\d{1,2} ?[-–] ?)?(\d{1,2}) ?l\.(?! ?(?:wod|mlek|sok|piw|win|olej|benz|pal|farb|"
                r"mocz|krwi|płyn|pojem|zup))",
                years,
                text,
            )
            if "l." in text
            else text
        )
        return re.sub(r"(?<=[,(] )l\. ?(\d{2})(?!\d|[.,]\d)", lambda m: f"lat {self.language.unbent(int(m[1]))}", text)

    # Classes of a school.

    def _class_case(self, word: str) -> str:
        return CLASS_CASES[CLASS_AFTER.get(word.strip().lower(), "klasy")]

    def _class_name(self, name: str, case: str) -> str:
        letter = LETTERS.get(name[1:].strip().lower(), "")
        return f"{self.language.ordinal(int(name[0]), 'feminine', case)}{' ' if letter else ''}{letter}"

    def _class(self, found: re.Match[str]) -> str:
        """Say "Uczniowie kl. 4a i 5c" as "klasy czwartej a i piątej ce"."""
        word, before = found["word"].lower(), ahead(found.string, found.start())
        if word == "kl.":
            asks = re.search(r"(\w+) $", before)
            word = CLASS_AFTER.get(asks[1].lower(), "") if asks else ""
            word = word or ("klasy" if PUPILS.search(before) else "klasa")
        case = CLASS_CASES[word]
        names = re.sub(r"[1-8] ?[a-hA-H]?(?!\w)", lambda m: self._class_name(m[0], case), found["list"])
        return f"{self.language.capital(word) if found['word'][0] == 'K' else word} {names}"

    # Days and hours.

    def _day(self, day: str, month: str, case: str = "genitive") -> str:
        return f"{self.language.ordinal(int(day), 'masculine', case)} {self.language.months[int(month) - 1]}"

    def _days(self, text: str) -> str:
        def named(found: re.Match[str]) -> str:
            return (
                found[0] if AMOUNT.search(ahead(text, found.start())) else f"{found[1]}{self._day(found[2], found[3])}"
            )

        def alone(found: re.Match[str]) -> str:
            before = ahead(found.string, found.start())
            # The days after a preposition have their own case.
            if AMOUNT.search(before) or re.search(r"(?<!\w)(?i:na|za|po|przed|między|w|i|a|lub) $", before):
                return found[0]
            return slavic.begun(found, self._day(found[1], found[2]))

        text = EVENT_DAY.sub(named, text)
        if not OF_MONEY.search(text):
            text = LAST_DAY.sub(alone, text)
        text = DAY_AT.sub(alone, text)
        text = DAYS_OF.sub(self._days_of, text)
        return LATE_DAY.sub(alone, text)

    def _days_of(self, found: re.Match[str]) -> str:
        """Say "Urlop 1-14.08" as "od pierwszego do czternastego sierpnia"."""
        word, first, month, last, other = found["word"] or "", found[3], found[4], found[5], found[7]
        if word.lower() in OWN_CASE or (found["month"] and month) or (not month and int(first) >= int(last)):
            return found[0]
        if AMOUNT.search(ahead(found.string, found.start(3))):
            return found[0]
        start = self._day(first, month) if month else self.language.ordinal(int(first), "masculine", "genitive")
        end = self.language.ordinal(int(last), "masculine", "genitive")
        end += f" {found['month'] or self.language.months[int(other) - 1]}"
        said = f"od {start} do {end}"
        said = said if word or found.string[: found.start()].strip() else self.language.capital(said)
        return f"{word}{' ' if word else ''}{said}" + (
            found["stop"] or "" if not found.string[found.end() :].strip() else ""
        )

    def _hour(self, hour: str | int, minutes: str, case: str) -> str:
        said = self.language.ordinal(int(hour), "feminine", case)
        if not int(minutes or 0):
            return said
        return f"{said} {'zero ' * (minutes[0] == '0')}{self.language.unbent(int(minutes))}"

    def _chain(self, found: re.Match[str]) -> str:
        more = re.sub(r"(\d{1,2})[.:](\d\d)", lambda m: self._hour(m[1], m[2], "locative"), found["more"])
        return f"{found['word']} {self._hour(found['hour'], found['minutes'], 'locative')}{more}"

    def _clocks(self, text: str) -> str:
        """The hours, which people write with a full stop like the days and with nothing at all."""

        def after(found: re.Match[str]) -> str:
            word = found["word"].lower().rstrip(".")
            before = ahead(text, found.start())
            if AMOUNT.search(before) or (
                word == "po" and re.search(r"(?:\w+y|\w+i|szt\.|\d) $", before) and not OF_THE_CLOCK.search(before)
            ):
                return found[0]
            if not int(found[2]):
                return found[0]
            case = CASE_OF[word]
            more = re.sub(r"(\d{1,2})[.:](\d\d)", lambda m: self._hour(m[1], m[2], case), found["more"])
            return f"{found['word']} {self._hour(found[2], found[3], case)}{more}"

        text = CLOCK.sub(after, text)
        text = AT_HOURS.sub(self._at_hours, text)
        if not OF_MONEY.search(text):
            text = CLOCK_TO_HOUR.sub(self._at_hours, text)
            text = CLOCK_RANGE.sub(self._clock_range, text)
        lines = []
        for line in text.split("\n"):
            clock = OF_THE_CLOCK.search(line) and not OF_MONEY.search(line)
            lines.append(PLAIN_CLOCK.sub(self._plain_clock, line) if clock else line)
        text = "\n".join(lines)
        if AT_WORK.search(text):
            text = FROM_TO.sub(self._from_to, text)
        if OF_DAY.search(text):
            text = BETWEEN.sub(
                lambda m: f"{m[1]} {self._hour(m[2], '', 'instrumental')} a {self._hour(m[3], '', 'instrumental')}",
                text,
            )
        return TILL.sub(
            lambda m: f"{m[1]} {self._hour(m[2], '', 'locative' if m[1].lower().endswith(' po') else 'genitive')}", text
        )

    def _at_hours(self, found: re.Match[str]) -> str:
        first = self._hour(found["first"], (found["m1"] or "")[1:], "genitive")
        last = self._hour(found["last"], (found["m2"] or "")[1:], "genitive")
        return slavic.begun(found, f"{found['word']}od {first} do {last}") if first and last else found[0]

    def _clock_range(self, found: re.Match[str]) -> str:
        minutes = int(found[3]), int(found[5])
        # "7.07-18.07" are days, and "między 12:00 - 15:00" has its own "a".
        if re.search(r"(?i)między $", ahead(found.string, found.start())) or (
            found[2] == "." and all(0 < minute < 13 for minute in minutes)
        ):
            return found[0]
        first, last = self._hour(found[1], found[3], "genitive"), self._hour(found[4], found[5], "genitive")
        if not (first and last):
            return found[0]
        said = f"od {first} do {last}"
        # The full stop of "czw." ends no sentence.
        return said if re.search(rf"{DAYS}\. $", found.string[: found.start()]) else slavic.begun(found, said)

    def _plain_clock(self, found: re.Match[str]) -> str:
        line = found.string
        if re.search(r"\d ?[-–] ?$", line[: found.start()]) or re.match(r" ?[-–] ?\d", line[found.end() :]):
            return f"{found[1]}:{found[2]}"
        if "godz" in line and re.search(r"\d(?: i| lub| oraz| albo|,) $", line[: found.start()]):
            return found[0]
        return slavic.begun(found, self._hour(found[1], found[2], ""))

    def _from_to(self, found: re.Match[str]) -> str:
        first, last = int(found[2]), int(found[3])
        if first == last or not (first and last) or re.match(rf" (?:{MONTHS})", found.string[found.end() :]):
            return found[0]
        return f"{found[1]} {self._hour(first, '', 'genitive')} do {self._hour(last, '', 'genitive')}"
