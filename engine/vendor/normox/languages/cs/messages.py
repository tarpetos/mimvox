"""Short forms, titles, days and hours of Czech messages, notes and small ads, written out before everything else."""

import re
from typing import TYPE_CHECKING

from mimvox_normalizer import slavic
from mimvox_normalizer.rules import ahead
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from mimvox_normalizer.language import Language

SMALL, CAPITAL = "[a-záčďéěíňóřšťúůýž]", "[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ]"
NAME = rf"{CAPITAL}{SMALL}+(?:-{CAPITAL}{SMALL}+)?"
# The word before a short form, which asks for its case.
WORD = rf"[^\W\d_]{SMALL}*"
MONTHS = "ledna|února|března|dubna|května|června|července|srpna|září|října|listopadu|prosince"
DAYS = "po|út|st|čt|pá|so|ne"
NO_UNIT = (
    r"(?![\w%°/]|[.,:]\d| ?(?:Kč|CZK|€|\$|%|°|[kcmd]?m[²³23]?|k?g|dkg|[md]?l|tis|mil|mld|b|bod\w*|GB|MB|pal\w*|"
    r"euro|korun\w*|"
    r"krát|stup\w*|st|kW|V|W|A|B|ha|t)(?!\w))"
)
DAY, MONTH = r"(0?[1-9]|[12]\d|3[01])", r"(0?[1-9]|1[0-2])"
HOUR, MINUTES = r"([01]?\d|2[0-4])", r"(00|1[3-9]|[2-5]\d)"
WEEK = "pondělí|úterý|středa|středu|čtvrtek|pátek|sobota|sobotu|neděle|neděli|po|út|st|čt|pá|so|ne"
OF_THE_CLOCK = re.compile(
    rf"(?i)(?<!\w)(?:v (?:{WEEK})|na (?:{WEEK})|(?:út|čt|pá|pondělí|úterý|středa|čtvrtek|pátek|sobota|neděle)|"
    rf"sraz\w*|start\w*|začátek|"
    r"zač\.|odjezd\w*|příjezd\w*|odlet\w*|přílet\w*|kroužek|sk\. ?\w|skupin\w+|trénink\w*|zkoušk\w+|mše|oběd\w*|"
    r"snídan\w+|"
    r"večeř\w+|ráno|večer|zítra|dnes|pozítří|hodin\w*|otevřeno|zavřeno|přestávk\w+|autobus\w*|vlak\w*|bus\w*|"
    r"ordin\w+)(?!\w)"
)
OF_MONEY = re.compile(
    r"(?i)(?<!\w)(?:kč|czk|cen\w+|stojí|částk\w+|plat\w*|zapla\w*|sleva|slevy|kurz|euro?|verz\w+)(?!\w)|\d ?Kč|€|\$|,-"
)
CLOCKS = re.compile(
    r"(?<!\w)([Vv]e? (?:[01]?\d|2[0-4]))[.:]([0-5]\d)"
    r"((?:(?:, | a | i | nebo | či )(?:[01]?\d|2[0-4])[.:][0-5]\d(?![\d:]|[.,]\d))+)"
)
CLOCK = re.compile(
    rf"(?<!\w)((?i:v|ve|od|do|kolem|okolo|po|před|cca|na|mezi|max\. v)) {HOUR}\.{MINUTES}{NO_UNIT}(?! ?[-–] "
    rf"?\d)(?!\. ?\d)"
)
PLAIN_CLOCK = re.compile(rf"(?<![\w.,:/§-]){HOUR}\.{MINUTES}{NO_UNIT}(?!\. ?\d)")
# "noční, 22-6" and "snídaně 7.30-10"
AT_HOURS = re.compile(
    rf"(?<!\w)((?i:směn\w+|noční|ranní|odpolední|služb\w+|snídan\w+|oběd\w*|večeř\w+|přestávk\w+|zítra|dnes|"
    rf"denně|výdej):?,? )"
    rf"{HOUR}(?:[.:]([0-5]\d))? ?[-–] ?{HOUR}(?:[.:]([0-5]\d))?{NO_UNIT}(?! (?:os|dn|let|min|hod|h|"
    rf"osob|{MONTHS})(?!\w))(?!\.)"
)
# "v 17.08": a day would have no "v" before it.
AT_MINUTE = re.compile(rf"(?<!\w)([Vv]e?) {HOUR}\.(0[1-9]|1[0-2]){NO_UNIT}(?!\.)")
AMOUNT = re.compile(
    r"(?i)(?<!\w)(?:(?:vzrost|stoup|kles|zvýš|sníž|vynásob|děl|verz|kurz|cen|kapitol|bod|odst|python|android)\w*|"
    r"kap|čl|tab|obr|v\.|č|ios)\.?[^.!?\n\d]{0,20}$"
)
# The forms of a title for a man and for a woman, one for each case.
CASES = ("", "genitive", "dative", "accusative", "instrumental", "locative")


def _man(word: str) -> list[str]:
    return [word, word + "a", word + "ovi", word + "a", word + "em", word + "ovi"]


def _woman(word: str) -> list[str]:
    stem = word[:-2]
    return [word, stem + "ky", stem + "ce", stem + "ku", stem + "kou", stem + "ce"]


DOCTOR = (_man("doktor"), _woman("doktorka"))
TITLES = {
    **dict.fromkeys(("dr", "mudr", "judr", "phdr", "rndr", "mvdr", "mddr", "pharmdr", "paeddr", "thdr"), DOCTOR),
    "mgr": (_man("magistr"), ["magistra", "magistry", "magistře", "magistru", "magistrou", "magistře"]),
    "ing": (_man("inženýr"), _woman("inženýrka")),
    "bc": (["bakalář", "bakaláře", "bakaláři", "bakaláře", "bakalářem", "bakaláři"], _woman("bakalářka")),
    "prof": (_man("profesor"), _woman("profesorka")),
    "doc": (_man("docent"), _woman("docentka")),
    "arch": (_man("architekt"), _woman("architektka")),
    "kpt": (_man("kapitán"), _woman("kapitánka")),
    "p": (["pan", "pana", "panu", "pana", "panem", "panu"], ["paní"] * 6),
}
ONE_TITLE = (
    r"(?:(?i:mudr|judr|phdr|rndr|mvdr|mddr|pharmdr|paeddr|thdr|mgr|ing|prof|doc|kpt)\.?|[Dd]r\.?|Bc\.?|"
    r"arch\.|p\.)(?!\w)"
)
TITLED = re.compile(
    rf"(?<![\w.])(?<!\d )(?:(?P<word>{WORD}) )?(?P<titles>{ONE_TITLE}(?: ?{ONE_TITLE})*) ?(?P<name>{NAME}(?: {NAME})?)"
)
# Men whose name ends as the names of women do.
MEN = re.compile(
    r"(?:Svobod|Procházk|Kučer|Růžičk|Fial|Vávr|Jirk|Hál|Blah|Červenk|Šimůnk|Soukup|Hrubešk|Smetan|Masopust|Vrb|"
    r"Pol[ií]vk|"
    r"Straka|Strak|Říh|Skál|Slám|Kub|Macháčk|Bárt|Sedl|Kaš|Hrdličk|Matějk|Zem|Klím|Hrub|Vaň|Jan[čd]|Kalin|Hork|"
    r"Vojt|Hanzlík|"
    r"Vojtíšk|Rybičk|Brych|Kotrb|Hlav|Holub|Hon|Jand|Šmíd|Trnk|Moravčík|Lásk|Nečas|Pavlíčk)\w{0,2}(?:a|y|ovi|u|ou)$"
)
GENITIVE = {"u", "od", "do", "bez", "z", "ze", "podle", "dle", "vedle", "kromě", "místo", "ordinace", "ordinaci"}
DATIVE = {"k", "ke", "díky", "proti", "kvůli"}
WITH = {"s", "se", "před", "mezi", "nad", "pod", "za"}
ABOUT = {"o", "v", "ve", "po", "při"}
WOMEN_SAINTS = re.compile(
    r"(?:Ann|Barbo[rř]|Ludmil|Kateřin|Anež[kc]|Alžbět|Markét|Cecíli|Zdislav|Terez|Klá[rř]|Dorot|Voršil|Luci|"
    r"Mari|Máří|Apolen|"
    r"Agát|Rozáli|Hedvi[kc]|Trojic|Rodin|Hor|Kopeč)\w*"
)
SAINT = re.compile(
    rf"(?<!\w)(?:(?P<word>{WORD}) )?(?P<saint>[Ss]v)\. ?(?P<name>{CAPITAL}{SMALL}+)(?P<more> "
    rf"a {CAPITAL}{SMALL}+a(?!\w))?"
)
# Short nouns after an ordinal: their gender and their forms alone, in the genitive, the locative and the accusative.
AFTER_ORDINAL = {
    "p": ("neuter", "patro", "patra", "patře", "patro"),
    "podl": ("neuter", "podlaží", "podlaží", "podlaží", "podlaží"),
    "NP": ("neuter", "nadzemní podlaží", "nadzemního podlaží", "nadzemním podlaží", "nadzemní podlaží"),
    "PP": ("neuter", "podzemní podlaží", "podzemního podlaží", "podzemním podlaží", "podzemní podlaží"),
    "tř": ("feminine", "třída", "třídy", "třídě", "třídu"),
    "roč": ("masculine", "ročník", "ročníku", "ročníku", "ročník"),
    "pol": ("feminine", "polovina", "poloviny", "polovině", "polovinu"),
    "pololetí": ("neuter", "pololetí", "pololetí", "pololetí", "pololetí"),
    "čtvrtl": ("neuter", "čtvrtletí", "čtvrtletí", "čtvrtletí", "čtvrtletí"),
    "sem": ("masculine", "semestr", "semestru", "semestru", "semestr"),
    "kat": ("feminine", "kategorie", "kategorie", "kategorii", "kategorii"),
    "min": ("feminine", "minuta", "minuty", "minutě", "minutu"),
}
ORDERED = re.compile(
    rf"(?<!\w)(?:(?P<word>{WORD}) )?(?<![\w.,/-])(?P<number>\d{{1,2}}|[IVX]+)\. ?(?:(?P<short>p|podl|tř|roč|pol|"
    rf"čtvrtl|sem|kat|min)"
    r"\.(?!\w)|(?P<floor>NP|PP)(?!\w))"
)
NOUN_AFTER = {
    **dict.fromkeys(("v", "ve", "po", "o", "při"), "locative"),
    **dict.fromkeys(
        [
            "z",
            "ze",
            "do",
            "od",
            "u",
            "žáci",
            "žák",
            "žáků",
            "žákům",
            "žáky",
            "děti",
            "dětí",
            "rodiče",
            "rodičů",
            "učitel",
            "učitelka",
            "konec",
            "začátek",
            "během",
            "kolem",
            "ohledně",
            "vysvědčení",
            "studenti",
            "student",
            "výuka",
            "třídní",
            "ukončení",
        ],
        "genitive",
    ),
    **dict.fromkeys(("na", "pro", "za"), "accusative"),
}
NOUNS = (
    (
        "tbl|tabl|tab",
        "feminine",
        "tableta|tablety|tabletě|tabletu|tabletou|tabletě|tablety|tablet|tabletám|tablety|tabletami|tabletách",
    ),
    (
        "tob|tobol",
        "feminine",
        "tobolka|tobolky|tobolce|tobolku|tobolkou|tobolce|tobolky|tobolek|tobolkám|tobolky|tobolkami|tobolkách",
    ),
    ("bal", "neuter", "balení|balení|balení|balení|balením|balení|balení|balení|balením|balení|baleními|baleních"),
    ("os", "feminine", "osoba|osoby|osobě|osobu|osobou|osobě|osoby|osob|osobám|osoby|osobami|osobách"),
    ("st", "masculine", "stupeň|stupně|stupni|stupeň|stupněm|stupni|stupně|stupňů|stupňům|stupně|stupni|stupních"),
    (
        "PL|pol. lž|pol. lžíce",
        "feminine",
        (
            "polévková lžíce|polévkové lžíce|polévkové lžíci|polévkovou lžíci|polévkovou lžící|"
            "polévkové lžíci|polévkové lžíce|polévkových lžic|polévkovým lžícím|polévkové lžíce|polévkovými lžícemi|"
            "polévkových lžících"
        ),
    ),
    (
        "ČL|čaj. lž|čaj. lžičky|čaj. lžička",
        "feminine",
        (
            "čajová lžička|čajové lžičky|čajové lžičce|čajovou lžičku|"
            "čajovou lžičkou|čajové lžičce|čajové lžičky|čajových lžiček|čajovým lžičkám|čajové lžičky|čajovými "
            "lžičkami|"
            "čajových lžičkách"
        ),
    ),
    (
        "KL",
        "feminine",
        (
            "kávová lžička|kávové lžičky|kávové lžičce|kávovou lžičku|kávovou lžičkou|kávové lžičce|"
            "kávové lžičky|kávových lžiček|kávovým lžičkám|kávové lžičky|kávovými lžičkami|kávových lžičkách"
        ),
    ),
    ("hrn", "masculine", "hrnek|hrnku|hrnku|hrnek|hrnkem|hrnku|hrnky|hrnků|hrnkům|hrnky|hrnky|hrncích"),
    ("lah|lahv", "feminine", "lahev|lahve|lahvi|lahev|lahví|lahvi|lahve|lahví|lahvím|lahve|lahvemi|lahvích"),
)
NOUN_CASES = {
    **dict.fromkeys(("od", "do", "z", "ze", "bez", "u", "kolem", "okolo", "kromě", "během"), "genitive"),
    **dict.fromkeys(("po", "v", "ve", "při"), "locative"),
    **dict.fromkeys(("na", "pro", "za", "o", "přes"), "accusative"),
    **dict.fromkeys(("s", "se", "před", "mezi"), "instrumental"),
    **dict.fromkeys(("k", "ke", "díky", "proti"), "dative"),
}
HALVES = {"half": "půl", "masculine": "jeden a půl", "neuter": "jedno a půl", "feminine": "jedna a půl"}
AGE = re.compile(
    r"(?i)(?<!\w)(?:věk\w*|dět[ií]\w*|je|bylo|bude|žen\w+|muž\w*|kluk\w*|holk\w+|syn\w*|dcer\w+|dceř\w*|osob\w*|"
    r"pes|psa|psovi|"
    r"kočk\w+|důchod\w+|bratr\w*|sestr\w+|vnuk\w*|vnučk\w+|senio\w+|paní|pán\w*)(?!\w)[^.!?\n]{0,25}$"
)
POINTS = re.compile(
    r"(?i)(?<!\w)(?:test\w*|zkoušk\w+|písemk\w+|minimum|max\w*|bod\w*|známk\w+|skóre|hodnocen\w+|maturit\w+|celkem)"
)
GRADES = re.compile(
    r"(?i)známk|dostal|diktát|slohov|referát|matik|matem|češtin|angli|písemk|vysvědč|škol|test|zkouš|fyzik|"
    r"chemi|jednič|dějep|z ČJ|z AJ|z M(?!\w)"
)
GRADE = re.compile(r"(?<![\w.,/-])([1-5])-(?=[,;!?)]|\.?\s*$|\. | (?:z|ze|za|a|od|protože|v|to)(?!\w))")
PLURALS = {
    "kap": ("kapitoly", "kapitol", "kapitolách"),
    "str": ("strany", "stran", "stranách"),
    "obr": ("obrázky", "obrázků", "obrázcích"),
    "tab": ("tabulky", "tabulek", "tabulkách"),
    "úl": ("úlohy", "úloh", "úlohách"),
    "čl": ("články", "článků", "článcích"),
}
SEVERAL = re.compile(
    rf"(?<!\w)(?:(?P<word>{WORD}) )?(?P<short>(?i:{'|'.join(PLURALS)}))\. ?(?P<list>\d{{1,3}}(?:, ?\d{{1,3}})*"
    r"(?: a | i | nebo |, ?| ?[-–] ?| až )\d{1,3})(?![\w%]|[.,:/]\d| ?(?:Kč|ks|os|kg)(?!\w))"
)
# "z kap. 4", "na str. 5", "v kanc. 12": the noun in the case of the word before it, in the four forms as above.
BEFORE_NUMBER = {
    "kap": ("kapitola", "kapitoly", "kapitole", "kapitolu"),
    "kanc": ("kancelář", "kanceláře", "kanceláři", "kancelář"),
    "místn": ("místnost", "místnosti", "místnosti", "místnost"),
    "nást": ("nástupiště", "nástupiště", "nástupišti", "nástupiště"),
    "uč": ("učebna", "učebny", "učebně", "učebnu"),
    "obj": ("objednávka", "objednávky", "objednávce", "objednávku"),
    "poz": ("pozemek", "pozemku", "pozemku", "pozemek"),
    "úl": ("úloha", "úlohy", "úloze", "úlohu"),
    "příl": ("příloha", "přílohy", "příloze", "přílohu"),
    "sv": ("svazek", "svazku", "svazku", "svazek"),
    "pozn": ("poznámka", "poznámky", "poznámce", "poznámku"),
}
ONE_BEFORE = re.compile(
    rf"(?<!\w)(?:(?P<word>{WORD})(?P<dot>\.?) "
    rf")?(?P<short>(?i:{'|'.join(sorted(BEFORE_NUMBER, key=len, reverse=True))}))\. ?"
    r"(?=\d|č\. ?\d|[IVX]+(?!\w))"
)
STREETS = {
    "tř": ("třída", "třídy", "třídě", "třídu"),
    "nábř": ("nábřeží", "nábřeží", "nábřeží", "nábřeží"),
    "okr": ("okres", "okresu", "okrese", "okres"),
}
STREET = re.compile(rf"(?<!\w)(?<!\d )(?<!\d\. )(?:(?P<word>{WORD}) )?(?P<short>(?i:tř|nábř|okr))\. ?(?={CAPITAL}|\d)")


class Messages:
    def __init__(self, language: Language) -> None:
        self.language = language
        self.nouns = slavic.Counted(language, NOUNS, NOUN_CASES, HALVES, "genitive")
        self.said = slavic.spoken(language, self._table())

    def read(self, text: str) -> str:
        """The text with its short forms, titles and hours in words."""
        text = STREET.sub(self._street, text)
        text = SAINT.sub(self._saint, TITLED.sub(self._titled, text))
        text = self.said(text)
        return self._clocks(self._numbers(text)) if re.search(r"\d|(?<!\w)[IVX]+(?!\w)", text) else text

    def _table(self) -> list:
        """What stands for the same words wherever it is, with its numbers in one case."""
        dative = "%spellout-cardinal-masculine-dative"
        return [
            (r"(?<!\w)([Mm])še sv\.", "{1}še svatá"),
            (r"(?<!\w)([Mm])ši sv\.", "{1}ši svatou"),
            (r"(?<!\w)([Tt])zn\.(?= )", "{1}o znamená"),
            (r"(?<!\w)([Pp])opř\.(?= )", "{1}opřípadě"),
            (r"(?<!\w)([Pp])říp\.(?= )", "{1}řípadně"),
            (r"(?<!\w)([Ee])(?:vent|v)\.(?= )", "{1}ventuálně"),
            (r"(?<!\w)([Zz])vl\.(?= )", "{1}vláště"),
            (r"(?<!\w)([Ss])rov\.(?= )", "{1}rovnej"),
            (r"(?<!\w)atp\.(?= [a-z]|,|\))", "a tak podobně"),
            (r"(?<!\w)atp\.", "a tak podobně."),
            (r"(?<=rovnej )kap\. ?(?=\d)", "kapitolu "),
            (r"(?<!\w)a násl\.", "a následující"),
            (r"(?<!\w)([Zz])ač\. (?=v|ve|od|\d)", "{1}ačátek "),
            (r"(?<!\w)([Šš])k\. rok(?!\w)", "{1}kolní rok"),
            (
                r"(?<!\w)([Šš])k\. (?=roku|roce|akce|rok[uů])",
                lambda m: (
                    f"{m[1]}kolním "
                    if "roce" in m.string[m.end() : m.end() + 4]
                    else f"{m[1]}kolního "
                    if m.string[m.end() :].startswith("roku")
                    else f"{m[1]}kolní "
                ),
            ),
            (r"(?<!\w)([Zz])as\. (?=místnost|síň|sál)", "{1}asedací "),
            (
                r"(?<!\w)([Oo])s\. (?=odběr|auto|vlak|automobil|údaj|jednání|předání|vyzvednutí|řád|věc|trenér)",
                "{1}sobní ",
            ),
            (r"(?<!\w)([Pp])rac\. (?=dn|dob|seš|list|smlouv|den|neschop)", "{1}racovní "),
            (r"(?<!\w)([Uu])č\. (?=str)", "{1}čebnice "),
            (r"(?<!\w)([Hh])l\. (?=m[ěe]st|nádr)", "{1}lavní "),
            (r"(?<=lavní )nádr\.", "nádraží"),
            (r"(?<!\w)([Hh])l\. (mouk\w+)", lambda m: self._flour(m, "ladk")),
            (r"(?<!\w)([Hh])r\. (mouk\w+)", lambda m: self._flour(m, "rub")),
            (r"(?<!\w)([Pp])olohr\. (mouk\w+)", lambda m: self._flour(m, "olohrub")),
            (r"(?<!\w)([Vv])el\. (?=(?:X{0,3}[SL]|M)(?!\w))", "{1}elikost "),
            (
                rf"((?:{NAME} ){{0,2}})(?<!\w)([Nn])ar\. (?=\d|v )",
                lambda m: f"{m[1]}{m[2]}arozen{'a' if m[1].strip().endswith('á') else ''} ",
            ),
            (rf"(?<!\w)roz\. (?={CAPITAL}{SMALL}+ov[áé])", "rozená "),
            (r"(?<!\w)([Mm])ob\. ?(?=[:+\d])", "{1}obil "),
            (r"(?<!\w)([Čč])\. ?tel\.", "{1}íslo telefonu"),
            (r"(?<!\w)([Čč])\. ?j\.(?=:? )", "{1}íslo jednací"),
            (r"(?<!\w)([Čč])\. ?ú\.", "{1}íslo účtu"),
            (r"(?<!\w)([Rr])\. ?č\.(?=:? ?\d)", "{1}odné číslo"),
            (r"(?<!\w)Č\. (?=[a-z]{3}|\d)", "Číslo "),
            (r"(?<!\w)a spol\.(?! s)", "a společnost"),
            (r"(?<!\w)spol\. s ?r\. ?o\.", "společnost s ručením omezeným"),
            (r"(?<!\w)([Vv])ýš\. ?(?=\d)", "{1}ýška "),
            (r"(?<!\w)([Šš])íř\. ?(?=\d)", "{1}ířka "),
            (r"(?<!\w)([Dd])él\. ?(?=\d)", "{1}élka "),
            (r"(?<!\w)([Tt])l\. ?(?=\d)", "{1}loušťka "),
            (r"(?<!\w)([Hh])m\. ?(?=\d)", "{1}motnost "),
            (r"(?<!\w)([Ss])k\. (?=[A-Z](?!\w)|\d)", "{1}kupina "),
            (r"(?<!\w)([Tt])el\. (?=(?:po|od|do|v|ve|na|domů|večer|ráno)(?!\w))", "{1}elefon "),
            (r"(?<!\w)([Vv])el\. (?=dobr|pěkn|hezk|mal|levn|zachoval)", "{1}elmi "),
            (r"(?<!\w)([Oo])hl\. (?=\w)", "{1}hledně "),
            (r"(?<!\w)(?<!\d )([Mm])in\. (?=(?:do|od|na|po|za|v|o|jednou|dva)(?!\w))", "{1}inimálně "),
            (r"(?<!\w)(?<!\d )([Mm])ax\. (?=(?:do|od|na|po|za|v|o|jednou|dva)(?!\w))", "{1}aximálně "),
            (r"(?<=\d )proc\.(?=\s*$|\s+[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ])", "procent."),
            (r"(?<=\d )proc\.", "procent"),
            (
                rf"(?<!\w)([Nn]a|[Oo]d|[Dd]o|[Zz]e?) zast\. (?={CAPITAL})",
                lambda m: f"{m[1]} zastáv{'ce' if m[1].lower() == 'na' else 'ky'} ",
            ),
            (rf"(?<!\w)([Zz])ast\. (?={CAPITAL})", "{1}astávka "),
            (r"(?<!\w)([Vv]e?) č\. ?(?=\d)", "{1} čísle "),
            (r"(?<!\w)([Pp]od) č\. ?(?=\d)", "{1} číslem "),
            (r"(?<!\w)r\. ?(?=\d{1,4} (?:př\.|n\. ?l\.|po Kr))", "roku "),
            (r"(?<!\w)př\. ?n\. ?l\.", "před naším letopočtem"),
            (r"(?<=\d )n\. ?l\.", "našeho letopočtu"),
            (r"(?<!\w)př\. ?Kr\.", "před Kristem"),
            (r"(?<!\w)po Kr\.", "po Kristu"),
            (r"(?<!\w)([Kk]e?) (\d{1,3})\. nar\.", "{1} {2:ordinal plural dative} narozeninám"),
            (r"(?<!\w)([Oo]slava|[Dd]o|[Oo]d|[Uu]) (\d{1,3})\. nar\.", "{1} {2:ordinal plural genitive} narozenin"),
            (r"(?<![\w.,/-])0 ?[-–] ?([1-9]\d?) (?=měs)", "0 až {1} "),
            # Counts that agree with their noun.
            (
                (
                    r"(?<![\w.,/:-])(?<!\d )1 (?=(?:kuchař|řidič|lékař|učitel|zedník|elektrikář|prodavač|číšník|"
                    r"skladník|pracovník|"
                    r"brigádník|pomocník|dospěl|žák|člověk|kluk|chlap|pán|syn|bratr|kamarád|psa|pes|kocour|"
                    r"koně?|účastník|host)"
                    r"(?:[ae]|ého)?(?<=[aeo])(?!\w))"
                ),
                "jednoho ",
            ),
            (
                (
                    r"(?<![\w.,/:-])(?<!\d )1 (?=(?:zelí|vejce|jablko|máslo|mléko|kuře|rajče|pivo|víno|auto|"
                    r"místo|okno|kolo|křeslo|dítě|"
                    r"štěně|kotě|kafe|tričko|lízátko|číslo|slovo|kilo|deko)(?!\w))"
                ),
                lambda m: slavic.begun(m, "jedno "),
            ),
            (r"(?:(?<=, )|(?m:^))1 (?=(?:petržel|mrkev|broskev)(?!\w))", lambda m: slavic.begun(m, "jedna ")),
            # Days and classes.
            (rf"(?<!\w)(?:({WORD}) )?{DAY}\.( a | i | nebo |, ){DAY}\. ({MONTHS})(?!\w)", self._two_days),
            (rf"(?<![\w.,/-]){DAY}\. {MONTH}\.(?=\s*$|[,;)])", self._day),
            (
                (
                    rf"(?<!\w)((?i:ul\.|ulic\w|nám\.|náměstí|tř\.|třída|třídě)) {DAY}\. ({MONTHS})(?: "
                    rf"(\d{{1,4}})(?![\w/]|[.,]\d))?(?!\w)"
                ),
                self._street_of_day,
            ),
            (
                (
                    r"(?<!\w)((?:[Vv]e?|[Zz]e?|[Dd]o|[Oo]d|[Žž]á[kc]\w*|[Tt]řídy?|[Rr]odič\w*) )([1-9]\. "
                    r"?[A-F](?!\w|\.\w| \d)(?:(?:, | a | i )[1-9]\. ?[A-F](?!\w|\.\w| \d))*)"
                ),
                self._school_class,
            ),
            (
                (
                    rf"(?<![\w.])(?:([Vv]e?|[Nn]a|[Oo]d|[Dd]o) )?((?i:{DAYS})\.?(?:(?:, | a | i |"
                    rf"/)(?i:{DAYS})\.?)+)(?= ?(?:\d|od |v |:|$))"
                ),
                self._week,
            ),
            (
                r"(?<![\w.])(?<!\d )(?<![-–])(?<![-–] )((?i:út|st|čt|pá|so))\.? (?=\d{1,2}[.:][0-5]\d(?!\.?\d))",
                lambda m: (
                    f"{self._weekday(m[1], 'v' if re.search(r'(?<!\w)[Vv]e? $', m.string[: m.start()]) else '')} "
                ),
            ),
            (
                (
                    r"(?i)(?<!\w)((?:vol\w*|zavol\w*|tel\w*|mobil\w*|sms|kontakt\w*|info\w*)[^\n]{0,30} )č\. "
                    r"?(\d{3}) (\d{3}) (\d{3})(?! ?\d)"
                ),
                "{1}číslo {2:count}, {3:count}, {4:count}",
            ),
            (
                (
                    r"(?<!\w)[Pp]\. (?=(?:učitel|ředitel|doktor|profesor|domovník|správc|starost|soused|"
                    r"asistent|primář|farář|vedoucí|"
                    r"trenér|majitel|recepční)\w*(?!\w))"
                ),
                self._mr,
            ),
            (r"(?<=, )(\d{1,2})\. patro(?!\w)", "{1:ordinal neuter } patro"),
            (r"(?<!\w)([Aa])mb\. ?(\d{1,3})(?![\w/]|[.,]\d)", "{1}mbulance {2:count}"),
            # How often.
            (
                (
                    r"(?<![\w.,/-])1 ?[x×](?=\s*$|[,;)]| (?:d\.|denně|týd\w*\.?|měs\w*\.?|roč\w*|za|v|ve|do|na|ráno|"
                    r"večer|pololetně)(?!\w))"
                ),
                "jednou",
            ),
            (r"(?<=\d[x×] )d\.", "denně"),
            (r"(?<=\d[x×] )týd\.", "týdně"),
            (r"(?<=\d[x×] )měs\.", "měsíčně"),
            (r"(?<=ednou )d\.", "denně"),
            (r"(?<=ednou )týd\.", "týdně"),
            (r"(?<=ednou )měs\.", "měsíčně"),
            (r"(?<!\w)à (?=\d)", "po "),
            # Prices, signs and codes.
            (r"(?<=\d) ?(?:Kč|,-) ?/ ?(?=\d)", " Kč za "),
            (r"(?<=\d) ?kcal ?/ ?porc[ei](?!\w)", " kcal na porci"),
            (r"(?<!\w)(M\d{1,2})[x×](\d{1,3})(?!\w)", "{1} krát {2:count}"),
            (r"(?<!\w)S(\d\d)E(\d\d)(?!\w)", "série {1:count feminine }, díl {2:count}"),
            (r"(?<![\w.,/-])24h?/7(?![\w/]|[.,]\d)", "dvacet čtyři sedm"),
            (r"(?<!\w)(\d{1,4}[a-zA-Z])/(\d{1,4})(?![\w/]|[.,]\d)", "{1} lomeno {2:count}"),
            (
                r"(?<!\w)([Mm]ěřítk\w+:?|mapa) 1 ?: ?(\d{4,7}|\d{1,3}(?: 000)+)(?!\d)",
                lambda m: f"{m[1]} jedna ku {self.language.say(dative, int(m[2].replace(' ', '')))}",
            ),
            (
                r"(?<!\w)(IČO?|DIČ)(:?) ?(CZ ?)?(\d{8,10})(?!\w)",
                lambda m: (
                    f"{m[1]}{m[2]} {(m[3] or '').strip()}{' ' if m[3] else ''}{slavic.digits(self.language, m[4])}"
                ),
            ),
            # Parts.
            (r"(?<!\w)([Nn]a) 1/2 (úvazek)", "{1} poloviční {2}"),
            (r"(?<!\w)([Nn]a) 3/4 (úvazek)", "{1} tříčtvrteční {2}"),
            (r"(?<!\w)([Nn]a) 1/2 (úvazku)", "{1} půl {2}"),
            (
                (
                    r"(?<![\w.,/-])(?<!od )(?<!do )(?<!z )1,5 (?=(?:hrnku|litru|kilogramu|metru|kilometru|roku|"
                    r"měsíce|dne|šálku|týdne|"
                    r"palce)(?!\w))"
                ),
                lambda m: slavic.begun(m, "jeden a půl "),
            ),
            (
                r"(?<![\w.,/-])(?<!od )(?<!do )(?<!z )1,5 (?=(?:lžíce|lžičky|hodiny|tuny|porce|sklenice|strany)(?!\w))",
                lambda m: slavic.begun(m, "jedna a půl "),
            ),
            (r"(?<![\w.,/-])1\. máje(?!\w)", "prvního máje"),
        ]

    def _two_days(self, found: re.Match[str]) -> str:
        """Say "zavřeno 1. a 8. května" with both days in the genitive."""
        word = found[1] or ""
        if word.lower() in {"na", "za", "před", "po", "mezi", "k", "ke", "s", "pro", "o", "je", "to"}:
            return found[0]
        days = re.sub(
            r"(\d+)\.", lambda m: self.language.ordinal(int(m[1]), "masculine", "genitive"), found[0][len(word) :]
        )
        return f"{word}{days}" if word or found.string[: found.start()].strip() else self.language.capital(days)

    def _day(self, found: re.Match[str]) -> str:
        day = self.language.ordinal(int(found[1]), "masculine", "genitive")
        stop = "." if not found.string[found.end() :].strip() else ""
        return slavic.begun(found, f"{day} {self.language.months[int(found[2]) - 1]}{stop}")

    def _street_of_day(self, found: re.Match[str]) -> str:
        """Say "ul. 5. května 7" as "ulice Pátého května sedm"."""
        day = self.language.capital(self.language.ordinal(int(found[2]), "masculine", "genitive"))
        house = f" {self.language.unbent(int(found[4]))}" if found[4] else ""
        return f"{found[1]} {day} {found[3]}{house}"

    def _school_class(self, found: re.Match[str]) -> str:
        case = "locative" if found[1][0] in "Vv" else "" if found[1].lower() == "třída " else "genitive"
        names = re.sub(
            r"(\d)\. ?(\w)", lambda m: f"{self.language.ordinal(int(m[1]), 'feminine', case)} {m[2]}", found[2]
        )
        return found[1] + names

    def _week(self, found: re.Match[str]) -> str:
        word = (found[1] or "").lower()
        days = re.sub(rf"(?i)(?<!\w)({DAYS})\.?(?!\w)", lambda m: self._weekday(m[1], word), found[2])
        return f"{found[1] + ' ' if word else ''}{days}"

    def _weekday(self, short: str, word: str) -> str:
        week = self.language.everyday["week"]
        at = next(n for n, shorts in enumerate(week["short"]) if short.lower() in shorts.split("|"))
        name = week["in_names" if word in {"v", "ve", "na"} else "of_names" if word else "names"][at]
        return self.language.capital(name) if short[0].isupper() else name

    def _mr(self, found: re.Match[str]) -> str:
        """Say "u p. učitelky" as "u paní učitelky"."""
        title = re.match(r"\w+", found.string[found.end() :])[0]
        before = found.string[: found.start()]
        if title.startswith(("vedoucí", "recepční")):
            return found[0]
        if re.search(r"(?:k[ayu]|kou|[cč]e|yn[ěií]|yní)$", title) and not title.startswith("správc"):
            said = "paní"
        elif title.startswith("starost"):
            said = {"a": "pan", "y": "pana", "u": "pana", "i": "panu"}.get(title[-1], "panem")
        elif title.startswith("správc"):
            said = {"e": "pan", "i": "panu"}.get(title[-1], "panem")
        else:
            said = (
                "panu"
                if title.endswith("i")
                else "pana"
                if title[-1] in "ae"
                else "panem"
                if title.endswith("em")
                else "pan"
            )
        return slavic.begun(found, f"{said} ") if before.strip() else f"{self.language.capital(said)} "

    @staticmethod
    def _flour(found: re.Match[str], stem: str) -> str:
        ending = {"a": "á", "y": "é", "u": "ou", "ou": "ou"}.get(found[2].removeprefix("mouk"), "é")
        return f"{found[1]}{stem}{ending} {found[2]}"

    # Persons.

    @staticmethod
    def _who(word: str, names: str) -> tuple[bool, str]:
        """Whether a name is of a woman, and its case."""
        first, last = names.split(maxsplit=1)[0], names.rsplit(maxsplit=1)[-1]
        oblique = "dative" if word in DATIVE else "locative" if word in ABOUT else "genitive"
        if last.endswith(("ová", "á")):
            return True, ""
        if last.endswith(("ové", "é")):
            return True, oblique
        man = bool(MEN.match(last))
        if last.endswith("u") and word in {"na", "pro", "o", "přes", "za"}:
            return not man, "accusative"
        if last.endswith("ou") and not (man and not last.endswith("ovou")):
            return True, "instrumental" if word in WITH else "accusative"
        if last.endswith("a"):
            if first != last and not first.endswith("a"):
                return False, ""
            if man and word not in GENITIVE:
                return False, ""
            # "MUDr. Nováka" after a noun is his: "ordinace MUDr. Nováka".
            return False, "genitive"
        for endings, case in (
            (("ého", "ího", "y", "e", "ě"), "genitive"),
            (("ovi", "ému", "ímu"), "dative"),
            (("em", "ým", "ím", "ou"), "instrumental"),
        ):
            if last.endswith(endings):
                return False, case
        return False, "" if word not in GENITIVE or not last.endswith("í") else "genitive"

    def _titled(self, found: re.Match[str]) -> str:
        """Say "u MUDr. Dvořákové" as "u doktorky Dvořákové"."""
        word, names = found["word"] or "", found["name"]
        titles = re.findall(r"[^\W\d_]+", found["titles"])
        if titles == ["Dr"] and names.startswith("Max"):
            return f"{word}{' ' if word else ''}Doktor {names}"
        woman, case = self._who(word.lower(), names)
        said = " ".join(TITLES[title.lower()][woman][CASES.index(case)] for title in titles)
        if (not found.string[: found.start()].strip() and not word) or titles == ["Kpt"]:
            said = self.language.capital(said)
        return f"{word}{' ' if word else ''}{said} {names}"

    @staticmethod
    def _saint(found: re.Match[str]) -> str:
        word, name = found["word"] or "", found["name"]
        if name.startswith("Čech"):
            return found[0]
        if found["more"]:
            ending = "ých"
        elif WOMEN_SAINTS.fullmatch(name):
            ending = "á" if name.endswith("a") else "ou" if name.endswith(("u", "ou")) else "é"
        elif name.endswith(("ovi", "ému")):
            ending = "ému"
        elif name.endswith("em"):
            ending = "ým"
        elif name.endswith(("a", "e", "ě", "ho")) or (name.endswith("í") and word and word.lower() not in {"a", "den"}):
            ending = "ého"
        else:
            ending = "ý"
        return f"{word}{' ' if word else ''}{found['saint']}at{ending} {name}{found['more'] or ''}"

    # Words with numbers.

    def _form(self, word: str, forms: tuple[str, ...]) -> str:
        case = NOUN_AFTER.get(word.lower(), "")
        case = "locative" if word.lower() == "na" else case
        return forms[("", "genitive", "locative", "accusative").index(case)]

    def _street(self, found: re.Match[str]) -> str:
        word, short = found["word"] or "", found["short"]
        noun = self._form(word, STREETS[short.lower()])
        noun = noun[0].upper() + noun[1:] if short[0].isupper() else noun
        rest = found.string[found.end() :]
        if short.lower() == "tř" and re.match(r"\d\. ?[A-E]", rest):
            return found[0]
        return f"{word}{' ' if word else ''}{noun} "

    def _ordered(self, found: re.Match[str]) -> str:
        word, short = found["word"] or "", found["short"] or found["floor"]
        rest = found.string[found.end() :]
        if short == "pol" and re.match(r" (?:(?:19|20)\d\d|šk)", rest):
            short = "pololetí"
        gender, *forms = AFTER_ORDINAL[short]
        case = NOUN_AFTER.get(word.lower(), "")
        number = int(found["number"]) if found["number"].isdigit() else from_roman(found["number"])
        said = self.language.ordinal(number, gender, case)
        if not said:
            return found[0]
        said = said if word or found.string[: found.start()].strip() else self.language.capital(said)
        stop = "." if found["short"] and re.match(rf"\s*$|\s+{CAPITAL}{SMALL}", rest) else ""
        return (
            f"{word}{' ' if word else ''}{said} {forms[('', 'genitive', 'locative', 'accusative').index(case)]}{stop}"
        )

    def _one_before(self, found: re.Match[str]) -> str:
        word, short = found["word"] or "", found["short"]
        noun = self._form("" if found["dot"] else word, BEFORE_NUMBER[short.lower()])
        noun = noun[0].upper() + noun[1:] if short[0].isupper() else noun
        return f"{word}{found['dot'] or ''}{' ' if word else ''}{noun} "

    def _several(self, found: re.Match[str]) -> str:
        word, short = found["word"] or "", found["short"]
        form = {"locative": 2, "genitive": 1}.get(
            "locative" if word.lower() == "na" else NOUN_AFTER.get(word.lower(), ""), 0
        )
        noun = PLURALS[short.lower()][form]
        numbers = re.sub(r"\d+", lambda m: self.language.unbent(int(m[0])), found["list"])
        numbers = re.sub(r" ?[-–] ?", " až ", numbers)
        return f"{word}{' ' if word else ''}{noun[0].upper() + noun[1:] if short[0].isupper() else noun} {numbers}"

    def _numbers(self, text: str) -> str:
        text = ORDERED.sub(self._ordered, text)
        text = SEVERAL.sub(self._several, text)
        text = ONE_BEFORE.sub(self._one_before, text)
        text = self._ages(text)
        text = self.nouns.read(text)
        if POINTS.search(text):
            text = re.sub(r"(?<![\w.,/-])(\d{1,3}) b\.?(?=\s*$|[,;)]|\s)", self._points, text)
        if GRADES.search(text):
            text = GRADE.sub(lambda m: slavic.begun(m, f"{self._grade(m[1])} mínus"), text)
        # Last: "se" there would ask for a case.
        return re.sub(r"(?<=[a-záčďéěíňóřšťúůýž]) = (?=\w)", " rovná se ", text)

    def _grade(self, number: str) -> str:
        return slavic.count(self.language, int(number), "feminine", "")

    @staticmethod
    def _points(found: re.Match[str]) -> str:
        number = int(found[1])
        noun = "bod" if number == 1 else "body" if number < 5 else "bodů"
        stop = "." if found[0].endswith(".") and not found.string[found.end() :].strip() else ""
        return f"{found[1]} {noun}{stop}"

    @staticmethod
    def _ages(text: str) -> str:
        """The years of people: "Dceři je 5 l.", "Děti ve věku 3-6 r."."""

        def years(found: re.Match[str]) -> str:
            if not AGE.search(ahead(text, found.start())):
                return found[0]
            number = int(found[2])
            noun = "roky" if 1 < number < 5 and not found[1] else "rok" if number == 1 else "let"
            stop = "." if re.match(rf"\s*$|\s+{CAPITAL}", text[found.end() :]) else ""
            return f"{found[1] or ''}{found[2]} {noun}{stop}"

        text = re.sub(r"(?<![\w.,/:])(\d{1,2} ?[-–] ?)?(\d{1,2}) ?[lr]\.(?! ?\w)", years, text)
        return re.sub(
            r"(?<!\w)(do |od |nad )(\d{1,2}) ?l\.(?= (?:\d+ ?(?:%|Kč)|zdarma|sleva|platí|mají|v |s ))", years, text
        )

    # Hours.

    @staticmethod
    def _clocks(text: str) -> str:
        """The hours with a full stop, which look like decimals and like days."""
        text = CLOCKS.sub(
            lambda m: f"{m[1]}:{m[2]}" + re.sub(r"(\d{1,2})[.:](\d\d)", r"\1:\2", m[3]),
            text,
        )

        def clock(found: re.Match[str]) -> str:
            return found[0] if AMOUNT.search(ahead(text, found.start())) else f"{found[1]} {found[2]}:{found[3]}"

        def hours(found: re.Match[str]) -> str:
            first, last = (f"{h}:{m}" if m else h for h, m in ((found[2], found[3]), (found[4], found[5])))
            return f"{found[1]}{first} až {last}"

        text = AT_HOURS.sub(hours, text)
        if OF_THE_CLOCK.search(text):
            text = AT_MINUTE.sub(clock, text)
        text = CLOCK.sub(clock, text)
        return "\n".join(
            PLAIN_CLOCK.sub(r"\1:\2", line) if OF_THE_CLOCK.search(line) and not OF_MONEY.search(line) else line
            for line in text.split("\n")
        )
