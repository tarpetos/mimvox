"""Portuguese: "14.ago.2019" is a date, "calibre .38" is "calibre ponto trinta e oito" and "05h12m" names its units."""

import re
from typing import TYPE_CHECKING

from mimvox_normalizer import rules

if TYPE_CHECKING:
    from collections.abc import Callable

    from mimvox_normalizer.language import Language

CALIBER = re.compile(r"(?<=[Cc]alibre )\.(\d{2,3})(?!\w|[.,]\d)")
# "05h12m", "23h30min": the letters name the hours and the minutes, so they are said. "22h30" alone is a clock.
HOURS = re.compile(r"(?<![\w.,:])(\d{1,2}) ?h ?([0-5]\d) ?(min|m)(?![\w:]|[.,]\d)")
# "Nos 2ºs anos": an ordinal in the plural, each word with an "s".
PLURAL_ORDINAL = re.compile(r"(?<![\w.,])(\d{1,3})\.?([ºª])s(?!\w)")
# "abre em 90º," is an angle: "º" after a number from 30 with no word after it, and no article before it.
DEGREES = re.compile(
    r"(?<![\w.,])(?<!\b[oa] )(?<!\b[dnOA][oa] )(?<!\bao )(?<!\bseu )(?<!\bsua )"
    r"([3-9]\d|[1-3]\d\d)º(?=\s*(?:[.,;:)!?]|$))"
)
# "15ABR19": a day, a month in capitals and a year, written together.
COMPACT = re.compile(
    r"(?<![\w/.,-])(0?[1-9]|[12]\d|3[01])(JAN|FEV|MAR|ABR|MAI|JUN|JUL|AGO|SET|OUT|NOV|DEZ)(\d\d|(?:19|20)\d\d)(?!\w)"
)
# "15ABR19" is 2019 and "3MAR98" is 1998.
CENTURY_ENDS = 35
SHORT_MONTHS = ["JAN", "FEV", "MAR", "ABR", "MAI", "JUN", "JUL", "AGO", "SET", "OUT", "NOV", "DEZ"]
# "01/2020-12/2020": from one month to another.
MONTHS = re.compile(
    r"(?<![\w./-])(0[1-9]|1[0-2])/((?:19|20)\d\d) ?[-–] ?(0[1-9]|1[0-2])/((?:19|20)\d\d)(?![\w/-]|[.,]\d)"
)
# "empate de 1-1": a score after its word.
SCORE = re.compile(
    r"(?<!\w)((?:[Ee]mpat\w+|[Vv]enc\w+|[Vv]itória|[Dd]errot\w*|[Pp]lacar|[Pp]erd\w+|[Gg]ole\w+)(?: [^\W\d_]+){0,2} )"
    r"(\d)-(\d)(?![\w%-]|[.,:/]\d| [^\W\d_]*(?:anos|horas|dias|meses|pontos))"
)
# "2ºAno": an ordinal sign glued to the next word.
SIGN_GLUED = re.compile(r"(?<=\d[ºª])(?=[^\W\d_a-z])")
# "11:42Citação": a time glued to the next word.
GLUED = re.compile(r"(?<![\d:.,])(\d{1,2}:[0-5]\d)(?=[^\W\d_a-z][^\W\d_]{2})")

# Short forms of a chat that mean nothing else.
CHAT = rules.pairs(
    "vc=você, vcs=vocês, hj=hoje, dps=depois, pfv=por favor, pfvr=por favor, blz=beleza, vlw=valeu, flw=falou, "
    "obg=obrigado, pq=porque, tbm=também, mto=muito, mta=muita, mtos=muitos, mtas=muitas, "
    "qdo=quando, qnd=quando, qndo=quando, qto=quanto, cmg=comigo, ctg=contigo, msm=mesmo, amh=amanhã, sdds=saudades, "
    "bjs=beijos, bj=beijo, kd=cadê, tds=todos, td=tudo, msg=mensagem, msgs=mensagens, vdd=verdade, ngm=ninguém, "
    "mds=meu Deus, gnt=gente, dms=demais, oq=o que, ñ=não, aq=aqui, agr=agora, qlqr=qualquer"
)
# The full stop of a short form, unless it ends the sentence too.
STOP = r"(?:\.(?!\s*$|\s+[^\W\d_a-zà-ÿ]))?"
# Words before a unit that has no number: "R$ 59,90 o kg", "peso em kg".
ONE = r"(?i:(?<!\w)((?:o|do|ao|no|pelo|por|cada|um|meio|quarto de|quartos de) ))"
MANY = r"(?i:(?<!\w)((?:em|os|de|dos|quantos|muitos|poucos|uns) ))"
VOLTS = r"(?:1[,.]5|3|3[,.]3|3[,.]7|5|6|9|12|19|24|36|48|110|115|120|127|220|230|240|380|400|440)"
# No sizes and no ends of a range: "1,90 x 2,00 m", "1,50-1,80 m".
ALONE = r"(?<![\w.,/-])(?<!\d [xeà×-] )(?<!\d [ao] )(?<!entre )"
HALVES_A = r"horas?|xícaras?|colher(?:es)?|libras?|semanas?|dúzias?|polegadas?"
HALVES_O = r"litros?|anos?|m[êe]s(?:es)?|quilos?|metros?|copos?|dias?|quilômetros?|minutos?"
HEAT = re.compile(
    r"(?<!\w)(?:[Ff]az(?:em|endo|ia|iam)?|[Ff]ez|[Cc]om|[Uu]ns|[Qq]uase|[Aa]té(?: os)?|[Cc]heg\w+ (?:a"
    r"|aos)|[Mm]arc\w+|[Bb]at\w+"
    r"|(?:[Tt]emperatura|[Ss]ensação(?: térmica)?|[Mm]áxima|[Mm]ínima|[Ff]ebre) de|\d[º°](?: de máxima"
    r"| à sombra)? [ea]) $"
)
WARM = re.compile(
    r"(?<![\w.,/-])(\d{1,2}) ?º(?=\s*(?:[,.;:!?)]|$)|\s+(?:(?P<sure>à sombra|no sol|de (?:febre"
    r"|temperatura|calor|máxima"
    r"|mínima))|em|no|na|e|ou|a|hoje|ontem|aqui|agora|lá)(?!\w))"
)
# "dia 27.12", "dia 1/7", "27/12 às 20h"
DAY = re.compile(
    r"(?<!\w)([Dd]ias? )(0?[1-9]|[12]\d|3[01])(?:\.(0[1-9]|1[0-2])|/(0?[1-9]|1[0-2]))(?![\w/%-]|[.,]\d)"
    r"|(?<![\w.,/-])(0?[1-9]|[12]\d|3[01])/(0?[1-9]|1[0-2])(?= (?:às|à|as) \d)"
)
# "Flamengo 2 x 0 Vasco", "Flamengo 3 - 1 Vasco"
MATCH = re.compile(
    r"(?<=[a-zà-ÿ]) (\d{1,2})( ?[xX] ?| ?[-–] ?)(\d{1,2}) (?=[A-ZÀ-Ý][a-zà-ÿ]{2})"
    r"(?! (?:Janeiro|Fevereiro|Março|Abril|Maio|Junho|Julho|Agosto|Setembro|Outubro|Novembro|Dezembro)(?!\w))"
)
TEAM = re.compile(r"(?<!\w)[A-ZÀ-Ý][\wà-ÿ]+$")
WON = re.compile(
    r"(?i)((?<!\w)(?:gol\w*|empat\w+|placar|venc\w+|vitória|ganh\w+|perd\w+|derrot\w+)[^\n\d.!?]{0,60} )(\d) ?x ?(\d)"
    r"(?![\w,.]*\d| ?(?:c?m|metros|reais)(?!\w))"
)
DUE = (
    r"(?i)(?<!\w)((?:dev|pag|cust|cobr)[a-záéíóúâêô]{1,4}(?: (?:só|uns|já|quase|hoje))? )([1-9]\d{0,2}),(\d\d)"
    r"(?=\s*(?:[,.;!?)](?!\d)|$)|\s+(?:d[eao]|por|para|pra|em|cada|a|o|e|mais|entre)(?!\w))"
)
# "004509-29.2019.8.26.0609" of a case in a court, "123.456.789-09" of a person, "12.345.678/0001-90" of a company,
# "12.345.678-9" of an identity card and "11726-000" of a post office.
CODES = re.compile(
    r"(?<![\w.,/-])(?:\d{5,7}-\d\d\.\d{4}\.\d\.\d\d\.\d{4}|\d{3}\.\d{3}\.\d{3}-\d\d"
    r"|\d\d\.\d{3}\.\d{3}(?:/\d{4}-\d\d|-\d)"
    r"|\d{5}-\d{3})(?![\w/-]|[.,]\d)"
)
CODE = re.compile(
    r"(?i)((?<!\w)(?:pedido|NF|NF-e|nota fiscal|protocolo|processo|contrato|matrícula|cliente|fatura"
    r"|boleto|reserva|RG|conta"
    r"|código|chamado)(?: (?:n[º°o]\.?|n\.º|número|nr\.?))?:? )(\d{6,8})(?<!000)(?!\w|[.,]\d| ?(?:€"
    r"|euros?|reais|pessoas)(?!\w))"
)
# "11 98765-4321": a mobile telephone.
MOBILE = re.compile(r"(?<![\w.,/+-])(?<!\d )\(?([1-9]\d)\)? ?(9\d{4}[ -]?\d{4})(?![\w-]|[.,]\d| \d)")
# "na R. das Flores", "R. Augusta, 1500": "R. Kelly" is a name.
STREETS = {
    "R": "rua",
    "Tv": "travessa",
    "Trav": "travessa",
    "Al": "alameda",
    "Pç": "praça",
    "Pc": "praça",
    "Est": "estrada",
}
STREET = re.compile(
    r"(?:(?P<at>(?<!\w)(?:[Nn]a|[Dd]a|[Àà]|[Pp]ela|[Nn]esta|[Nn]essa) )|(?:^|(?<=[\n,:;(–-])"
    r"|(?<=[,:;–-] )))(?P<short>R|Tv|Trav|Al|Pç|Pc|Est)\. ?"
    r"(?=(?:d[aeo]s? )?[A-ZÀ-Ý\d])(?P<sure>(?=(?:[A-ZÀ-Ý][\wà-ÿ]*\.? |d[aeo]s? |e "
    r"|\d+ (?:de )?){0,6}[\wà-ÿ]+,? (?:n[º°o]?\.? ?)?\d{1,5}(?!\d)))?"
)

CAPITAL = "[A-ZÀ-Ý]"
NUMBER = r"(?:n[º°.]+ ?)?\d"
MONTH_NAMES = "janeiro|fevereiro|março|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro"
# Days as people shorten them. "ter", "sex", "seg" and "dom" are words too, so they need a clear place.
WEEK = {
    "seg": "segunda", "ter": "terça", "qua": "quarta", "qui": "quinta", "sex": "sexta", "sáb": "sábado",
    "sab": "sábado", "dom": "domingo",
}  # fmt: skip
WEAK_DAYS = {"ter", "dom"}
DAY_NAMES = "(?:segunda|terça|quarta|quinta|sexta)s?(?:-feiras?)?|sábados?|sabados?|domingos?|feriados?"
SHORT_DAYS = rules.either([*WEEK])
SOME_DAY = rf"(?i:{SHORT_DAYS}|{DAY_NAMES})(?!\w)"
DAY_LIST = re.compile(rf"(?<![\w./-])(?<!\d ){SOME_DAY}\.?(?:(?:, ?| e | ou |, e | [aà] | ?[-–/] ?){SOME_DAY}\.?)+")
CLOCK = r"(?:[01]?\d|2[0-3])"
ONE_DAY = rf"(?<![\w./@-])(?<!\d )(?<!\d de )((?i:{SHORT_DAYS}))"
# What stands after a day: an hour, a date or a part of the day.
AT = (
    rf"{CLOCK}(?:[:.]\d\d(?!\d)| ?h| ?- ?\d)|\d\d?/\d|\d\d? (?:de )?(?:{MONTH_NAMES})(?!\w)|(?:às"
    r"|das|à|as) \d|à noite|à tarde"
    r"|de manhã"
)
GOODS = (
    "menus?|preço|total|taxa|entradas?|ingressos?|pizzas?|camisetas?|cafés?|cervejas?|chopps?|lanches?|hambúrguer(?:es)?"
    "|saladas?|bebidas?|refris?|refrigerantes?|sobremesas?|vinhos?|pratos?|porç(?:ão|ões)|almoço|suco|pão|leite|tomates?"
    "|frango|arroz|feijão|frete|oferta|promoção|livros?|calças?|sapatos|tênis|marmitas?|bolos?|caldos?|manicure|pedicure|corte|barba|massagem|escova|past(?:el|éis)|salgados?"
)
# The start of a short line that has none of the words after which "7,25" is a mark or a measure and no price.
NO_NUMBER = (
    r"(?im)^((?!.*(?<!\w)(?:cai|sub|baix|cheg|pass|cresc|reduz|nota|índice|média|taxa|peso"
    r"|altura|desde|até|sobre|uns|entre|inflação|versão))"
)
PER = {
    "kg": "o quilo", "quilo": "o quilo", "un": "a unidade", "unid": "a unidade", "unidade": "a unidade", "l": "o litro",
    "litro": "o litro", "pessoa": "por pessoa", "noite": "por noite", "mês": "por mês", "mes": "por mês",
    "dia": "por dia", "hora": "por hora", "h": "por hora", "ano": "por ano", "semana": "por semana",
}  # fmt: skip
DONAS = (
    "Maria|Ana|Francisca|Antônia|Antónia|Adriana|Juliana|Márcia|Fernanda|Patrícia|Aline|Sandra|Camila|Amanda|Bruna"
    "|Jéssica|Letícia|Júlia|Luciana|Vanessa|Mariana|Vera|Rosa|Lúcia|Tereza|Teresa|Helena|Cláudia|Sônia|Sónia|Beatriz"
    "|Rita|Conceição|Isabel|Leonor|Inês|Carlota|Benta|Zefa|Lourdes|Marta|Neide|Marlene|Joana|Laura|Alice"
)
DOMS = "Pedro|João|Manuel|Afonso|Dinis|Sebastião|Duarte|Henrique|Fernando|Sancho|Luís|Carlos|Miguel|Hélder|Quixote|José"
SAINTS = (
    "Paulo|João|José|Pedro|Bento|Antônio|Francisco|Miguel|Sebastião|Jorge|Luís|Luiz|Vicente|Bernardo|Caetano|Gonçalo"
    "|Carlos|Mateus|Marcos|Lucas|Lourenço|Martinho|Cristóvão|Roque|Judas"
)


def counted(found: re.Match[str]) -> str:
    """Write one of a thing in the singular: "1 1/2 colheres" is "1 colher"."""
    one = re.sub("(?<=[rs])es$|(?<=[ao])s$", "", found[2])
    return f"{found[1]} {one if found[1] == '1' else found[2]}"


def volts(found: re.Match[str]) -> str:
    return f"{found[1]} V {found[2]} ampere{'' if found[2] == '1' else 's'}"


def opened(words: str, after: str, before: str = "", flag: str = "i") -> tuple[str, Callable[[re.Match[str]], str]]:
    """A line of a table: short forms ahead of `after`. The full stop is needed only where it is written here."""
    table = rules.pairs(words) if flag else {s.lower(): said for s, said in rules.pairs(words).items()}
    forms = "|".join(
        re.escape(s) + ("" if s[-1] == "." else r"(?:\.|(?=[ \d]))")
        for s in sorted(rules.pairs(words), key=len, reverse=True)
    )

    def say(found: re.Match[str]) -> str:
        short = found[1].lower()
        said = table.get(short) or table[short.removesuffix(".")]
        return f"{said[0].upper() + said[1:] if found[1][0].isupper() else said} "

    return rf"{before}(?<![\w./@&-])((?{flag}:{forms})) ?(?={after})", say


def several(words: str) -> tuple[str, Callable[[re.Match[str]], str]]:
    """A line of a table: short forms after a number, "pessoa/pessoas", which need their full stop as above."""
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
    """Say "Ter. e qui." as "Terça e quinta", but leave "ter ou ter"."""
    names = [day.lower() for day in re.findall(r"[^\W\d_]{3,}", found[0]) if day != "feira"]
    if all(name not in WEEK for name in names) or {*names} <= WEAK_DAYS:
        return found[0]
    out = re.sub(rf"(?i)(?<!\w)({SHORT_DAYS})(?!\w)\.?", one_day, found[0].removesuffix("."))
    out = re.sub(r" ?[-–] ?(?!feira)", " a ", re.sub(r" ?/ ?", " e ", out))
    ends = found[0][-1] == "." and re.match(rf"\s*$|\s+{CAPITAL}", found.string[found.end() :])
    return out + ("." if ends else "")


def one_day(found: re.Match[str]) -> str:
    """The whole name of a day, with the capital of its short form."""
    name = WEEK[found[1].lower()]
    return name.capitalize() if found[1][0].isupper() else name


def nearest(found: re.Match[str]) -> str:
    """Say "Próx. consulta" as "Próxima consulta"."""
    her = re.match(r"\w+a(?!\w)|\w+[çs]ão(?!\w)|aula|vez", found.string[found.end() :])
    return f"{found[1]}róxim{'a' if her else 'o'} "


HALVED = {
    r"kg|quilos?": ("quilo", "quilos", "meio"), r"l|litros?": ("litro", "litros", "meio"),
    r"hs?|horas?": ("hora", "horas", "meia"), r"anos?": ("ano", "anos", "meio"),
    r"m[êe]s(?:es)?": ("mês", "meses", "meio"), r"m|metros?": ("metro", "metros", "meio"),
    r"km": ("quilômetro", "quilômetros", "meio"), r"xícaras?": ("xícara", "xícaras", "meia"),
    r"dias?": ("dia", "dias", "meio"),
}  # fmt: skip


def halved(found: re.Match[str]) -> str:
    """Say "1 kg e 1/2" as "1 quilo e meio"."""
    one, more, half = next(said for short, said in HALVED.items() if re.fullmatch(short, found[2]))
    return f"{found[1]} {one if found[1] == '1' else more} e {half}"


def with_cents(found: re.Match[str]) -> str:
    """Say a price without a sign: "Menu 12,50" as "Menu 12 e 50"."""
    return found[0] if found[3] == "00" else f"{found[1]}{found[2]} e {int(found[3])}"


def included(found: re.Match[str]) -> str:
    """Say "gastos incl." as "gastos incluídos"."""
    ends = re.search(r"(os|as|a)$", found[1])
    return f"{found[1]} incluíd{'o' if not ends or found[1].isupper() else ends[1]}"


def lowest(found: re.Match[str]) -> str:
    """The word of "Mín." or "máx.", with what it had after it."""
    if found[2]:
        return found[1] + found[2]
    said = "mínima" if found[1][1].lower() in "íi" else "máxima"
    return said.capitalize() if found[1][0].isupper() else said


# Short forms, days, hours and prices as people type them in adverts and notes. They come before all others.
NOTES = (
    # Days.
    (DAY_LIST, day_list),
    (r"(?<![\w./@-])((?i:sáb))(?!\w)\.?(?=[ ,;:?!)])", one_day),
    (r"(?<![\w./@-])((?i:sáb))(?!\w)", one_day),
    (rf"{ONE_DAY}(?<!\bter)(?<!\bTer)\.? (?={AT})", lambda m: f"{one_day(m)} "),
    (rf"{ONE_DAY}\. (?={AT}|\d\d?(?![\d.,]))", lambda m: f"{one_day(m)} "),
    (
        r"(?<!\w)((?:[Dd]esde|[Aa]té|[Pp]róxima|[Tt]oda|[Hh]oje|[Bb]ora) )(seg|qua|qui|sex|sab)(?!\w)(?:\.(?!\s*$))?",
        lambda m: m[1] + WEEK[m[2]],
    ),
    (r"(?<![\w.])([Dd])om\.?(?= (?:fechad|abert|e fer))", r"\1omingo"),
    (r"(?i)(?<=fechado )(?:aos )?dom(?!\w)\.?(?= |,|$)", "domingo"),
    (r"(?<![\w.])([Ff])er\.(?=\s*(?:[,;)]|$|[a-z\d]))", r"\1eriados"),
    # Hours: "7h30-20h", "Chegada 8.59".
    (r"(?<![\w.,:/-])(\d{1,2} ?h ?(?:[0-5]\d)?) ?[-–] ?(?=\d{1,2} ?h)", r"\1 às "),
    (
        (
            rf"(?i)(?<!\w)((?:{DAY_NAMES}|\d (?:de )?(?:{MONTH_NAMES})|chegadas?|saídas?|abertura"
            r"|encerramento|início|horário"
            rf"|missa|aberto|trem|comboio|partida|embarque)(?: das|,|:)? )({CLOCK})\.([0-5]\d)"
            r"(?![\w%€$]|[.,]\d| ?(?:€|euros|kg|km|m|pontos)(?!\w))"
        ),
        r"\1\2:\3",
    ),
    (r"(?<![\w.,:/-])([01]?\d|2[0-3])[.:]([0-5]\d) ?(?:h|hs|hrs)(?![\w/])(?:\.(?!\s*$))?", r"\1h\2"),
    (
        (
            r"(?i)(?<!\w)((?:cozimento|preparo|duração|tempo(?: total)?|tard|demor|lev[ao]\w*"
            r"|dur[ao]\w*)\w*:? )1 ?h ?([0-5]\d)(?!\w)"
        ),
        r"\g<1>1 hora e \2 minutos",
    ),
    (
        (
            r"(?i)(?<!\w)((?:cozimento|preparo|duração|tempo(?: total)?|tard|demor|lev[ao]\w*"
            r"|dur[ao]\w*)\w*:? )([2-9]) ?h ?([0-5]\d)(?!\w)"
        ),
        r"\1\2 horas e \3 minutos",
    ),
    (r"(?<![\w.,/])(?:de )?(\d{1,2})/\1 ?(?:h|hs|hrs|horas)(?!\w)", r"de \1 em \1 horas"),
    # Dates.
    (rf"(?i)(?<!\w)(de |dias? )(\d\d?) ?[-–] ?(\d\d?) (?:de )?({MONTH_NAMES})(?!\w)", r"\1\2 a \3 de \4"),
    (rf"(?i)(?<![\w.,/-])(0?[1-9]|[12]\d|3[01]) ({MONTH_NAMES})(?!\w)", r"\1 de \2"),
    (
        r"(?i)(?<!\w)(dia |em |até |desde |data:? )(0?[1-9]|[12]\d|3[01])-(0?[1-9]|1[0-2])-(\d\d)(?![\w/-]|[.,]\d)",
        r"\1\2/\3/\4",
    ),
    (r"(?<!\S)(0?[1-9]|[12]\d|3[01])-(0?[1-9]|1[0-2])-(2\d)(?=$| às)", r"\1/\2/\3"),
    (
        r"(?i)(?<!\w)((?:até|desde|a partir de)(?: o)? )(0?[1-9]|[12]\d|3[01])\.(0[1-9]|1[0-2])(?=\s*(?:[,;!)]|\.?$))",
        r"\1\2/\3",
    ),
    (r"(?<=\d )((?i:jan|fev|abr|jun|jul|ago|set|out|nov|dez))\.(?=, | [a-zà-ÿ])", r"\1"),
    # Things with a number.
    opened(
        "cj=conjunto, conj=conjunto, qtd=quantidade, qtde=quantidade, lj=loja, cód=código, cod.=código, "
        "ref=referência, "
        "tam=tamanho, proc.=processo, telem=telemóvel, ag.=agência, km.=quilômetro, exs.=exercícios, pp.=páginas, "
        "sl.=sala, sem.=semana, ex.=exercício, fl.=folha, res.=residencial, and.=andar, "
        "whats=WhatsApp, wpp=WhatsApp",
        NUMBER,
        r"(?<!p\. )(?<!\bpor )",
    ),
    opened("lj.=loja, sl.=sala, bl=bloco, tam=tamanho", rf"(?:{CAPITAL}|GG|PP|XG)(?!\w)"),
    (r"(?<!\w)([Cc])el\.?(?=:? ?\(?\d)", r"\1elular"),
    # Streets, houses and companies.
    opened(
        "pça=praça, estr.=estrada, lgo.=largo, cond.=condomínio, vl.=vila, jd=jardim, pq.=parque, trav.=travessa, "
        "bco.=Banco, transp.=transportes, sr=senhor, sra=senhora, dr=doutor, dra=doutora, urb.=urbanização",
        rf"(?:d[aeo]s? )?{CAPITAL}[\wà-ÿ]",
    ),
    # "mal." and "ver." are words, "Mal. Deodoro" is a marshal.
    opened(
        "Cel.=coronel, Gov.=governador, Pres.=presidente, Mal.=marechal, Ten.=tenente, Cap.=capitão, Maj.=major, "
        "Des.=desembargador, Min.=ministro, Dep.=deputado, Ver.=vereador, Sen.=senador, Adv.=advogado, "
        "Brig.=brigadeiro",
        rf"{CAPITAL}[\wà-ÿ]",
        flag="",
    ),
    (rf"(?<![\w.])Ed\. (?={CAPITAL}[a-zà-ÿ]+(?: {CAPITAL}[a-zà-ÿ]+)?, (?:ap|bl|sala|cj|\d))", "Edifício "),
    (r"(?<![\w.])Av (?=[A-ZÀ-Ý][a-zà-ÿ])", "Avenida "),
    (r"(?<![\w.])N\. ?S(?:ra|enhora)\.? (?=d[aeo]s? |[A-ZÀ-Ý])", "Nossa Senhora "),
    (rf"(?<![\w.] )(?<![\w.])D\. (?=(?:{DONAS})(?!\w))", "Dona "),
    (rf"(?<=[a-zà-ÿ] )D\. (?=(?:{DONAS})(?!\w))", "dona "),
    (rf"(?:(?<=^)|(?<= [aeo] )|(?<= d[eoa] )|(?<= com )|(?<= rei ))D\. (?=(?:{DOMS})(?!\w))", "Dom "),
    (r"(?<![\w.])S\. (?=Paulo(?!\w))", "São "),
    (
        (
            r"(?i:(?<!\w)((?:d[eo]|em|a|por|hospital|igreja|colégio|paróquia|rua|praça|avenida|festas?|dia|bairro) ))"
            rf"S\. ?(?=(?:{SAINTS})(?!\w))"
        ),
        r"\1São ",
    ),
    # Words that need no number.
    (r"(?<!\w)([A-Za-zà-ÿ]+) incl\.?(?=\s*(?:[,.;)]|$)|\s)", included),
    (r"(?<!\w)([Cc])x(?=\.? (?:c/|com|de) ?)\.?", r"\1aixa"),
    (r"(?<=² )constr?\.?(?=\s*(?:[,.;]|$))", "construídos"),
    (r"(?<!\w)([Ee])lev\.(?=\s*(?:,|$))", r"\1levador"),
    (r"(?<!\w)([Aa])lt\. ?(?=\d)", r"\1ltura "),
    (r"(?<!\w)([Ll])arg\. ?(?=\d)", r"\1argura "),
    (r"(?<=\d) x (?=(?:alt|larg|prof|comp))", " por "),
    (r"(?<!\w)([Oo]vos )dz\.?(?!\w)", r"\1dúzia"),
    (r"(?<!\w)vs(?![\w.])", "versus"),
    (r"(?<=[a-zà-ÿ\d])/diária(?!\w)", " a diária"),
    (r"(?<=\d)/fam(?!\w)\.?", " por família"),
    (r"(?<=\d) ?h/sem(?:ana|\.)?(?!\w)", " horas por semana"),
    (r"(?<=\d) ?h/(dia|mês)(?!\w)", r" horas por \1"),
    (r"(?i)(?<!\w)(dose|vacina|bebê)( aos? \d\d?) ?m(?!\w)", r"\1\2 meses"),
    (r"(?<![\w.,])(\d\d?) ?a e (\d\d?) ?m(?!\w)", r"\1 anos e \2 meses"),
    (r"(?<!\w)([Pp])róx\. ", nearest),
    (r"(?<!\w)([Vv])el\. ?m[áa]x\.?", r"\1elocidade máxima"),
    (r"(?<!\w)([Tt])emp\. ?m[áa]x\.?", r"\1emperatura máxima"),
    (r"(?<!\w)([Tt])emp\. ?m[íi]n\.?", r"\1emperatura mínima"),
    (r"(?<!\w)([Vv])(?:lr|al)\. unit\.?", r"\1alor unitário"),
    (r"(?<!\w)([Hh])r\. de func\.?", r"\1orário de funcionamento"),
    (r"(?<!\w)([Ss]alas?) com\.(?= \d|,|\s*$)", r"\1 comercial"),
    (r"(?<!\w)Ex\.?(?=:)", "Exemplo"),
    (r"(?<!\w)ex\.?(?=:)", "exemplo"),
    (r"(?<![\w/])[Aa]/[Cc]:?(?= (?:Sra?|Senhora?|Dra?|Doutora?|Prof\w*|D|Depto|Setor|Eng)(?!\w))", "aos cuidados de"),
    (r"(?<![\w/])[Rr]/[Cc](?![\w/])", "rés do chão"),
    (r"(?<=\+ )cond\.(?!\w)|(?<=[a-z] )cond\.(?= incl)", "condomínio"),
    (r"(?<=\d%) (?:de )?desc(?!\w)\.?|(?<=\d%) dto(?!\w)\.?", " de desconto"),
    (r"(?i)(?<=\d) ?x/d[íi]a(?!\w)", " vezes ao dia"),
    # "séries x 10", "2 pessoas x 20 €", "x 7 dias"
    (r"(?<=[a-zà-ÿ.°C)] )(?<!eixo )(?<!iável )(?<!valor )(?<!letra )x (?=\d)", "por "),
    (r"(?<![\w.,/-])(\d{1,2})x (?=(?:de )?(?:R\$ ?)?\d+,\d\d(?!\d))", r"\1 vezes "),
    # Things after their number.
    several(
        "pess=pessoa/pessoas, banh.=banheiro/banheiros, bnh=banheiro/banheiros, cáps=cápsula/cápsulas, "
        "caps=cápsula/cápsulas, amp.=ampola/ampolas, rep=repetição/repetições, cp=comprimido/comprimidos, "
        "comp.=comprimido/comprimidos, cpr=comprimido/comprimidos, bpm=batimento por minuto/batimentos por minuto, "
        "págs=página/páginas, pág.=página/páginas, pax=pessoa/pessoas, sem.=semana/semanas, gts=gota/gotas, "
        "ad.=adulto/adultos, lug.=lugar/lugares, vel.=velocidade/velocidades, dz=dúzia/dúzias, "
        "alun.=aluno/alunos, cv=cavalo/cavalos, vg.=vaga/vagas"
    ),
    (r"(?<![\w.,/])1 (?:col\.?|c\.|colher) (?:de )?\(?(chá|sopa|café|sobremesa)(?!\w)\)?", r"1 colher de \1"),
    (r"(?<=\d )(?:col\.?|c\.|colheres) (?:de )?\(?(chá|sopa|café|sobremesa)(?!\w)\)?", r"colheres de \1"),
    (r"(?i)(?<=\d) ?(?:mts?|mtrs?)[2²](?!\w)", " m²"),
    (r"(?<=\d) ?mm[2²](?!\w)", " milímetros quadrados"),
    (r"(?<=, )([2-5])p(?=\s*(?:[,.;]|$))", r"\1 portas"),
    (r"(?<=\d[.,]\d )(8|16|12|20)[vV](?!\w)(,?)(?= ?(\d)?)", lambda m: f"{m[1]} válvulas{',' if m[3] else m[2]}"),
    (
        r"(?i)(\d\d?\.?[ºª°]) (trim|sem|bim|ed|and|esq|dto)(?!\w)\.?(?!\s*$)",
        lambda m: f"{m[1]} {TERMS[m[2].lower()]}",
    ),
    (r"(?i)(\d\d?\.?[ºª°]) (trim|sem|bim|ed|and|esq|dto)(?!\w)", lambda m: f"{m[1]} {TERMS[m[2].lower()]}"),
    (r"(?<=\d )t-shirts?(?!\w)", "camisetas"),
    (r"(?<=\d )(A)([3-6])(?!\w)", r"\1 \2"),
    (
        r"(?<!\w)([Ss])aída ([12])(?![\w.,:/]|\s(?:de|[a-z]+s)(?!\w))",
        lambda m: f"{m[1]}aída {'um' if m[2] == '1' else 'dois'}",
    ),
    (r"(?<![\w.,°'])(?![4-7]'(?:0\d|1[01])\D)(\d{1,3})'([0-5]\d)(?:\"|”|'')(?!\w)", r"\1 minutos e \2 segundos"),
    (
        r"(?<!\w)((?:[Ee]m|[Aa]os?|[Aa]té|[Dd]urante|[Pp]or|[Dd]e|[Hh]á|[Cc]ada|[Ll]eva|A|a) \d{1,3})'(?![\w'\"])",
        r"\1 minutos",
    ),
    (r"(?<![\w.,°])(\d{1,3})'(?= (?:de |do )?(?:jogo|partida|prorrogação|viagem|\d[ºo] tempo))", r"\1 minutos"),
    # Parts and halves.
    (r"(?i)(?<!\w)((?:[àa]s|pelas) \d{1,2}) e 1/2(?![\w/])", r"\1 e meia"),
    (rf"(?<![\w.,/-])(\d+) ?({'|'.join(HALVED)}) e (?:1/2|½)(?![\w/])", halved),
    (
        (
            r"(?<![\w.,/-])(?<!\d )(1/3|2/3|1/4|3/4) (?=(?:xícaras?|colher(?:es)?|copos?|litros?|quilos?|horas?|libras?"
            r"|polegadas?|latas?|barras?|pacotes?)(?!\w))"
        ),
        r"\1 de ",
    ),
    (r"(?<!\w)(PA|[Pp]ressão(?: arterial)?:?(?: de)?) (\d{2,3})/(\d{2,3})(?![\w/])", r"\1 \2 por \3"),
    # Degrees.
    (r"(?<![\w.,)-])-(\d\d?) ?º(?!\w)", r"-\1 graus"),
    (
        r"(?i)(?<!\w)(m[áa]x|m[íi]n)(\w*)\.?(:? -?\d\d?) ?º(?!\w)(?! (?:andar|lugar))",
        lambda m: f"{lowest(m)}{m[3]} graus",
    ),
    (r"(?<=\ba )([12]\d0) ?º(?!\w| ?C)(?! (?:aniv|lugar|and))", r"\1 graus"),
    (r"(?<=\d vezes )()([1-9]\d{0,2}),(\d\d)(?!\w|[.,]\d)", with_cents),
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
    (r"(?i)(?<!\w)((?:deu|são|ficou) )([1-9]\d{0,2}),(\d\d)(?= no total|\s*(?:[,;.)](?!\d)|$))", with_cents),
    (
        (
            r"(?<![\w.,/€$-])(?<![€$] )()([1-9]\d{0,2}),(\d\d)(?= (?:[oa] (?:quilo|kg|unidade|un"
            r"|litro|dúzia|caixa|peça|noite"
            r"|hora)|cada)(?!\w))"
        ),
        with_cents,
    ),
    (
        rf"(?<![\w.,/€$-])(?<![€$] )([1-9]\d{{0,2}}),(\d\d) ?/ ?({'|'.join(PER)})(?![\w/])",
        lambda m: f"{m[1]}{'' if m[2] == '00' else f' e {int(m[2])}'} {PER[m[3]]}",
    ),
    (r"(?<=[a-zà-ÿ])/pess(?:oa)?(?!\w)\.?", " por pessoa"),
)
TERMS = {
    "trim": "trimestre", "sem": "semestre", "bim": "bimestre", "ed": "edição", "and": "andar", "esq": "esquerdo",
    "dto": "direito",
}  # fmt: skip
# Short forms that mean one thing wherever they stand.
ALWAYS = rules.Shorts(
    rules.pairs(
        "att.=atenciosamente, atte.=atenciosamente, mín.=mínimo, máx.=máximo, mín=mínimo, máx=máximo, cód.=código, "
        "ref.=referência, tam.=tamanho, qtd.=quantidade, qtde.=quantidade, vlr.=valor, venc.=vencimento, "
        "val.=validade, telem.=telemóvel, desc.=desconto, tels.=telefones, telef.=telefone, pagto.=pagamento, "
        "pgto.=pagamento, end.=endereço, "
        "cx. postal=caixa postal, bim.=bimestre, trim.=trimestre, cond.=condomínio, fds=fim de semana, "
        "niver=aniversário"
    )
)
# "tel. 192": the police, the fire brigade and others with three digits.
HELP = re.compile(r"(?i)(?<!\w)((?:tel\.?|telefone|ligue|disque):? (?:para )?(?:o )?)(\d{3})(?![\w-]|[.,]\d| \d)")
# "200/mês" are euros or other money.
FLAT = re.compile(r"(?<![\w.,/€$-])(?<![€$] )([1-9]\d*) ?/ ?(mês|dia|semana|pessoa|noite|hora|ano)(?![\w/])")
EXPIRES = re.compile(
    r"(?i)(?<!\w)((?:validade|vencimento|vence|val|venc|válido até)\.?:? )(0[1-9]|1[0-2])/(2\d)(?![\w/])"
)
# "98765-4321" and "ag. 1234, cc 56789-0".
SHORT_MOBILE = re.compile(r"(?<![\w.,/-])(?<!\d )(?<!\d\) )9\d{4}-\d{4}(?![\w-]|[.,]\d)")
ACCOUNT = re.compile(r"(?i)(?<!\w)(cc|c/c|c\.c\.|conta(?: corrente)?|agência)(:? )(\d{3,8}(?:-\d)?)(?![\w-]|[.,]\d)")
# "Placa ABC-1234", "1200-109 Lisboa"
PLATE = re.compile(r"(?i)(?<!\w)(placa:? )([A-Z]{3})[- ]?(\d{4})(?!\w)")
POST = re.compile(rf"(?<![\w.,/-])([1-9]\d{{3}}-\d{{3}})(?= {CAPITAL}[a-zà-ÿ])")


# How the text is written in one way before numbers are looked for.
WRITTEN = (
    rules.chat(CHAT),
    # "1 Tb" is a size of a disk.
    (rf"{rules.CHAT_START}(?<!\d )(?<!\bum )(?<!\bun )([Tt])b{rules.CHAT_END}", r"\1ambém"),
    # "Mt 28" is a book.
    (rf"{rules.CHAT_START}mt{rules.CHAT_END}", "muito"),
    (
        (
            rf"{rules.CHAT_START}(?<![-–•*] )(?<!letra )(?<!carga )(?<!valor )(?<!variável )(?<!\b\w e )(?<!\b\w, )"
            r"q(?= [^\W\d_]{2}| [aeoéà\d]|[?!,])"
        ),
        "que",
    ),
    (rf"{rules.CHAT_START}Q(?= (?:horas|hora|dia|bom|tal|isso|foi|vc|você|legal|saudades?)(?!\w))", "Que"),
    (
        (
            rf"{rules.CHAT_START}n (?=(?:sei|vou|quero|posso|tem|tenho|tô|to|dá|consigo|precisa|vai|foi|gosto"
            rf"|era|pode)(?!\w))"
        ),
        "não ",
    ),
    (rf"{rules.CHAT_START}N (?=(?:sei|vou|quero|posso|tenho|consigo|precisa|gosto)(?!\w))", "Não "),
    (rf"{rules.CHAT_START}pf{rules.CHAT_END}(?=[,.!?]| ?$)", "por favor"),
    (r"(?<=(?:.no|.do|bom|sse|ste) )fds(?!\w)", "fim de semana"),
    (r"(?<![\w/])(?<!\bo )([Ss])/n(?:[º°]|(?![\w/]))", r"\1em número"),
    (r"(?<![\w/])([Cc])/ ?(?=\d)", r"\1om "),
    (r"(?<![\w/])([Pp])/ ?(?=\d)", r"\1ara "),
    (r"(?<![\w-])(?<!freio )(?<!freios )abs(?=\s*(?:[,.!]|$))", "abraços"),
    # "antes d los": "vitamina d" is a letter.
    (
        (
            r"(?<=[a-zà-ÿ]{2} )(?<!vitamina )(?<!letra )(?<!classe )(?<!grupo )(?<!ponto )(?<!"
            r"plano )(?<!opção )(?<!alínea )(?<!inciso )(?<!tipo )(?<!turma )d (?=[a-zà-ÿ]{2})"
        ),
        "de ",
    ),
    # Days.
    (r"(?<!\w)([Qq])ua\.?(?= \d{1,2} ?(?:h|:|/))", r"\1uarta"),
    (r"(?<!\w)([Qq])ui\.?(?= \d{1,2} ?(?:h|:|/))", r"\1uinta"),
    (r"(?<!\w)((?:na|Na|nessa|nesta) )seg(?!\w)", r"\1segunda"),
    (r"(?<!\w)((?:na|Na|nessa|nesta) )ter(?= (?:às|as|à|de manhã|dia|\d)|\s*(?:[,.!?;]|$))", r"\1terça"),
    (r"(?<!\w)((?:na|Na|nessa|nesta) )qua(?!\w)", r"\1quarta"),
    (r"(?<!\w)((?:na|Na|nessa|nesta) )qui(?!\w)", r"\1quinta"),
    (r"(?<!\w)((?:na|Na|nessa|nesta) )sex(?!\w| (?:shop|tape|symbol|appeal))", r"\1sexta"),
    # Money that is named twice: "R$ 100 mil reais".
    (r"(R\$ ?\d[\d.,]*(?: (?:mil|milh\w+|bilh\w+|trilh\w+|mi|bi))?) (?:de )?rea(?:is|l)(?!\w)", r"\1"),
    (r"(€ ?\d[\d.,]*(?: (?:mil|milh\w+))?) (?:de )?euros?(?!\w)", r"\1"),
    # Room, block, page and other things with a number.
    (r"(?<!\w)([Pp])[áa]g\.? ?(?=\d)", r"\1ágina "),
    (r"(?<!\w)([Pp])[áa]gs\.? ?(?=\d)", r"\1áginas "),
    (r"(?<!\w)([Aa])rt (?=\d)", r"\1rtigo "),
    (r"(?<!\w)([Vv])ol (?=\d)", r"\1olume "),
    (r"(?<!\w)([Tt])el (?=\(?\+?\d)", r"\1elefone "),
    (r"(?<!\w)([Nn])(?:úm|um|r)\. ?(?=\d)", r"\1úmero "),
    (r"(?<!\w)([Mm])áx\.?(?= \d)", r"\1áximo"),
    (r"(?<!\w)([Mm])ín\.?(?= \d)", r"\1ínimo"),
    (r"(?<!\w)([Aa])prox(?![\w.])", r"\1proximadamente"),
    (r"(?<!\w)([Bb])l\.? ?(?=(?:[A-Z]|\d{1,2})(?!\w))", r"\1loco "),
    (r"(?<!\w)([Qq])d\.? ?(\d+)(,?) (?:[Ll]t|[Ll]ote)\.? ?(?=\d)", r"\1uadra \2\3 lote "),
    (r"(?<!\w)([Qq])d\.? ?(?=\d)", r"\1uadra "),
    (rf"(?<=\d )q(?:u?a?r)?tos?(?!\w){STOP}", "quartos"),
    (rf"(?<=\d )qts(?!\w){STOP}", "quartos"),
    (rf"(?<![\w.,])1 (?:un|unid)(?!\w){STOP}", "1 unidade"),
    (rf"(?<=\d )(?:un|und|unid|unids|uns)(?!\w){STOP}", "unidades"),
    (rf"(?<![\w.,])1 pçs?(?!\w){STOP}", "1 peça"),
    (rf"(?<=\d )pçs?(?!\w){STOP}", "peças"),
    (rf"(?<![\w.,])1 cx(?!\w){STOP}", "1 caixa"),
    (rf"(?<=\d )cxs?(?!\w){STOP}", "caixas"),
    (r"(?<![\w.,])1 (?:col|c)\. (?=(?:de )?\(?(?:sopa|chá|café|sobremesa))", "1 colher "),
    (r"(?<=\d )(?:col|c)\. (?=(?:de )?\(?(?:sopa|chá|café|sobremesa))", "colheres "),
    # A unit after a word.
    (rf"{ONE}kg(?![\w/²])", r"\1quilo"),
    (rf"{ONE}km(?![\w/²]|\.\w| ?\d)", r"\1quilômetro"),
    (rf"{ONE}m[²2](?![\w/])", r"\1metro quadrado"),
    (rf"{ONE}[kK][wW]h(?![\w/])", r"\1quilowatt-hora"),
    (rf"{MANY}kg(?![\w/²])", r"\1quilos"),
    (rf"{MANY}km(?![\w/²]|\.\w| ?\d)", r"\1quilômetros"),
    (rf"{MANY}m[²2](?![\w/])", r"\1metros quadrados"),
    (rf"{MANY}[kK][wW]h(?![\w/])", r"\1quilowatts-hora"),
    (rf"{ONE}km/h(?!\w)", r"\1quilômetro por hora"),
    (r"(?<=[a-z] )km/h(?!\w)", "quilômetros por hora"),
    (r"(?<![\w.,])(0\d{2,}) ?[kK][wW]h(?![\w/])", r"\1 quilowatts-hora"),
    (r"(?<![\w.,])(0\d{2,}) ?m[³3](?![\w/])", r"\1 metros cúbicos"),
    (r"(?<![\w.,:/-])0([1-9]) (?=(?:min|h|hs|hrs|seg|kg|km|cm)(?!\w))", r"\1 "),
    # "5v 2A", "corrente de 10A": "casa 10A" is a house.
    (rf"(?<![\w.,/-])({VOLTS}) ?[vV] ?[/,e]? ?(\d{{1,2}}(?:[.,]\d)?) ?A(?!\w)", volts),
    (rf"(?<![\w.,/-])(?<!\bf\. )(?<!\bfl\. )({VOLTS})v(?!\w)", r"\1 V"),
    (r"(?i)((?<!\w)(?:corrente|fusível|disjuntor|tomada|intensidade)[^\d\n.]{0,20}\d+) ?A(?!\w)", r"\1 amperes"),
    # "1,90 m" is "um metro e noventa".
    (rf"{ALONE}1[.,]([1-9]\d) ?m(?![\w/²³]|\. ?\w)", r"um metro e \1"),
    (rf"{ALONE}([2-9])[.,]([1-9]\d) ?m(?![\w/²³]|\. ?\w)", r"\1 metros e \2"),
    (DUE, r"\1\2 e \3"),
    # "4 1/2 horas" is "quatro horas e meia".
    (rf"{ALONE}(\d{{1,2}}) ?(?:1/2|½) ({HALVES_A})(?!\w)", lambda m: f"{counted(m)} e meia"),
    (rf"{ALONE}(\d{{1,2}}) ?(?:1/2|½) ({HALVES_O})(?!\w)", lambda m: f"{counted(m)} e meio"),
    # Signs.
    (r"(?<![\w+#.-])(AB|[AB0O]|Rh|RH)\+\+\+(?![\w+])", r"\1 mais mais mais"),
    (r"(?<![\w+#.-])(AB|[AB0O]|Rh|RH)\+\+(?![\w+])", r"\1 mais mais"),
    (r"(?<![\w+#.-])(AB|[ABO]|Rh|RH)\+(?![\w+])", r"\1 mais"),
    (rules.TIMES, "vezes "),
)


class Rules(rules.Rules):
    def __init__(self, language: Language) -> None:
        super().__init__(language)
        self.months = {short: month for month in language.months for short in (month.lower(), month[:3].lower())}
        months = rules.either([*self.months])
        self.written = rules.written(WRITTEN)
        self.noted = rules.written(NOTES)
        # "6-8 set", "qua 12 mar"
        self.spoken_date = re.compile(
            r"(?<![\w.,/])((?:(?<!\d-)\d\d? ?[-–] ?\d\d?)|(?<=(?i:seg|ter|qua|qui|sex|sáb"
            r"|dom) )\d\d?|\d\d?(?= (?:mar|mai|out)(?:$|,|\.| às)))"
            rf" ((?i:{rules.either([m[:3] for m in language.months])}))(?!\w)(?:\.(?!\s*$))?"
        )
        self.named_date = re.compile(
            rf"(?<![\w.,/-])(\d\d?)-((?i:{months}))\.?-((?:20)?\d\d)(?![\w/-])"
            r"|(?<![\w.,/-])(\d\d?[ºo°]?) de ("
            rf"(?i:{rules.either([m[:3] for m in language.months])}))(?!\w)(?:\.(?!\s*$))?"
        )
        # "dez/2024", "Dez. 2024", "10/dez"
        short = rules.either([month[:3].lower() for month in language.months])
        self.short_month = re.compile(rf"(?<![\w./-])((?i:{short}))(?:\. |/|\. ?/ ?)(?=(?:19|20)\d\d(?![\w/-]|[.,]\d))")
        self.slash_month = re.compile(rf"(?<![\w.,/-])(0?[1-9]|[12]\d|3[01])/((?i:{short}))(?![\w/.])")
        self.dotted_date = re.compile(rf"(?<![\w.,])(\d{{1,2}})\.((?i:{months}))\.((?:19|20)\d\d)(?![\w.]|,\d)")

        # "Gn 16.14": the chapter and the verse, with a full stop as in Brazil.
        self.verse = re.compile(
            rf"(?<![\w.])((?:{rules.either(language.books)}) )(\d{{1,3}})\.(\d{{1,3}})(?=[-–,;:)\]\s]|\.?$|\.\s)"
        )

    def prepare(self, text: str) -> str:
        text = self.verse.sub(r"\1\2:\3", text)
        text = MONTHS.sub(self._months, text)
        say = self.language.unbent
        text = SCORE.sub(lambda m: f"{m[1]}{say(int(m[2]))} a {say(int(m[3]))}", text)
        text = self.dotted_date.sub(lambda m: f"{m[1]} de {self.months[m[2].lower()]} de {m[3]}", text)
        language = self.language
        text = GLUED.sub(r"\1 ", text)
        text = SIGN_GLUED.sub(" ", text)
        text = COMPACT.sub(self._compact, text)
        text = HOURS.sub(self._hours, text)
        text = PLURAL_ORDINAL.sub(self._plural_ordinal, text)
        text = DEGREES.sub(r"\1°", text)
        text = CALIBER.sub(lambda m: f"ponto {language.say(language.counting, int(m[1])) or m[1]}", text)
        return self._everyday(text.replace("\u00a0", " ").replace("\u202f", " "))

    def _everyday(self, text: str) -> str:
        """Short forms, days, units and scores as people type them."""
        text = self._notes(text)
        text = rules.dialled(
            self.language,
            rules.english_dates(self.language, rules.dashed_dates(text), " de "),
            "asterisco",
            "jogo da velha",
        )
        said = self.language.unbent
        text = MOBILE.sub(lambda m: f"{said(int(m[1]))}, {rules.spelled(self.language, m[2])}", text)
        text = CODES.sub(lambda m: rules.spelled(self.language, m[0]), text)
        text = CODE.sub(lambda m: f"{m[1]}{rules.spelled(self.language, m[2])}", text)
        text = STREET.sub(self._street, text)
        text = self.short_month.sub(self._short_month, text)
        text = self.slash_month.sub(lambda m: f"{int(m[1])} de {self.months[m[2].lower()]}", text)
        text = DAY.sub(self._day, text)
        text = WARM.sub(self._warm, text)
        text = MATCH.sub(self._match, text)
        text = WON.sub(lambda m: f"{m[1]}{said(int(m[2]))} a {said(int(m[3]))}", text)
        return self.written(text)

    def _notes(self, text: str) -> str:
        """What stands in notes and adverts: days, prices without a sign, short forms, telephones and accounts."""
        language = self.language
        text = self.spoken_date.sub(lambda m: f"{m[1]} de {self.months[m[2].lower()]}", text)
        text = self.named_date.sub(self._named_date, text)
        text = EXPIRES.sub(lambda m: f"{m[1]}{language.months[int(m[2]) - 1]} de 20{m[3]}", text)
        text = FLAT.sub(lambda m: f"{language.unbent(int(m[1]))} {PER[m[2]]}", text)
        text = ALWAYS.open(self.noted(text))
        text = SHORT_MOBILE.sub(lambda m: rules.spelled(language, m[0]), text)
        text = HELP.sub(lambda m: f"{m[1]}{rules.spelled(language, m[2])}", text)
        text = PLATE.sub(lambda m: f"{m[1]}{m[2]}, {rules.spelled(language, m[3])}", text)
        text = POST.sub(lambda m: rules.spelled(language, m[0]), text)
        return ACCOUNT.sub(self._account, text)

    def _account(self, found: re.Match[str]) -> str:
        name = found[1] if len(found[1]) > 3 else "conta corrente"
        return f"{name}{found[2]}{rules.spelled(self.language, found[3])}"

    def _named_date(self, found: re.Match[str]) -> str:
        """Say "15-jan-2025" and "1º de jan." with the whole name of the month."""
        month = self.months[(found[2] or found[5]).lower()]
        if found[5]:
            return f"{found[4]} de {month}"
        return f"{found[1]} de {month} de {found[3] if len(found[3]) == 4 else f'20{found[3]}'}"

    @staticmethod
    def _street(found: re.Match[str]) -> str:
        if not found["at"] and found["sure"] is None:
            return found[0]
        name = STREETS[found["short"]]
        return f"{found['at'] or ''}{name if found['at'] else name.capitalize()} "

    def _short_month(self, found: re.Match[str]) -> str:
        """Say "Dez. 2024" as "Dezembro de 2024", but in "15 dez. 2024" the date is read later."""
        if re.search(r"\d (?:de )?$", rules.ahead(found.string, found.start())):
            return found[0]
        month = self.months[found[1].lower()]
        return f"{month.capitalize() if found[1][0].isupper() else month} de "

    @staticmethod
    def _warm(found: re.Match[str]) -> str:
        """Say "faz 41º no Rio" as degrees, as "o 41º" and "ficou em 41º" are ordinals."""
        return (
            f"{found[1]} graus" if found["sure"] or HEAT.search(rules.ahead(found.string, found.start())) else found[0]
        )

    def _day(self, found: re.Match[str]) -> str:
        day, month = int(found[2] or found[5]), int(found[3] or found[4] or found[6])
        return f"{found[1] or ''}{day} de {self.language.months[month - 1]}"

    def _match(self, found: re.Match[str]) -> str:
        """The points of a match between two names. "3 - 5" may be a range, "3 - 1" is none."""
        one, two = int(found[1]), int(found[3])
        team = TEAM.search(rules.ahead(found.string, found.start()))
        if not team or max(one, two) > 15 or ("x" not in found[2].lower() and one < two and one):
            return found[0]
        return f" {self.language.unbent(one)} a {self.language.unbent(two)} "

    def _months(self, found: re.Match[str]) -> str:
        names = self.language.months
        return f"{names[int(found[1]) - 1]} de {found[2]} a {names[int(found[3]) - 1]} de {found[4]}"

    def _compact(self, found: re.Match[str]) -> str:
        century = "20" if int(found[3]) <= CENTURY_ENDS else "19"
        year = found[3] if len(found[3]) == 4 else century + found[3]
        return f"{int(found[1])} de {self.language.months[SHORT_MONTHS.index(found[2])]} de {year}"

    def _plural_ordinal(self, found: re.Match[str]) -> str:
        """Say "2ºs" as "segundos" and "21ªs" as "vigésimas primeiras"."""
        said = self.language.ordinal(int(found[1]), "feminine" if found[2] == "ª" else "masculine", "")
        return " ".join(f"{word}s" for word in said.split()) if said else found[0]

    def _hours(self, found: re.Match[str]) -> str:
        """Say "05h12m" as "cinco horas e doze minutos"."""
        hour, minute = int(found[1]), int(found[2])
        if hour > 24:
            return found[0]
        said = self.language.choices((hour, "", "duration-hour", ""))[0]
        if minute:
            said += " e " + self.language.choices((minute, "", "duration-minute", ""))[0]
        return said
