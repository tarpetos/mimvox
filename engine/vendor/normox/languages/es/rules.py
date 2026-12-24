"""Spanish: "22.Nov.2012" and "20/May/2013" are dates, "2h07m" is a time in hours and minutes."""

import re
from typing import TYPE_CHECKING

from mimvox_normalizer import rules

if TYPE_CHECKING:
    from collections.abc import Callable

    from mimvox_normalizer.language import Language

SEPTEMBER = 9
# "2h07m", "22h00": the letters name the hours and the minutes, so they are said. "22h30" alone is a clock.
HOURS = re.compile(r"(?<![\w.,:])(\d{1,2}) ?h ?([0-5]\d)(?: ?(min|m)(?!\w))?(?![\w:]|[.,]\d)")
# "la 5° y 6° fecha", "el 5° lugar": after an article and before a word, "°" stands for "º" or "ª".
ORDINAL = re.compile(
    r"(?<!\w)(?P<article>[Ll]a|[Ee]l|[Dd]el|[Aa]l) (?P<first>\d{1,2})°"
    r"(?: (?P<join>y|e|o|a) (?P<second>\d{1,2})°)?(?= [^\W\d_]{3})(?! (?:grados|centígrados)\b)"
)
# "Fecha de inicio: 01/2021" is a month and a year; "Ley 3/2002" and "Decreto 01/2021" are numbers of a law.
MONTH_YEAR = re.compile(r"(?<![\w/.,-])(0[1-9]|1[0-2])/((?:19|20)\d\d)(?![\w/]|[.,]\d)")
LAW = re.compile(
    r"(?i)(?:ley|decreto|resoluci[oó]n|orden|expediente|circular|acuerdo|n[º°o]\.?|n\.º|número|nro\.?)\W{0,3}$"
)
# "rodeando 180º en la vertiente": an angle, but "el 90º lugar" and "180º aniversario" are ordinals.
ANGLE = re.compile(
    r"(?<![\w.,])(?<!\b[Ee]l )(?<!\b[Ll]a )(?<!\b[Dd]el )(?<!\b[Aa]l )(?<!\bsu )(45|90|120|180|270|360)º"
    r"(?=\s*(?:[.,;:)!?]|$)|\s+(?:en|de|y|con|a|hacia|por|sobre|para|alrededor|desde|hasta|respecto"
    r"|durante|la|el)(?!\w))"
)
# "$6,590" in a text about Colombia is in pesos, unless the text speaks of dollars too.
PESOS = re.compile(
    r"(?i)(?<!\w)(?:colombia|colombian[oa]s?|chile|chilen[oa]s?|bogotá|medellín|argentina|argentin[oa]s?|buenos aires"
    r"|méxico|mexican[oa]s?|uruguay|uruguay[oa]s?)(?!\w)"
)
DOLLARS = re.compile(r"(?i)d[oó]lar|(?<!\w)(?:USD?|U\$S|EE\. ?UU|estados unidos|export\w+|import\w+)(?!\w)")
PRICE = re.compile(
    r"(?<![\w$])\$ ?([1-9]\d{0,2}(?:([.,])\d{3})(?:\2\d{3})*)"
    r"(?![\w$/]|[.,]\d| ?(?:pesos|mil|mill\w*|[A-Z]{3}|M|bill\w+)(?!\w))"
)
# "empate 1-1": a score after its word.
SCORE = re.compile(
    r"(?<!\w)((?:[Ee]mpat\w+|[Vv]enci\w+|[Vv]ictoria|[Dd]errot\w*|[Mm]arcador|[Pp]erdi\w+|[Gg]ole\w+)"
    r"(?: [^\W\d_]+){0,2} )"
    r"(\d)-(\d)(?![\w%-]|[.,:/]\d| [^\W\d_]*(?:años|horas|días|meses|puntos))"
)
# "2ºNI": an ordinal sign glued to the next word.
SIGN_GLUED = re.compile(r"(?<=\d[ºª])(?=[^\W\d_a-z])")
# "11:42Citación": a time glued to the next word.
GLUED = re.compile(r"(?<![\d:.,])(\d{1,2}:[0-5]\d)(?=[^\W\d_a-z][^\W\d_]{2})")

# Short forms of a chat that mean nothing else.
CHAT = rules.pairs(
    "tmb=también, tbn=también, tmbn=también, xfa=porfa, xfi=porfi, tqm=te quiero mucho, "
    "tkm=te quiero mucho, ntp=no te preocupes, msj=mensaje, vdd=verdad, bss=besos, grax=gracias, dsps=después, "
    "xa=para, tpoco=tampoco, dnd=donde, nse=no sé, "
    "fds=fin de semana, tlf=teléfono, mñn=mañana, salu2=saludos, cdo=cuando"
)
# The full stop of a short form, unless it ends the sentence too.
STOP = r"(?:\.(?!\s*$|\s+[^\W\d_a-zà-ÿ]|\s+[¿¡]))?"
# Words before a unit that has no number: "a 5:30 el km", "peso en kg".
ONE = r"(?i:(?<!\w)((?:el|del|al|por|cada|un|medio|cuarto de|cuartos de) ))"
MANY = r"(?i:(?<!\w)((?:en|los|de|cuántos|cuantos|muchos|pocos|unos) ))"
HALVES_A = r"horas?|tazas?|cucharadas?|cucharaditas?|libras?|semanas?|onzas?|docenas?|pulgadas?"
HALVES_O = r"litros?|años?|mes(?:es)?|kilos?|metros?|vasos?|días?|kilómetros?|minutos?"
VOLTS = r"(?:1[,.]5|3|3[,.]3|3[,.]7|5|6|9|12|19|24|36|48|110|115|120|127|220|230|240|380|400)"
# No sizes and no ends of a range: "1,90 x 2,00 m", "1,50-1,80 m".
ALONE = r"(?<![\w.,/-])(?<!\d [xya×-] )(?<!\d [ao] )(?<!entre )"
HEAT = re.compile(
    r"(?<!\w)(?:[Hh]ac(?:e|en|ía|ían)|[Hh]ará|[Cc]on|[Uu]nos|[Cc]asi|[Hh]asta(?: los)?|[Aa]|[Aa] los"
    r"|[Tt]emperaturas? de"
    r"|[Mm][áa]ximas? de|[Mm][íi]nimas? de|[Ss]uper\w+(?: los)?|\d[º°](?: de máxima| a la sombra)? [yao](?: los)?) $"
)
WARM = re.compile(
    r"(?<![\w.,/-])(\d{1,2}) ?º(?=\s*(?:[,.;:!?)]|$)|\s+(?:(?P<sure>a la sombra|al sol|de (?:fiebre"
    r"|temperatura|calor|máxima"
    r"|mínima))|en|y|o|a|hoy|ayer|aquí|ahora)(?!\w))"
)
# "el 27.12 a las 20.30", "el 1/7 en Madrid": "el 1/3 de los votos" is a part.
DAY = re.compile(
    r"(?<!\w)((?:[Ee]l|[Dd]el|[Aa]l|[Dd]ía) )(0?[1-9]|[12]\d|3[01])(?:\.(0[1-9]|1[0-2])|/(0?[1-9]|1[0-2]))"
    r"(?=\s*(?:[,;!?)]|\.(?!\d)|$)|\s+(?:a las?|por la|desde|hasta|al|y|o|en)(?!\w))"
)
DAY_AND_HOUR = re.compile(r"(?<![\w.,/-])(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])(?= a las? \d)")
# The number of a case in a court: "004509-29.2019.8.26.0609".
CASE = re.compile(r"(?<![\w.,/-])\d{5,7}-\d\d\.\d{4}\.\d\.\d\d\.\d{4}(?![\w-]|[.,]\d)")
# "pedido 20260114", "DNI 12345678Z": nobody counts them.
CODE = re.compile(
    r"(?i)((?<!\w)(?:pedido|factura|expediente|referencia|contrato|póliza|albarán|cliente|ticket|reserva"
    r"|DNI|NIF|cédula|RUT"
    r"|matrícula|cuenta|incidencia|trámite)(?: (?:n[º°o]\.?|n\.º|núm\.|número"
    r"|nro\.?))?:? )(\d{6,8})(?<!000)(?!\w|[.,]\d"
    r"| ?(?:€|euros?|pesos|dólares|personas)(?!\w))"
)
IDENTITY = re.compile(r"(?<![\w.,/-])(\d{8})-?([A-HJ-NP-TV-Z])(?![\w-])")
PARTS = {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4)}
# "Madrid 3 x 1 Betis", "Madrid 3 - 1 Betis"
MATCH = re.compile(
    r"(?<=[a-zà-ÿ]) (\d{1,2})( ?[xX] ?| ?[-–] ?)(\d{1,2}) (?=[A-ZÁÉÍÓÚÑ][a-zà-ÿ]{2})"
    r"(?! (?:Enero|Febrero|Marzo|Abril|Mayo|Junio|Julio|Agosto|Septiembre|Octubre|Noviembre|Diciembre)(?!\w))"
)
TEAM = re.compile(r"(?<!\w)[A-ZÁÉÍÓÚÑ][\wà-ÿ]+$")
WON = re.compile(
    r"(?i)((?<!\w)(?:gan[óoa]\w*|empat\w+|venci\w+|victoria|derrot\w+|marcador|perdi\w+|gole\w+)(?: [^\W\d_]+){0,4} )"
    r"(\d) ?x ?(\d)(?![\w,.]*\d| ?(?:c?m|euros|€)(?!\w))"
)
DUE = (
    r"(?i)(?<!\w)((?:deb|pag|cuest|cost|cobr)[a-záéíóú]{1,4}(?: (?:solo|sólo|unos|ya|casi|hoy))? )([1-9]\d{0,2}),(\d\d)"
    r"(?=\s*(?:[,.;!?)](?!\d)|$)|\s+(?:del?|por|al?|en|cada|la|el|y|más|entre)(?!\w))"
)

CAPITAL = "[A-ZÁÉÍÓÚÑ]"
NUMBER = r"(?:n[º°.]+ ?)?\d"
MONTHS = "enero|febrero|marzo|abril|mayo|junio|julio|agosto|septiembre|setiembre|octubre|noviembre|diciembre"
# Days as people shorten them. "mar", "dom" and "vie" are words too, so they need a clear place.
WEEK = {
    "lun": "lunes", "mart": "martes", "mar": "martes", "mié": "miércoles", "mie": "miércoles", "miér": "miércoles",
    "mier": "miércoles", "miérc": "miércoles", "mierc": "miércoles", "jue": "jueves", "juev": "jueves",
    "vie": "viernes", "vier": "viernes", "sáb": "sábado", "sab": "sábado", "dom": "domingo",
}  # fmt: skip
WEAK_DAYS = {"mar", "dom", "vie"}
DAY_NAMES = "lunes|martes|miércoles|miercoles|jueves|viernes|sábados?|sabados?|domingos?|festivos"
SHORT_DAYS = rules.either([*WEEK])
SOME_DAY = rf"(?i:{SHORT_DAYS}|{DAY_NAMES})(?!\w)"
DAY_LIST = re.compile(rf"(?<![\w./-])(?<!\d ){SOME_DAY}\.?(?:(?:, ?| y | e | o |, y | al? | ?[-–/] ?){SOME_DAY}\.?)+")
DAY_LETTERS = dict(
    zip("LMXJVSD", ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"], strict=True)
)
CLOCK = r"(?:[01]?\d|2[0-3])"
# "L-X-V 18 h", "L a J 9-14": but "S, M, L" are sizes.
LETTER_DAYS = re.compile(
    rf"(?<![\w-])(?=[^\d\n]*[XJVD])[LMXJVSD](?:(?: ?[-–/] ?|, ?| y | a )[LMXJVSD])+"
    rf"(?=:?,? (?:de )?{CLOCK}(?:[:.]\d\d| ?h| ?[-–] ?\d| a \d))"
)
ONE_DAY = rf"(?<![\w./@-])(?<!\d )(?<!\d de )((?i:{SHORT_DAYS}))"
# What stands after a day: an hour, a date or a part of the day.
AT = rf"{CLOCK}(?:[:.]\d\d(?!\d)| ?h(?!\w)| ?- ?\d| a \d)|\d\d?/\d|\d\d? (?:de )?(?:{MONTHS})(?!\w)"
GOODS = (
    "men[úu]s?|precio|total|importe|tarifa|entradas?|pizzas?|camisetas?|cafés?|cañas?|cervezas?|bocadillos?|tapas?"
    "|copas?|hamburguesas?|ensaladas?|bebidas?|refrescos?|postres?|vinos?|platos?|tickets?|raci[óo]n(?:es)?|desayunos?"
    "|tostadas?|zumos?|pan|leche|tomates?|pollo|aceite|envío|oferta|rebajad[oa]s?|libros?|pantalon(?:es)?|zapatos|manicura|pedicura|corte|tinte|masaje|peinado|empanadas?|tortillas?"
)
# The start of a short line that has none of the words after which "7,25" is a mark or a measure and no price.
NO_NUMBER = (
    r"(?im)^((?!.*(?<!\w)(?:cay|sub|baj|lleg|pas|creci|reduj|nota|índice|media|tasa|peso"
    r"|talla|altura|desde|hasta|sobre|unos|entre|inflación|paro|versión))"
)
PER = {
    "kg": "el kilo", "kilo": "el kilo", "ud": "la unidad", "unidad": "la unidad", "l": "el litro", "litro": "el litro",
    "persona": "por persona", "pers": "por persona", "noche": "la noche", "mes": "al mes", "día": "al día",
    "hora": "la hora", "h": "la hora", "año": "al año", "semana": "a la semana",
}  # fmt: skip
DONS = (
    "José|Juan|Antonio|Manuel|Francisco|Luis|Carlos|Miguel|Pedro|Ángel|Javier|Fernando|Rafael|Jesús|Ramón|Enrique"
    "|Vicente|Jaime|Andrés|Joaquín|Alberto|Ricardo|Pablo|Julio|Emilio|Eduardo|Tomás|Alfonso|Felipe|Diego|Santiago"
    "|Ignacio|Agustín|Mariano|Gregorio|Alejandro|Jorge|Víctor|Julián|Félix|Domingo|Gabriel|Marcos|Mario|Quijote"
)
SAINTS = (
    "Juan|José|Pedro|Pablo|Isidro|Antonio|Francisco|Miguel|Martín|Sebastián|Fernando|Luis|Vicente|Andrés|Lorenzo|Roque"
    "|Jorge|Marcos|Mateo|Lucas|Agustín|Ignacio|Blas|Valentín|Nicolás|Bartolomé|Cristóbal|Esteban|Fermín|Ildefonso"
    "|Jerónimo|Rafael|Gabriel|Bernardo|Benito|Carlos|Felipe|Diego|Ramón|Javier|Telmo"
)
WOMEN = (
    "María|Ana|Silvia|Laura|Patricia|Claudia|Andrea|Carmen|Marta|Martha|Lucía|Sandra|Mónica|Adriana|Gabriela|Paula"
    "|Carolina|Daniela|Elena|Rosa|Isabel|Cristina|Verónica|Natalia|Alejandra|Victoria|Beatriz|Teresa|Julia|Sofía"
    "|Valeria|Diana|Karina|Lorena|Mariana|Norma|Gloria|Alicia|Liliana|Luz|Yolanda|Fernanda|Susana|Raquel|Nuria"
)
TITLES = {
    "ing": "ingenier", "arq": "arquitect", "lic": "licenciad", "abg": "abogad", "abog": "abogad", "psic": "psicólog",
    "prof": "profesor",
}  # fmt: skip


def why(found: re.Match[str]) -> str:
    """Say "xq" as "por qué" where a question starts with it, else as "porque"."""
    before, after = found.string[: found.start()].rstrip(" ¿"), re.search(r"[.!?\n]", found.string[found.end() :])
    starts = not before or before[-1] in ".,!?\n:;" or re.search(r"(?i)(?<!\w)(?:y|pero|tú|tu|oye|entonces)$", before)
    said = "por qué" if starts and after and after[0] == "?" else "porque"
    return said.capitalize() if found[0][0].isupper() else said


def counted(found: re.Match[str]) -> str:
    """Write one of a thing in the singular: "1 1/2 cucharadas" is "1 cucharada"."""
    one = "mes" if found[2].startswith("mes") else found[2].removesuffix("s")
    return f"{found[1]} {one if found[1] == '1' else found[2]}"


def volts(found: re.Match[str]) -> str:
    return f"{found[1]} V {found[2]} amperio{'' if found[2] == '1' else 's'}"


def opened(words: str, after: str, before: str = "") -> tuple[str, Callable[[re.Match[str]], str]]:
    """A line of a table: short forms ahead of `after`. The full stop is needed only where it is written here."""
    table = rules.pairs(words)
    forms = "|".join(
        re.escape(s) + ("" if s[-1] == "." else r"(?:\.|(?=[ \d]))") for s in sorted(table, key=len, reverse=True)
    )

    def say(found: re.Match[str]) -> str:
        short = found[1].lower()
        said = table.get(short) or table[short.removesuffix(".")]
        return f"{said[0].upper() + said[1:] if found[1][0].isupper() else said} "

    return rf"{before}(?<![\w./@&-])((?i:{forms})) ?(?={after})", say


def several(words: str) -> tuple[str, Callable[[re.Match[str]], str]]:
    """A line of a table: short forms after a number, "persona/personas", which need their full stop as above."""
    table = {short: said.split("/") for short, said in rules.pairs(words).items()}
    forms = "|".join(
        re.escape(s) + ("" if s[-1] == "." else rf"s?(?!\w){STOP}") for s in sorted(table, key=len, reverse=True)
    )

    def say(found: re.Match[str]) -> str:
        short = found[2].lower()
        one, more = next(
            table[s] for s in (short, short.rstrip("."), short.rstrip(".").removesuffix("s")) if s in table
        )
        ends = "." if short[-1] == "." and not found.string[found.end() :].strip() else ""
        return f"{found[1]} {one if found[1] == '1' else more}{ends}"

    return rf"(?<![\w.,/])(\d+(?:[.,]\d+)?) ?((?i:{forms}))", say


def day_list(found: re.Match[str]) -> str:
    """Say "Mar. y juev." as "Martes y jueves", but leave "de mar a mar"."""
    names = [day.lower() for day in re.findall(r"[^\W\d_]{3,}", found[0])]
    if all(name not in WEEK for name in names) or ({*names} <= WEAK_DAYS and {*names} != {"mar", "vie"}):
        return found[0]
    out = re.sub(rf"(?i)(?<!\w)({SHORT_DAYS})(?!\w)\.?", one_day, found[0].removesuffix("."))
    out = re.sub(r" ?[-–] ?", " a ", re.sub(r" ?/ ?", " y ", out))
    ends = found[0][-1] == "." and re.match(rf"\s*$|\s+{CAPITAL}", found.string[found.end() :])
    return out + ("." if ends else "")


def one_day(found: re.Match[str]) -> str:
    """The whole name of a day, with the capital of its short form."""
    name = WEEK[found[1].lower()]
    return name.capitalize() if found[1][0].isupper() else name


def day_letters(found: re.Match[str]) -> str:
    """Say "L-X-V" as a list, but "L-J" as a range."""
    names = [DAY_LETTERS[letter] for letter in re.findall("[LMXJVSD]", found[0])]
    if len(names) == 2:
        return f"{names[0]} {'y' if re.search('[y/,]', found[0]) else 'a'} {names[1]}"
    return f"{', '.join(names[:-1])} y {names[-1]}"


def titled(found: re.Match[str]) -> str:
    """Say "la Ing. Ruiz" as "la ingeniera Ruiz" and "Ing. Ruiz" as "ingeniero Ruiz"."""
    said = TITLES[found[2].lower()]
    her = bool(found[1]) or re.match(rf"(?:{WOMEN})(?!\w)", found.string[found.end() :]) is not None
    said += ("a" if her else "") if said.endswith("r") and said != "ingenier" else "a" if her else "o"
    return f"{found[1] or ''}{said.capitalize() if found[2][0].isupper() and not found[1] else said} "


def included(found: re.Match[str]) -> str:
    """Say "gastos incl." as "gastos incluidos"."""
    ends = re.search(r"(os|as|a)$", found[1])
    ending = "o" if not ends or found[1].isupper() else ends[1]
    return f"{'expensas' if found[1].startswith('exp') else found[1]} incluid{'as' if found[1] == 'exp.' else ending}"


def nearest(found: re.Match[str]) -> str:
    """Say "Próx. cita" as "Próxima cita"."""
    her = re.match(r"cita|\w+a(?!\w)|\w+i[óo]n(?!\w)|clase", found.string[found.end() :])
    return f"{found[1]}róxim{'a' if her else 'o'} "


def halved(found: re.Match[str]) -> str:
    """Say "1 kg y 1/2" as "1 kilo y medio"."""
    one, more, half = next(said for short, said in HALVED.items() if re.fullmatch(short, found[2]))
    return f"{found[1]} {one if found[1] == '1' else more} y {half}"


HALVED = {
    r"kg|kilos?": ("kilo", "kilos", "medio"), r"l|litros?": ("litro", "litros", "medio"),
    r"hs?|horas?": ("hora", "horas", "media"), r"años?": ("año", "años", "medio"),
    r"mes(?:es)?": ("mes", "meses", "medio"), r"m|metros?": ("metro", "metros", "medio"),
    r"km": ("kilómetro", "kilómetros", "medio"), r"tazas?": ("taza", "tazas", "media"),
    r"días?": ("día", "días", "medio"),
}  # fmt: skip


def with_cents(found: re.Match[str]) -> str:
    """Say a price without a sign: "Menú 12,50" as "Menú 12 con 50"."""
    return found[0] if found[3] == "00" else f"{found[1]}{found[2]} con {int(found[3])}"


# Short forms, days, hours and prices as people type them in adverts and notes. They come before all others.
NOTES = (
    # Days.
    (DAY_LIST, day_list),
    (LETTER_DAYS, day_letters),
    (r"(?<![\w-])S y D(?![\w-])", "sábados y domingos"),
    (r"(?<![\w./@-])((?i:miérc?|mié|sáb|juev))(?!\w)\.?(?=[ ,;:?!)]|$)(?!$)", one_day),
    (r"(?<![\w./@-])((?i:miérc?|mié|sáb|juev))(?!\w)", one_day),
    (rf"{ONE_DAY}\.? (?={AT})", lambda m: f"{one_day(m)} "),
    (rf"{ONE_DAY}\. (?=\d\d?(?![\d.,]))", lambda m: f"{one_day(m)} "),
    (rf"{ONE_DAY}(?<!mar)(?<!Mar)\.? (?=noche|tarde|por la|a las? \d|a mediodía)", lambda m: f"{one_day(m)} "),
    (
        (
            r"(?<!\w)((?:[Ee]l|[Ee]ste|[Pp]róximo|[Pp]asado|[Cc]ada|[Hh]oy|[Dd]el|[Aa]l) )(lun"
            r"|mart|mie|jue|vier?|sab|dom)"
            r"(?!\w)(?:\.(?!\s*$))?"
        ),
        lambda m: m[1] + WEEK[m[2]],
    ),
    (r"(?<![\w.])([Dd])om\.?(?= (?:cerrad|abiert|y fest))", r"\1omingos"),
    (r"(?i)(?<=cerrado )(?:los )?dom(?!\w)\.?(?= |,|$)", "domingos"),
    (r"(?<![\w.])([Ff])est\.(?=\s*(?:[,;)]|$|[a-z\d]))", r"\1estivos"),
    (rf"(?<=[a-zà-ÿ] )(\d)-(?={CAPITAL}[a-zà-ÿ]+(?: {CAPITAL}[a-zà-ÿ]+)? \d(?!\w))", r"\1, "),
    (rf"(?<!\w)([Dd]e {CLOCK})\.([0-5]\d)(?= a {CLOCK}(?:[.:]\d\d)? ?h)", r"\1:\2"),
    # Hours: "20.30 h", "sáb. 7.30-20", "Llegada 8.59".
    (
        rf"(?<![\w.,:/-])(?<!dura )(?<!tarda )(?<!unas )({CLOCK})[.:]([0-5]\d) ?(?:h|hs|hrs)(?![\w/])(?:\.(?!\s*$))?",
        r"\1:\2 horas",
    ),
    (
        (
            rf"(?i)(?<!\w)((?:{DAY_NAMES}|\d (?:de )?(?:{MONTHS})|llegadas?|salidas?|tren|apertura"
            r"|cierre|inicio|horario|misa"
            rf"|abierto)(?: de|,|:)? )({CLOCK})\.([0-5]\d)(?![\w%€$]|[.,]\d| ?(?:€|euros|kg|km|m|puntos)(?!\w))"
        ),
        r"\1\2:\3",
    ),
    (
        rf"(?<![\w.,:/-])({CLOCK}:[0-5]\d) ?[-–] ?({CLOCK})(?:[.:]([0-5]\d))?(?![\w%€$/-]|[.,:]\d)",
        lambda m: f"{m[1]} a {m[2]}" + (f":{m[3]}" if m[3] else ""),
    ),
    (
        (
            rf"(?i)(?<!\w)((?:{DAY_NAMES}|horario|abierto)(?: de|,|:)? {CLOCK}) ?[-–] ?({CLOCK})\."
            r"([0-5]\d)(?![\w%€$]|[.,]\d)"
        ),
        r"\1 a \2:\3",
    ),
    (r"(?<=\d) ?([aApP])[mM](?!\w)", lambda m: f" {m[1].lower()}. m."),
    (r"([ap]\. m\.) ?[-–] ?(?=\d{1,2}(?::\d\d)? [ap]\. m\.)", r"\1 a "),
    (r"(?i)([ap]\.? ?m\.? (?:a|-|–) )12 ?m(?!\w)\.?", r"\g<1>12 del mediodía"),
    (r"(?i)(?<!\w)((?:las?|tipo|sobre las) \d{1,2}) y 1/2(?![\w/])", r"\1 y media"),
    (r"(?i)(?<!\w)((?:las?) \d{1,2}) y 1/4(?![\w/])", r"\1 y cuarto"),
    (
        (
            r"(?i)(?<!\w)((?:tard|dur|demor|cocción|preparación|horneado|tiempo(?: total)?|"
            r"(?<=[oó] )en)\w*:? )1 ?h ?([0-5]\d)(?!\w)"
        ),
        r"\g<1>1 hora \2 minutos",
    ),
    (
        (
            r"(?i)(?<!\w)((?:tard|dur|demor|cocción|preparación|horneado|tiempo(?: total)?|"
            r"(?<=[oó] )en)\w*:? )([2-9]) ?h ?([0-5]\d)(?!\w)"
        ),
        r"\1\2 horas \3 minutos",
    ),
    # Dates.
    (rf"(?i)(?<!\w)(del )(\d\d?) ?[-–] ?(\d\d?) (?:de )?({MONTHS})(?!\w)", r"\1\2 al \3 de \4"),
    (rf"(?i)(?<![\w.,/-])(0?[1-9]|[12]\d|3[01]) ({MONTHS})(?!\w)", r"\1 de \2"),
    (
        (
            r"(?i)(?<!\w)(el |del |al |día |desde |fecha:? )(0?[1-9]|[12]\d|3[01])-(0?[1-9]|1[0-2])-"
            r"(\d\d)(?![\w/-]|[.,]\d)"
        ),
        r"\1\2/\3/\4",
    ),
    (r"(?<!\S)(0?[1-9]|[12]\d|3[01])-(0?[1-9]|1[0-2])-(2\d)(?=$| a las)", r"\1/\2/\3"),
    (r"(?<=\d )((?i:ene|feb|abr|jun|jul|ago|sept?|oct|nov|dic))\.(?=, | [a-zà-ÿ])", r"\1"),
    (r"(?<!\w)S\. ?(?=X[XVI]*(?!\w))", "Siglo "),
    # Things with a number.
    opened(
        "ext=extensión, desp.=despacho, of.=oficina, ofic=oficina, apto=apartamento, apt=apartamento, "
        "dpto=departamento, "
        "depto=departamento, mza=manzana, mz.=manzana, km.=kilómetro, ejs.=ejercicios, cód=código, cod.=código, "
        "apdo=apartado, ap.=apartado, fra=factura, pp.=páginas, cta=cuenta, c.p.=código postal, int.=interior, "
        "sem.=semana, admón=administración, esc.=escalera, pta.=puerta, plta=planta, pl.=planta, hab.=habitación, "
        "cel=celular, wsp=WhatsApp, wasap=WhatsApp, tlfn=teléfono, tlf.=teléfono",
        rf"{NUMBER}",
    ),
    opened("esc.=escalera, pta.=puerta, of.=oficina, blq.=bloque, bl.=bloque", rf"{CAPITAL}(?!\w)"),
    opened("ej.=ejercicio", r"\d", r"(?<!p\. )(?<!\bpor )"),
    opened("exp.=expediente", r"(?:n[º°.]+ ?)?\d+[/-]\d"),
    # Streets, houses and companies.
    opened(
        "plza=plaza, plz.=plaza, pza=plaza, pl.=plaza, pº=paseo, p.º=paseo, p°=paseo, urb.=urbanización, "
        "edif=edificio, "
        "edf.=edificio, gta.=glorieta, pje=pasaje, psje=pasaje, bv=bulevar, blvd=bulevar, bvar=bulevar, "
        "diag.=diagonal, "
        "avda=avenida, ctra=carretera, bº=barrio, b.º=barrio, rda.=ronda, trav.=travesía, "
        "pol. ind.=polígono industrial, "
        "bco.=Banco, hnos.=Hermanos, cnel=coronel, tte.=teniente, cmdte=comandante, sgto=sargento, gob.=gobernador, "
        "pdte=presidente, pte.=presidente, hno.=hermano, hna.=hermana, mtro.=maestro, mtra.=maestra, dña=doña, "
        "sr=señor, sra=señora, dr=doctor, dra=doctora",
        rf"(?:del? (?:l[ao]s? )?|l[ao]s? )?{CAPITAL}[\wà-ÿ]",
    ),
    (r"(?<![\w.])Av (?=[A-ZÁÉÍÓÚÑ][a-zà-ÿ])", "Avenida "),
    (rf"(?<![\w./])((?i:la |una ))?((?i:ing|arq|lic|abo?g|psic|prof))\. ?(?={CAPITAL}[a-zà-ÿ])", titled),
    (rf"(?:(?<=^)|(?<= [ya] )|(?<= de )|(?<= con )|(?<=[a-z], ))D\. (?=(?:{DONS})(?!\w))", "don "),
    (
        (
            r"(?i:(?<!\w)((?:de|en|a|por|hospital|iglesia|colegio|parroquia|calle|plaza|avenida|fiestas?|día|barrio) ))"
            rf"S\. ?(?=(?:{SAINTS})(?!\w))"
        ),
        r"\1San ",
    ),
    (r"(?<!\w)([Vv])da\. (?=de )", r"\1iuda "),
    (
        (
            r"(?i)(?<!\w)((?:calle|carrera|cra|kra|cr|cl|avenida|avda|av|diagonal"
            r"|transversal)\.? \d+ ?[a-z]?(?: bis| sur"
            r"| norte)? ?)(?:#|n[º°]|no\.) ?(\d+[a-z]?) ?- ?(\d+)(?!\w)"
        ),
        r"\1número \2, \3",
    ),
    # Words that need no number.
    (r"(?<!\w)([Pp])(?:/ej|or ej)(?!\w)\.?", r"\1or ejemplo"),
    (r"(?<!\w)([Dd])es\.? (?=incl)", r"\1esayuno "),
    (r"(?<!\w)([Hh])ab\.(?= (?:doble|individual|triple|matrim|priv|compart))", r"\1abitación"),
    (r"(?<!\w)([Ee])nv\.(?= (?:grat|incl|a |en ))", r"\1nvío"),
    (r"(?<!\w)([Dd])est\. ?(?=[A-ZÁÉÍÓÚÑ])", r"\1estino "),
    (r"(?<=² )constr?\.?(?=\s*(?:[,.;]|$))", "construidos"),
    (r"(?<!\w)([Aa])sc\.(?=\s*(?:,|$))", r"\1scensor"),
    (r"(?<=[a-zà-ÿ] )T\. (?=(?:[SML]|X{1,3}L)(?![\w.]))", "talla "),
    (r"(?<!\w)([Cc])ol\. ?(?=n[º°.])", r"\1olegiado "),
    (r"(?<= de )prop\.(?=\s*(?:,|$|C/|c/|\w))", "propietarios"),
    (r"(?<!\w)t/carnet(?!\w)", "tamaño carnet"),
    (r"(?<=\d) x (?=(?:anch|alt|larg|fond|prof))", " por "),
    (r"(?<!\w)([Hh]uevos )doc\.?(?!\w)", r"\1docena"),
    (r"(?<!\w)vs(?![\w.])", "versus"),
    (r"(?<=[\d€])/fam(?!\w)\.?", " por familia"),
    (r"(?<=\d) ?h/sem(?:ana|\.)?(?!\w)", " horas a la semana"),
    (r"(?<=\d) ?h/(día|mes)(?!\w)", r" horas al \1"),
    (r"(?i)(?<!\w)(dosis|vacuna|bebé)( a los \d\d?) ?m(?!\w)", r"\1\2 meses"),
    (r"(?<![\w.,])(\d\d?) ?a y (\d\d?) ?m(?!\w)", r"\1 años y \2 meses"),
    (r"(?<![\w.,°'])(\d{2,3})'(?= \d+(?:,\d\d)? ?€|(?: \+ | por ))", r"\1 minutos"),
    (r"(?<!\w)([Pp]lazos?|[A-Za-zà-ÿ]+|exp\.) incl\.?(?=\s*(?:[,.;)]|$)|\s)", included),
    (r"(?<!\w)([Pp])róx\. ", nearest),
    (r"(?<!\w)([Vv])el\. ?m[áa]x\.?", r"\1elocidad máxima"),
    (r"(?<!\w)([Tt])emp\. ?m[áa]x\.?", r"\1emperatura máxima"),
    (r"(?<!\w)([Tt])emp\. ?m[íi]n\.?", r"\1emperatura mínima"),
    (r"(?i)(?<!\w)cta\.? cte(?!\w)\.?", "cuenta corriente"),
    (r"(?<!\w)([Vv])el\. ", r"\1elocidad "),
    (r"(?<!\w)Ej\.?(?=:)", "Ejemplo"),
    (r"(?<!\w)ej\.?(?=:)", "ejemplo"),
    (r"(?<!\w)P\. ?D\.?(?=:)|(?<!\w)PD(?=:)", "Posdata"),
    (r"(?<=\d%) dcto(?!\w)\.?", " de descuento"),
    (r"(?<=\d%) dto(?!\w)\.?", " de descuento"),
    (r"(?<!\w)([Cc])/ ?(?=\d{1,2} ?(?:h|hs|hrs|horas|días?|min)(?!\w))", r"\1ada "),
    (r"(?<![\w/])c/ ?(?=[a-zà-ÿ]{2})", "con "),
    (r"(?<![\w/.])s/ ?(?!ref|fra)(?=[a-zà-ÿ]{3})", "sin "),
    (r"(?<![\w/.])p/ ?(?=[a-zà-ÿ]{2}|\d)", "para "),
    (r"(?<=\d) ?v(?:eces)?/d[íi]a(?!\w)", " veces al día"),
    # "4 series x 10", "2 personas x 20 €".
    (r"(?<=[a-zà-ÿ.°C)] )(?<!eje )(?<!iable )(?<!valor )(?<!letra )x (?=\d)", "por "),
    # Things after their number.
    several(
        "pers=persona/personas, dorm=dormitorio/dormitorios, amb=ambiente/ambientes, cáps=cápsula/cápsulas, "
        "caps=cápsula/cápsulas, amp.=ampolla/ampollas, rep=repetición/repeticiones, ud=unidad/unidades, "
        "u.=unidad/unidades, paq=paquete/paquetes, bot.=botella/botellas, págs=página/páginas, pág.=página/páginas, "
        "cv=caballo/caballos, lpm=latido por minuto/latidos por minuto, alum.=alumno/alumnos, plz.=plaza/plazas, "
        "pax=persona/personas, tab.=tableta/tabletas, cuch.=cucharada/cucharadas, ptos=punto/puntos, "
        "ad.=adulto/adultos, vel.=velocidad/velocidades, doc.=docena/docenas"
    ),
    (r"(?i)(?<=\d) ?(?:mts?|mtrs?)[2²](?!\w)", " m²"),
    (r"(?<=\d) ?mm[2²](?!\w)", " milímetros cuadrados"),
    (r"(?<=, )([2-5])p(?=\s*(?:[,.;]|$))", r"\1 puertas"),
    (
        r"(?i)(\d\d?\.?(?:[ºª°]|er|do|ro|to)) (bach|trim|cuatr|cuat|bim|ed|pl)\.(?!\s*$)",
        lambda m: f"{m[1]} {TERMS[m[2].lower()]}",
    ),
    (r"(?<=\d[º°]) ?sem\.(?!\s*$)", " semestre"),
    (r"(?<=\d )t-shirts?(?!\w)", "camisetas"),
    (r"(?<=\d )(A)([3-6])(?!\w)", r"\1 \2"),
    # Parts and halves.
    (rf"(?<![\w.,/-])(\d+) ?({'|'.join(HALVED)}) y (?:1/2|½)(?![\w/])", halved),
    (
        (
            r"(?<![\w.,/-])(?<!\d )(1/3|2/3|1/4|3/4) (?=(?:tazas?|cucharad\w+|copas?|litros?"
            r"|kilos?|vasos?|horas?|libras?"
            r"|pulgadas?|latas?|barras?|paquetes?)(?!\w))"
        ),
        r"\1 de ",
    ),
    # Degrees.
    (r"(?<![\w.,)-])-(\d\d?) ?º(?!\w)", r"-\1 grados"),
    (
        r"(?i)(?<!\w)(m[áa]x|m[íi]n)(\w*)\.?(:? -?\d\d?) ?º(?!\w)(?! (?:piso|puesto))",
        lambda m: f"{lowest(m)}{m[3]} grados",
    ),
    (r"(?<=\ba )(2\d0) ?º(?!\w| ?C)", r"\1 grados"),
    # Prices. In a short line alone: "Naranjas a 0,99", "2 kg x 1,50", "Vestido 39,95".
    (r"(?<!\w)x (\d{1,3}),(\d\d)(?=\s*(?:, |\.?$))", r"por \1,\2"),
    (
        NO_NUMBER + r"[^\W\d_][^.,;:!?\n]{2,40} (?:a|por) )(\d{1,3}),(\d\d)(?=\s*$)",
        with_cents,
    ),
    (
        NO_NUMBER + r"[^\W\d_][^.,;:!?\n]{2,40}[^\W\d_]{3} )([1-9]\d{0,2}),(9[059])(?=\s*$)",
        with_cents,
    ),
    (r"(?<=[a-zà-ÿ²\d], )()([1-9]\d{0,2}),(\d\d)(?=\s*$)", with_cents),
    (
        rf"(?i)(?<!\w)((?:{GOODS})(?: [^\W\d_]+| \+){{0,2}}:? )([1-9]\d{{0,2}}),(\d\d)(?=\s*(?:[,;.()](?!\d)|$))",
        with_cents,
    ),
    (r"(?i)(?<!\w)(son )([1-9]\d{0,2}),(\d\d)(?= en total|\s*(?:[,;.)](?!\d)|$))", with_cents),
    (
        (
            r"(?<![\w.,/€$-])(?<![€$] )()([1-9]\d{0,2}),(\d\d)(?= (?:(?:el|la) (?:kilo|kg|unidad|ud"
            r"|litro|docena|caja|pieza|noche|hora)"
            r"|cada un[oa]|c/u)(?!\w))"
        ),
        with_cents,
    ),
    (
        rf"(?<![\w.,/€$-])(?<![€$] )([1-9]\d{{0,2}}),(\d\d) ?/ ?({'|'.join(PER)})(?![\w/])",
        lambda m: f"{m[1]}{'' if m[2] == '00' else f' con {int(m[2])}'} {PER[m[3]]}",
    ),
    (r"(?<=[a-zà-ÿ])/pers(?:ona)?(?!\w)\.?", " por persona"),
    (r"(?<!\w)Bs\.? ?(\d[\d.,]*\d|\d)(?!\w)", r"\1 bolívares"),
    (r"(?<!\w)Q\.? ?(\d+(?:[.,]\d\d)?)(?= (?:por|al|cada|la|el) )", r"\1 quetzales"),
)
TERMS = {
    "bach": "bachillerato", "trim": "trimestre", "cuatr": "cuatrimestre", "cuat": "cuatrimestre", "bim": "bimestre",
    "ed": "edición", "pl": "planta",
}  # fmt: skip
# Short forms that mean one thing wherever they stand.
ALWAYS = rules.Shorts(
    rules.pairs(
        "atte.=atentamente, admón.=administración, dcto.=descuento, rte.=remitente, vto.=vencimiento, "
        "vcto.=vencimiento, vda.=viuda, hnos.=hermanos, mín.=mínimo, máx.=máximo, fdo.=firmado, ntro.=nuestro, "
        "tels.=teléfonos, tfnos.=teléfonos, obs.=observaciones, cód.=código, ref.=referencia, apdo.=apartado, "
        "plza.=plaza, urb.=urbanización, edif.=edificio, fra.=factura, bach.=bachillerato, trim.=trimestre, "
        "cuatr.=cuatrimestre, prep.=preparación, vac.=vacuna, cad.=caducidad, desc.=descuento, máx=máximo, mín=mínimo, "
        "ptas.=pesetas, aprox.=aproximadamente"
    )
)
LABELLED = re.compile(
    r"(?i)(?<!\w)((?:m[óo]vil|celular|cel|whatsapp|wasap|contacto)\.?:? (?:al )?)(\(?\d{2,5}\)?"
    r"(?:[ -]\d{2,5}){1,5})(?![\w-]|[.,]\d)"
)
MONTHLY = re.compile(r"(?<![\w.,€$-])(?<![€$] )[2-9]\d\d(?= (?:al mes|mensuales)(?!\w))")
# "hasta 31.12"
UNTIL = re.compile(
    r"(?i)(?<!\w)((?:hasta|desde|a partir|antes)(?: del?)?(?: el| día)? )(0?[1-9]|[12]\d|3[01])\.(0[1-9]|1[0-2])"
    r"(?=\s*(?:[,;!)]|\.?$))"
)
# "200/mes" are euros or other money.
FLAT = re.compile(r"(?<![\w.,/€$-])(?<![€$] )([1-9]\d*) ?/ ?(mes|día|semana|persona|pers|noche|hora|año)(?![\w/])")
EXPIRES = re.compile(
    r"(?i)(?<!\w)((?:caducidad|vencimiento|vence|caduca|válido hasta|cad)\.?:? )(0[1-9]|1[0-2])/(2\d)(?![\w/])"
)


def lowest(found: re.Match[str]) -> str:
    """The word of "Mín." or "máx.", with what it had after it."""
    if found[2]:
        return found[1] + found[2]
    said = "mínima" if found[1].lower().startswith("m") and found[1][1].lower() in "íi" else "máxima"
    return said.capitalize() if found[1][0].isupper() else said


# How the text is written in one way before numbers are looked for.
WRITTEN = (
    (r"(?<![\w@])([Tt])fno\.?(?!\w)", r"\1eléfono"),
    rules.chat(CHAT),
    # "1 Tb" is a size of a disk.
    (rf"{rules.CHAT_START}(?<!\d )(?<!\bum )(?<!\bun )([Tt])b{rules.CHAT_END}", r"\1ambién"),
    (
        (
            rf"{rules.CHAT_START}(?<![-–•*] )(?<!letra )(?<!carga )(?<!valor )(?<!variable )(?<!\b\w y )(?<!\b\w, )"
            r"q(?= [^\W\d_]{2}| [a\d]|[?!,])"
        ),
        "que",
    ),
    (rf"{rules.CHAT_START}Q(?= (?:hora|horas|día|bueno|bien|guay|tal|haces|pasa|no|te|me|se|es|si)(?!\w))", "Que"),
    (rf"{rules.CHAT_START}[xXpP]q{rules.CHAT_END}", why),
    (rf"{rules.CHAT_START}(?<!\d )x (?=(?:fa|favor|eso|todo|ti|mí|mi|aquí|ahora|la|el|internet)(?!\w))", "por "),
    (
        (
            r"(?<=[a-zà-ÿ]{2} )(?<!eje )(?<!iable )(?<!valor )(?<!letra )(?<!nita )x (?=(?!(?:es|de|en|son"
            r"|se)(?!\w))[a-zà-ÿ]{2})"
        ),
        "por ",
    ),
    (r"(?<![\w./])c/u(?!\w)", "cada uno"),
    (r"(?<!\w)(?<!\bel )([Ss])/n(?![\w/])", r"\1in número"),
    # "antes d los": "vitamina d" is a letter.
    (
        (
            r"(?<=[a-zà-ÿ]{2} )(?<!vitamina )(?<!letra )(?<!clase )(?<!grupo )(?<!punto )(?<!pl"
            r"an )(?<!opción )(?<!apartado )(?<!inciso )(?<!tipo )(?<!sección )d (?=[a-zà-ÿ]{2})"
        ),
        "de ",
    ),
    # Days and months.
    (r"(?<!\w)([Mm])ar\. (?=\d{1,2} de )", r"\1artes "),
    (r"(?<!\w)([Ll])un\.? (?=\d)", r"\1unes "),
    (r"(?<![\w-])L ?[-–] ?V(?![\w-])", "lunes a viernes"),
    (r"(?<![\w-])L ?[-–] ?D(?![\w-])", "lunes a domingo"),
    # Room, page, telephone and other things with a number.
    (rf"(?<![\w.,])1 hab(?!\w){STOP}", "1 habitación"),
    (rf"(?<![\w.,])([2-9]|1\d) habs?(?!\w){STOP}(?!/)", r"\1 habitaciones"),
    (rf"(?<=\d) habs?(?!\w){STOP}(?!/)", " habitantes"),
    (r"(?<!\w)([Hh])ab\.? (?=\d)", r"\1abitación "),
    (r"(?<!\w)([Pp])[áa]g\.? ?(?=\d)", r"\1ágina "),
    (r"(?<!\w)([Pp])[áa]gs\.? ?(?=\d)", r"\1áginas "),
    (r"(?<!\w)([Aa])rt (?=\d)", r"\1rtículo "),
    (r"(?<!\w)([Vv])ol (?=\d)", r"\1olumen "),
    (r"(?<!\w)([Tt])el (?=\+?\d)", r"\1eléfono "),
    (r"(?<!\w)([Rr])ef\. ?(?=\d)", r"\1eferencia "),
    (r"(?<!\w)([Mm])áx\.?(?= \d)", r"\1áximo"),
    (r"(?<!\w)([Mm])ín\.?(?= \d)", r"\1ínimo"),
    (r"(?<!\w)([Aa])prox(?![\w.])", r"\1proximadamente"),
    (r"(?<=%) ?[Dd]to(?!\w)\.?|(?<!\w)dto\.?(?= (?:del )?\d+ ?%)", " descuento"),
    # A unit after a word: "a 5:30 el km", "3 € el kg".
    (rf"{ONE}kg(?![\w/²])", r"\1kilo"),
    (rf"{ONE}km(?![\w/²]|\.\w| ?\d)", r"\1kilómetro"),
    (rf"{ONE}m[²2](?![\w/])", r"\1metro cuadrado"),
    (rf"{ONE}[kK][wW]h(?![\w/])", r"\1kilovatio hora"),
    (rf"{MANY}kg(?![\w/²])", r"\1kilos"),
    (rf"{MANY}km(?![\w/²]|\.\w| ?\d)", r"\1kilómetros"),
    (rf"{ONE}km/h(?!\w)", r"\1kilómetro por hora"),
    (r"(?<=[a-z] )km/h(?!\w)", "kilómetros por hora"),
    (rf"{MANY}m[²2](?![\w/])", r"\1metros cuadrados"),
    (rf"{MANY}[kK][wW]h(?![\w/])", r"\1kilovatios hora"),
    (r"(?<![\w.,])(0\d{2,}) ?[kK][wW]h(?![\w/])", r"\1 kilovatios hora"),
    (r"(?<![\w.,])(0\d{2,}) ?m[³3](?![\w/])", r"\1 metros cúbicos"),
    (r"(?<![\w.,:/-])0([1-9]) (?=(?:min|h|hs|hrs|seg|kg|km|cm)(?!\w))", r"\1 "),
    # "5v 2A", "corriente de 10A": "calle 10A" is a house.
    (rf"(?<![\w.,/-])({VOLTS}) ?[vV] ?[/,y]? ?(\d{{1,2}}(?:[.,]\d)?) ?A(?!\w)", volts),
    (rf"(?<![\w.,/-])(?<!\bf\. )(?<!fol\. )({VOLTS})v(?!\w)", r"\1 V"),
    (
        r"(?i)((?<!\w)(?:corriente|fusible|magnetotérmico|intensidad|disyuntor)[^\d\n.]{0,20}\d+) ?A(?!\w)",
        r"\1 amperios",
    ),
    # A range of whole hours: "de 13:00 a 16:00 h".
    (r"(?<![\w:.,])0?(\d{1,2}):00 ?(?:h|hs|hrs)(?![\w/])(?:\.(?=\s+[a-zà-ÿ\d(]))?", r"\1 horas"),
    # "1,90 m" is "un metro noventa".
    (rf"{ALONE}1[.,]([1-9]\d) ?m(?![\w/²³]|\. ?\w)", r"un metro \1"),
    (rf"{ALONE}([2-9])[.,]([1-9]\d) ?m(?![\w/²³]|\. ?\w)", r"\1 metros \2"),
    (DUE, r"\1\2 con \3"),
    # "4 1/2 horas" is "cuatro horas y media".
    (rf"{ALONE}(\d{{1,2}}) ?(?:1/2|½) ({HALVES_A})(?!\w)", lambda m: f"{counted(m)} y media"),
    (rf"{ALONE}(\d{{1,2}}) ?(?:1/2|½) ({HALVES_O})(?!\w)", lambda m: f"{counted(m)} y medio"),
    (r"(?<=\d) ?r\.p\.m\.?(?!\w)", " rpm"),
    # Signs.
    (r"(?<![\w+#.-])(AB|[AB0O]|Rh|RH)\+\+\+(?![\w+])", r"\1 más más más"),
    (r"(?<![\w+#.-])(AB|[AB0O]|Rh|RH)\+\+(?![\w+])", r"\1 más más"),
    (r"(?<![\w+#.-])(AB|[ABO]|Rh|RH)\+(?![\w+])", r"\1 más"),
    (rules.TIMES, "por "),
    (r"(?<![\w.,/-])1(?= ?[¿¡])", "uno"),
)


class Rules(rules.Rules):
    def __init__(self, language: Language) -> None:
        super().__init__(language)
        self.months = {short: month for month in language.months for short in (month.lower(), month[:3].lower())}
        self.months |= dict.fromkeys(["sept", "set"], language.months[SEPTEMBER - 1])
        months = rules.either([*self.months])
        self.written = rules.written(WRITTEN)
        self.noted = rules.written(NOTES)
        # "6-8 dic", "mié 12 mar"
        self.spoken_date = re.compile(
            r"(?<![\w.,/])((?:(?<!\d-)\d\d? ?[-–] ?\d\d?)|(?<=(?i:lun|mar|mié|jue|vie|sáb"
            r"|dom) )\d\d?|\d\d?(?= (?:mar|may|set)(?:$|,|\.| a las)))"
            rf" ((?i:{rules.either([m[:3] for m in language.months] + ['sept', 'set'])}))(?!\w)(?:\.(?!\s*$))?"
        )
        self.named_date = re.compile(
            rf"(?<![\w.,/-])(\d\d?)[-/]((?i:{months}))\.?[-/]((?:20)?\d\d)(?![\w/-])"
            r"|(?<![\w.,/-])(\d\d?[ºo°]?) de ("
            rf"(?i:{rules.either([m[:3] for m in language.months if m != 'mayo'] + ['sept', 'set'])}))"
            r"(?!\w)(?:\.(?!\s*$))?"
        )
        # "sept. 2024", "dic/2024": "mar 2024" is a month too, as no weekday stands before a year.
        short = rules.either([name for name in self.months if len(name) < 5 and name not in language.months])
        self.short_month = re.compile(
            rf"(?<![\w./-])((?i:{short}))(?:\.? |/|\. ?/ ?)(?=(?:19|20)\d\d(?![\w/-]|[.,]\d))"
        )
        self.dotted_date = re.compile(rf"(?<![\w.,])(\d{{1,2}})([./])((?i:{months}))\2((?:19|20)\d\d)(?!\w|[.,]\d)")

    def _month_year(self, found: re.Match[str]) -> str:
        if LAW.search(found.string[max(0, found.start() - 30) : found.start()]):
            return found[0]
        return f"{self.language.months[int(found[1]) - 1]} de {found[2]}"

    def prepare(self, text: str) -> str:
        text = self.dotted_date.sub(lambda m: f"{m[1]} de {self.months[m[3].lower()]} de {m[4]}", text)
        text = GLUED.sub(r"\1 ", text)
        text = ORDINAL.sub(ordinal, text)
        say = self.language.unbent
        text = SCORE.sub(lambda m: f"{m[1]}{say(int(m[2]))} a {say(int(m[3]))}", text)
        text = ANGLE.sub(r"\1°", text)
        if "$" in text and PESOS.search(text) and not DOLLARS.search(text):
            text = PRICE.sub(lambda m: f"{m[1].replace(',', '.')} pesos", text)
        text = SIGN_GLUED.sub(" ", text)
        text = MONTH_YEAR.sub(self._month_year, text)
        text = HOURS.sub(lambda m: hours_and_minutes(self.language, m, " "), text)
        return self._everyday(text.replace("\u00a0", " ").replace("\u202f", " "))

    def _everyday(self, text: str) -> str:
        """Short forms, days, units and scores as people type them."""
        text = self._notes(text)
        text = rules.dialled(
            self.language,
            rules.english_dates(self.language, rules.dashed_dates(text), " de "),
            "asterisco",
            "almohadilla",
        )
        text = CASE.sub(lambda m: rules.spelled(self.language, m[0]), text)
        text = CODE.sub(lambda m: f"{m[1]}{rules.spelled(self.language, m[2])}", text)
        text = IDENTITY.sub(lambda m: f"{rules.spelled(self.language, m[1])} {m[2]}", text)
        text = self.short_month.sub(self._short_month, text)
        text = DAY.sub(self._day, text)
        text = DAY_AND_HOUR.sub(lambda m: f"{int(m[1])} de {self.language.months[int(m[2]) - 1]}", text)
        text = WARM.sub(self._warm, text)
        text = MATCH.sub(self._match, text)
        say = self.language.unbent
        text = WON.sub(lambda m: f"{m[1]}{say(int(m[2]))} a {say(int(m[3]))}", text)
        return self.written(text)

    def _notes(self, text: str) -> str:
        """What stands in notes and adverts: days, prices without a sign, short forms and telephone numbers."""
        language = self.language
        text = self.spoken_date.sub(lambda m: f"{m[1]} de {self.months[m[2].lower()]}", text)
        text = self.named_date.sub(self._named_date, text)
        text = FLAT.sub(lambda m: f"{language.unbent(int(m[1]))} {PER[m[2]]}", text)
        text = ALWAYS.open(self.noted(text))
        text = UNTIL.sub(lambda m: f"{m[1]}{int(m[2])} de {language.months[int(m[3]) - 1]}", text)
        text = EXPIRES.sub(lambda m: f"{m[1]}{language.months[int(m[2]) - 1]} de 20{m[3]}", text)
        # "650 al mes" are euros or pesos.
        text = MONTHLY.sub(lambda m: language.unbent(int(m[0].replace(".", ""))), text)
        return LABELLED.sub(lambda m: f"{m[1]}{self._telephone(m[2])}", text)

    def _telephone(self, digits: str) -> str:
        groups = re.findall(r"\d+", digits)
        if not 7 <= sum(map(len, groups)) <= 13:
            return digits
        short = (
            self.language.unbent(int(g)) if len(g) < 4 and g[0] != "0" else rules.spelled(self.language, g)
            for g in groups
        )
        return ", ".join(short)

    def _named_date(self, found: re.Match[str]) -> str:
        """Say "15-ene-2025" and "1 de ene." with the whole name of the month."""
        month = self.months[(found[2] or found[5]).lower()]
        if found[5]:
            return f"{found[4]} de {month}"
        return f"{found[1]} de {month} de {found[3] if len(found[3]) == 4 else f'20{found[3]}'}"

    def _short_month(self, found: re.Match[str]) -> str:
        """Say "Dic. 2024" as "Diciembre de 2024", but in "15 dic. 2024" the date is read later."""
        if re.search(r"\d (?:de )?$", rules.ahead(found.string, found.start())):
            return found[0]
        month = self.months[found[1].lower()]
        return f"{month.capitalize() if found[1][0].isupper() else month} de "

    @staticmethod
    def _warm(found: re.Match[str]) -> str:
        """Say "hace 41º en Sevilla" as degrees, as "el 41º" and "el puesto 41º" are ordinals."""
        return (
            f"{found[1]} grados" if found["sure"] or HEAT.search(rules.ahead(found.string, found.start())) else found[0]
        )

    def _day(self, found: re.Match[str]) -> str:
        day, month = int(found[2]), int(found[3] or found[4])
        if found[4] and (day, month) in PARTS | {(24, 7)}:
            return found[0]
        return f"{found[1]}{day} de {self.language.months[month - 1]}"

    def _match(self, found: re.Match[str]) -> str:
        """The points of a match between two names. "3 - 5" may be a range, "3 - 1" is none."""
        one, two = int(found[1]), int(found[3])
        team = TEAM.search(rules.ahead(found.string, found.start()))
        if not team or max(one, two) > 15 or ("x" not in found[2].lower() and one < two and one):
            return found[0]
        return f" {self.language.unbent(one)} a {self.language.unbent(two)} "


def hours_and_minutes(language: Language, found: re.Match[str], join: str) -> str:
    """Say "2h07m" as "dos horas siete minutos" and "22h00" as "veintidós horas"."""
    hour, minute = int(found[1]), int(found[2])
    if hour > 24 or (minute and not found[3]):
        return found[0]
    said = language.choices((hour, "", "duration-hour", ""))[0]
    if minute:
        said += join + language.choices((minute, "", "duration-minute", ""))[0]
    return said


def ordinal(found: re.Match[str]) -> str:
    sign = "ª" if found["article"].lower() == "la" else "º"
    second = f" {found['join']} {found['second']}{sign}" if found["second"] else ""
    return f"{found['article']} {found['first']}{sign}{second}"
