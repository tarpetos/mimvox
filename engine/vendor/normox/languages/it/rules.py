"""Italian: short forms of everyday life and of chats, dates with full stops, telephones and "all'una"."""

import re

from mimvox_normalizer import rules
from mimvox_normalizer.rules import SPACE, Found, Shorts, ahead

SHORTS = Shorts(
    {
        "nn": "non",
        "cmq": "comunque",
        "xké": "perché",
        "xkè": "perché",
        "xke": "perché",
        "xchè": "perché",
        "xché": "perché",
        "xche": "perché",
        "xk": "perché",
        "xò": "però",
        "xo'": "però",
        "tvb": "ti voglio bene",
        "tvtb": "ti voglio tanto bene",
        "qlc": "qualcosa",
        "qlcs": "qualcosa",
        "qcs": "qualcosa",
        "qlcn": "qualcuno",
        "qlcuno": "qualcuno",
        "qnd": "quando",
        "nnt": "niente",
        "grz": "grazie",
        "c6": "ci sei",
        "num.": "numero",
        "cell.": "cellulare",
        "tot.": "totale",
        "incl.": "incluso",
        "ke": "che",
        "stas": "stasera",
        "tt ok": "tutto ok",
        "app.to": "appartamento",
        "appart.to": "appartamento",
        "appart.": "appartamento",
        "amb.": "ambulatorio",
        "ambul.": "ambulatorio",
        "uff.": "ufficio",
        "gent.mi": "gentilissimi",
        "gent.me": "gentilissime",
        "gent.li": "gentili",
        "gent.le": "gentile",
        "egr.": "egregio",
        "ill.mo": "illustrissimo",
        "preg.mo": "pregiatissimo",
        "chiar.mo": "chiarissimo",
        "spett.": "spettabile",
        "spett.le": "spettabile",
        "resp.le": "responsabile",
        "rif.to": "riferimento",
        "dir.ne": "direzione",
        "nn.": "numeri",
        "sig.ri": "signori",
        "sig.re": "signore",
        "att.ne": "attenzione",
        "ind.le": "industriale",
        "f.to": "firmato",
        "c/o": "presso",
        "c/c": "conto corrente",
        "loc.": "località",
        "fraz.": "frazione",
        "cod.": "codice",
        "rif.": "riferimento",
        "fatt.": "fattura",
        "prot.": "protocollo",
        "resp.": "responsabile",
        "rist.": "ristorante",
        "dir.": "direzione",
        "alt.": "altitudine",
        "prep.": "preparazione",
        "colaz.": "colazione",
        "allen.": "allenamento",
        "dist. saluti": "distinti saluti",
        "cord. saluti": "cordiali saluti",
        "sp. cond.": "spese condominiali",
        "spese cond.": "spese condominiali",
        "cl. en.": "classe energetica",
        "ed. fisica": "educazione fisica",
        "tratt.": "trattabili",
        "straord.": "straordinaria",
        "scad.": "scadenza",
        "prev.": "preventivo",
        "iscriz.": "iscrizione",
        "lott.": "lottizzazione",
        "temp.": "temperatura",
        "prox": "prossima",
        "lett.": "lettera",
        "tg.": "taglia",
        "dim.": "dimensioni",
        "racc.": "raccomandata",
        "mitt.": "mittente",
        "merc.": "mercoledì",
        "mart.": "martedì",
        "giov.": "giovedì",
    },
    small={
        "dp": "dopo",
        "cn": "con",
        "dv": "dove",
        "cell": "cellulare",
        "num": "numero",
        "ki": "chi",
        "dx": "destra",
        "sx": "sinistra",
        "scs": "scusa",
        "pls": "per favore",
        "sett.li": "settimanali",
    },
)
# "x favore", "x le 20": the sign of times read as "per", but not in "raggi x" and "3 x 2".
FOR = re.compile(
    r"(?<![\w.,@/+*=-])(?<!\d )(?<!raggi )(?<!asse )(?<!valore )x(?= (?:favore|me|te|lui|lei|noi|voi|loro|il"
    r"|lo|la|i|gli|le|un|una|chi|ora|oggi|domani|stasera|stanotte|cena|pranzo|caso|esempio|sempre|niente|nulla"
    r"|piacere|questo|questa|quello"
    r"|quella|tutti|tutte|tutto|tutta|fare|andare|avere|essere|sapere|vedere|lunedì|martedì|mercoledì|giovedì|venerdì|"
    r"|sabato|domenica|l')(?:(?<=')|(?!\w)))"
)
SHORT_MONTHS = {"gen": "gennaio", "genn": "gennaio", "feb": "febbraio", "febbr": "febbraio", "mar": "marzo"}
SHORT_MONTHS |= {"apr": "aprile", "mag": "maggio", "giu": "giugno", "lug": "luglio", "ago": "agosto"}
SHORT_MONTHS |= {"set": "settembre", "sett": "settembre", "ott": "ottobre", "nov": "novembre", "dic": "dicembre"}
SHORT_MONTH = "|".join(sorted(SHORT_MONTHS, key=len, reverse=True))
MONTH_YEAR = re.compile(rf"(?<!\w)({SHORT_MONTH})\. (?=(?:19|20)\d\d(?!\d))", re.IGNORECASE)
# "3 feb.," and "24 dic. chiuso" keep no full stop; "3 set." are also three sets.
MONTH_STOP = re.compile(rf"(?<=\d )({SHORT_MONTH})\.(?=[,;:)]| [a-zà-ù\d–-])")
MONTH_END = re.compile(rf"(?<=\d )(?!sett?\.|mar\.)({SHORT_MONTH})(?=\.[ \t]*(?:$|\n))")
# "inizio 3 Mar"
MONTH_NAME = re.compile(
    r"(?<![\w.,/-])((?:0?[1-9]|[12]\d|3[01]) )(Gen|Feb|Mar|Apr|Mag|Giu|Lug|Ago|Ott|Nov|Dic)(?![\w.'-])"
)
# "il 27.12", "dal 1.7. al 15.7.": a decimal has a comma, and a version stands after its name.
DOTTED_DAY = re.compile(
    r"(?<!\w)((?:[Ii]l|[Aa]l|[Dd]al|[Dd]el|[Ee]ntro) )(0?[1-9]|[12]\d|3[01])\.(?:(0[1-9]|1[0-2])(?:\.(?=[ ,;)]))?"
    r"|([1-9])\.(?=[ ,;)]))"
    rf"(?![\d%€$°]|[.,]\d|{SPACE}?(?:[kcm]?m|mq|mc|k?g|l|L|cl|ml|h|[GMTK]B|[GM]Hz|euro|per|milion[ei]"
    r"|miliard[oi])(?!\w))"
)
# "alle 01:30" is "all'una e trenta".
ONE_HOUR = re.compile(
    r"(?<!\w)([Aa]l|[Dd]al|[Dd]el|[Ss]ul|)([Ll])e 0?1(?=(?::|(?<=lle 1)\.|(?<=lle 01)\.)[0-5]\d(?![\d%])"
    r"| di notte| del pomeriggio)"
)
ZERO_POINT = re.compile(r"(?<![\w.,:/-])0\.(\d+)(?![\w./-]|,\d)")
SOFTWARE = re.compile(r"(?i)(?<!\w)(?:version[ei]|ver\.|v\.?|release|build|firmware|kernel|patch|beta|alpha)\.? ?$")
# "in 1:08 h" lasts.
LASTS = re.compile(r"(?<!\w)([Ii]n|[Dd]urata:?|[Dd]ura|[Dd]urato|[Cc]irca) (\d{1,2}):([0-5]\d) ?(?:h|ore)(?!\w)")
DAYS = {"lun": "lunedì", "mar": "martedì", "mer": "mercoledì", "gio": "giovedì", "ven": "venerdì", "sab": "sabato"}
DAYS["dom"] = "domenica"
DAY = "(?P<day>(?i:lun|mar|mer|gio|ven|sab|dom))"
PARTS_OF_DAY = r"(?:sera|mattina|matt|pomeriggio|pom|notte)"
# After a dash the day ends a span ("lun. - ven."), which is read as one.
ALONE = r"(?<![\w.–-])(?<![–-] )"
DAY_PLACES = [
    re.compile(what)
    for what in (
        # "Lun. chiuso", "sab e dom", "ven sera"
        rf"{ALONE}{DAY}\.(?= ?[,;:)/&]| (?:\d|chius|apert|matt|pom|sera|ore|h|dalle|alle|mattina))",
        rf"{ALONE}{DAY}\.?(?= [eo] (?:(?:lun|mar|mer|gio|ven)(?:[a-z]*edì)?|sab(?:ato)?|dom(?:enica)?)(?!\w))",
        r"(?<=(?:edì|ato) [eo] )(?P<day>lun|mar|mer|gio|ven|sab|dom)(?![\w-])(?:\.(?= [a-z]))?",
        rf"{ALONE}{DAY}(?= {PARTS_OF_DAY}(?!\w))",
        rf"{ALONE}{DAY}\.?(?= [eo] (?:mart|merc|giov|ven|sab|dom)(?!\w))",
        r"(?<=\w [eo] )(?P<day>lun|mar|mer|gio|ven|sab|dom)(?=\.? (?:\d|ore|h|dalle|alle|chius|apert))\.?",
        (
            rf"{ALONE}(?<!\d ){DAY}(?= (?:[12]?\d|3[01])(?: (?:gen|feb|mar|apr|mag|giu|lug|ago|set|ott|nov|dic|h|ore"
            rf"|alle)|,|\.? *$))"
        ),
        r"(?<![\w.-])(?<!\d )(?P<day>lun|gio|ven|sab|dom)\.(?= [a-z])",
        r"(?<=\bdal )(?P<day>lun|mar|mer|gio|ven|sab|dom)(?= al )",
        r"(?:(?<=dì al )|(?<=ato al )|(?<=ica al ))(?P<day>lun|mar|mer|gio|ven|sab|dom)(?![\w-])",
        # "te li do dom", "niente allenamento gio, palestra chiusa"
        r"(?<=[a-zà-ù] )(?<!\bdi )(?<!\bil )(?P<day>lun|gio|sab|dom)(?=[,?!:;)]|\.?[ \t]*$)",
        r"(?m)(?<=[a-zà-ù] )(?P<day>lun|gio|sab|dom)(?= (?:alle|dalle|ore|h|verso|\d)(?!\w))",
    )
]
# "S. Francesco" is San, "S. Anna" Sant'Anna and "S. Maria" Santa; "S. Rossi" has a first name.
SAINTS = (
    "Agata|Agnese|Agostino|Alessandro|Alessio|Ambrogio|Andrea|Angelo|Anna|Antonino|Antonio|Apollinare|Barbara"
    "|Bartolomeo|Basilio|Benedetto"
    "|Bernardino|Bernardo|Biagio|Bonaventura|Brigida|Carlo|Cassiano|Caterina|Cecilia|Chiara|Ciro|Cosma|Cosimo"
    "|Cristina|Cristoforo"
    "|Croce|Cuore|Daniele|Domenico|Donato|Elena|Elia|Eufemia|Eusebio|Eustachio|Famiglia|Faustino|Felice"
    "|Ferdinando|Filippo|Francesca|Francesco"
    "|Gaetano|Gennaro|Giacomo|Gimignano|Giorgio|Giovanni|Giovannino|Girolamo|Giuliano|Giulia|Giuseppe|Giusta"
    "|Giustina|Giusto|Grata"
    "|Gregorio|Ignazio|Ilario|Lazzaro|Leonardo|Leone|Lorenzo|Luca|Lucia|Luigi|Marco|Margherita|Maria|Marinella"
    "|Marino|Martino|Martire|Matteo"
    "|Maurizio|Mauro|Messa|Michele|Miniato|Monica|Natale|Nazario|Nicola|Nicolò|Niccolò|Pancrazio|Paolo|Pasqua"
    "|Patrizio|Pellegrino|Petronio"
    "|Pietro|Pio|Raffaele|Remo|Rita|Rocco|Romano|Rosa|Rosalia|Rosario|Sabina|Salvatore|Sebastiano|Severino"
    "|Severo|Siro|Sepolcro|Silvestro|Sofia"
    "|Spirito|Stefano|Susanna|Teresa|Tommaso|Trinità|Valentino|Venerdì|Vincenzo|Vitale|Vito|Vittore|Vittoria"
    "|Zaccaria|Zeno|Zita|Padre|Madre"
)
PLACE = (
    r"(?:[Vv]ia|[Vv]iale|[Vv]\.le|[Pp]iazza|[Pp]\.zza|[Pp]iazzale|[Cc]orso|[Cc]\.so|[Ll]argo|[Vv]icolo|[Cc]hiesa"
    r"|[Bb]asilica|[Cc]attedrale|[Dd]uomo"
    r"|[Oo]spedale|[Pp]arrocchia|[Ff]esta|[Oo]ratorio|[Mm]onte|[Bb]orgo|[Pp]orta|[Cc]onvento|[Ss]cuola"
    r"|[Ii]stituto|[Ss]tadio|[Aa]bbazia"
    r"|[Mm]onastero|[Cc]appella|[Ss]antuario|[Ll]ocalità|[Ff]razione|[Cc]omune|[Pp]onte|[Cc]ontrada"
    r"|[Rr]ione)(?: di| del)?"
)
SAINT = re.compile(
    rf"(?<![\w.])(?<!\w\. )(?:(?P<place>{PLACE} )S\. ?(?P<any>[A-Z][a-zà-ù]+)|S\. ?(?P<name>{SAINTS}))(?!\w)"
)
SAINT_A = {"Andrea", "Luca", "Nicola", "Mattia", "Elia", "Zaccaria", "Cosma", "Barnaba", "Tommaso"}
FEMALE = {"Agnese", "Croce", "Trinità", "Madre", "Irene", "Matilde", "Adelaide"}
SANTO = {"Spirito", "Sepolcro", "Natale", "Padre", "Rosario", "Volto"}
LAWS = {
    "D.Lgs.": "decreto legislativo",
    "D. Lgs.": "decreto legislativo",
    "D.lgs.": "decreto legislativo",
    "d.lgs.": "decreto legislativo",
    "D.L.": "decreto legge",
    "D.M.": "decreto ministeriale",
    "D.P.R.": "decreto del Presidente della Repubblica",
    "DPR": "decreto del Presidente della Repubblica",
    "D.P.C.M.": "decreto del Presidente del Consiglio dei ministri",
    "L.R.": "legge regionale",
    "L.": "legge",
    "G.U.": "Gazzetta Ufficiale",
    "Reg. UE": "regolamento UE",
    "Reg.": "regolamento",
}
LAW = re.compile(
    rf"(?<![\w.])(?<!\w\. )({'|'.join(re.escape(law) for law in LAWS)}) ?(n(?:\.|°"
    rf"|r\.) ?)?(?=\d)(?!\d+,\d| ?\d+ ?x)(?:(\d{{1,4}})/((?:19|20)?\d\d)(?![\d/]))?"
)
# Short forms after a number: one, many.
COUNTED = {
    "cp": ("compressa", "compresse"),
    "cpr": ("compressa", "compresse"),
    "cps": ("capsula", "capsule"),
    "gtt": ("goccia", "gocce"),
    "cam": ("camera", "camere"),
    "loc": ("locale", "locali"),
    "hg": ("etto", "etti"),
    "bust": ("bustina", "bustine"),
    "bicch": ("bicchiere", "bicchieri"),
    "cucch": ("cucchiaio", "cucchiai"),
    "cucch.no": ("cucchiaino", "cucchiaini"),
    "cucch.ni": ("cucchiaino", "cucchiaini"),
    "cucch.ino": ("cucchiaino", "cucchiaini"),
    "mens": ("mensilità", "mensilità"),
    "conf": ("confezione", "confezioni"),
}
COUNT = re.compile(
    r"(?<![\w.,/-])((?:\d ?- ?)?\d{1,3}(?:,\d+)?) ?(cpr|cps|cp|gtt|cam(?=\.)|loc(?=\.)|hg|bust(?=\.)|bicch"
    r"|cucch\.i?n[oi]|cucch|mens(?=\.)|conf(?=\.))"
    r"(?!\w)(\.(?![ \t]*(?:$|\n)))?"
)
CLASSES = ["prima", "seconda", "terza", "quarta", "quinta"]
HOUR = r"([01]?\d|2[0-4])\.([0-5]\d)"
NO_UNIT = r"(?![\d%€$£/]|[.,]\d| ?(?:[€$£%°]|euro|[kcm]?m[²2q]?|mq|mc|k?g|[mc]?l|kW|V|x)(?!\w))"
EVENT = (
    r"(?:[Tt]reno|[Pp]artenza|[Aa]rrivo|[Aa]ppuntamento|[Rr]iunione|[Rr]itrovo|[Ii]nizio|[Ff]ine|[Ss]pettacolo"
    r"|[Cc]ena|[Pp]ranzo|[Mm]essa|[Aa]llenamento"
    r"|[Vv]isita|[Vv]olo|[Aa]pertura(?: [a-z]+)?|[Cc]hiusura|[Ii]ngresso|(?:lun|mart|mercol|giov|ven)edì"
    r"|[Ss]abato|[Dd]omenica|[Oo]rari[oa]?:?|[Mm]attina|[Ss]era)"
)
DOTTED_HOUR = re.compile(rf"(?<!\w)({EVENT} (?:- )?){HOUR}{NO_UNIT}")
HOUR_SPAN = re.compile(
    rf"(?<![\w.,-])(?<!-/)([01]?\d|2[0-4])(?:\.([0-5]\d))? ?[-–] ?([01]?\d"
    rf"|2[0-4])(?:\.([0-5]\d))?{NO_UNIT.replace('£/', '£')}"
    r"(?![-:\w]| ?(?:anni|mesi|kg|persone|pers|gg|giorni|min))"
)
FOR_DAY = re.compile(r"(?<=[a-z] )x(?= (?:lunedì|martedì|mercoledì|giovedì|venerdì|sabato|domenica))")
# "2h05" lasts, "h 14:05" is a time.
HOURS_RUN = re.compile(r"(?<![\w.,:/'°])(?<!° )(?:(\d{1,2}) ?h ?)?([0-5]?\d)['′]([0-5]\d)(?:[\"”″]|'')?(?![\w'\"”″])")
HOURS_LAST = re.compile(r"(?<![\w.,:/])([1-9]) ?h ?([0-5]\d) ?(?:'|min(?!\w))?(?![\w'\"]|[.,:]\d)")
TENS = re.compile(r"(?<![\w.,/:-])(?<!- )([2-9]0) anni(?!\w)")
MONEY = re.compile(
    r"(?i)(?<!\w)((?:totale|tot|importo|prezzo|costo|spesa|resto|pagato|speso|spendo|costa|costato|versato|(?:mi"
    r"|ti|gli|le|ci|vi) dev[ioe]|devo|deve|devono"
    r"|da pagare|fanno|viene)(?: solo| circa)?:? )(\d+,\d\d)(?![\d%]| ?[€%$£]| (?:euro|k?g|m|cm|l|ml|mila)(?!\w)"
    r"|\w| ?[-–/x] ?\d)"
)
MONTHS = "gennaio|febbraio|marzo|aprile|maggio|giugno|luglio|agosto|settembre|ottobre|novembre|dicembre"
RANKED = "piano|posto|classificat[oa]|giorno|mese|anno|livello|grado|premio|turno|tempo|secolo|trimestre|semestre|comma"
RANKED += "|capitolo|articolo|gruppo|corso|torneo|trofeo|memorial"
OTHERS = [
    (re.compile(what), by)
    for what, by in (
        # Addresses and flats
        (r"(?<![\w.])([Vv])\. (?=[A-Z][\w']+(?: [A-Z][\w']+)*,? (?:n\. ?)?\d)", r"\1ia "),
        (r"(?<=[1-9]°) ?p\.(?= ?(?:$|[,;)]))", " piano"),
        (r"(?<=[1-9]°) ?p\. (?=[a-z])", " piano "),
        (r"(?<!\w)([Ss])c\. ?(?=[A-H\d](?!\w))", r"\1cala "),
        (r"(?<!\w)([Ss])t\. (?=\d{1,3}(?!\d))", r"\1tanza "),
        (r"(?<!\w)s\.a\.(?=,|$| €| \d)", "senza ascensore"),
        (r"(?<=[Cc]ucina )ab\.", "abitabile"),
        (r"(?<=[Cc]asa )ind\.", "indipendente"),
        (r"(?<=, )cant\.", "cantina"),
        (r"(?<=[Ss]ala )parr\.", "parrocchiale"),
        (r"(?<=\d )ab\.(?! *$)|(?<=\d )ab(?=\. *$)", "abitanti"),
        (r"(?<!\w)[Ss]tr\. ?[Pp]rov\.", "strada provinciale"),
        (r"(?<!\w)[Ss]tr\. ?[Ss]tat\.", "strada statale"),
        (r"(?<![\w.])S\. ?P\. ?(?=\d)", "strada provinciale "),
        (r"(?<![\w.])S\. ?S\. ?(?=\d)", "strada statale "),
        (r"(?<![\w.])C\. ?P\. ?(?=\d)", "casella postale "),
        (r"(?<![\w.])[Mm][Qq] (?=\d{2,}(?!\w))", "metri quadrati "),
        (r"(?<![\w.,/])(?<!\d )km (?=\d{1,3}\.\d{3}(?!\d))", "chilometri "),
        (r"(?<= Mil)\.se(?!\w)", "anese"),
        (r"(?<=l')app\.to(?!\w)", "appartamento"),
        (r"(?<!\w)([Aa])pp\. (?=condiviso|arredato|ammobiliato|\d+ ?m)", r"\1ppartamento "),
        (r"(?<!\w)([Vv])ic\. (?=[a-z])", r"\1icino "),
        (r"(?<!\w)([Zz])ona ind\.", r"\1ona industriale"),
        # What belongs to a word before it
        (r"(?<!\w)([Cc])am\. (?=doppia|singola|sing\.|tripla|matrimoniale|da letto)", r"\1amera "),
        (r"(?i)(?<=stanza )sing\.|(?<=camera )sing\.", "singola"),
        (r"(?<=, )sing\. (?=\d)", "singola "),
        (r"(?<=[Uu]nico )prop\.", "proprietario"),
        (r"(?<=€ )rid\.", "ridotto"),
        (r"(?<=\d )art\.(?= [a-z])", "articoli"),
        (r"(?<!\w)([Ss])p\. (?=\d+(?:,\d+)? ?(?:cm|mm))", r"\1pessore "),
        (r"(?<!\w)([Cc])arr\. (?=\d)", r"\1arrozza "),
        (r"(?<!\w)([Dd])isp\. (?=d(?:al?|alle)(?!\w))", r"\1isponibile "),
        (r"(?<=\ba )t\. ?d\.", "tempo determinato"),
        (r"(?<=\ba )t\. ?i\.", "tempo indeterminato"),
        (r"(?<!\w)((?:iPhone|iphone|Galaxy S|Pixel) ?\d{1,2}) (?=\d{2,4} ?[GT]B)", r"\1, "),
        (r"(?<=€) ?/ ?(?=\d+(?:,\d\d)? ?€)", ", "),
        (r"(?<!\w)([Ss]pese|[Tt]asse|[Pp]ulizie) (?:incluso(?!\w)|incl\.?(?!\w))", r"\1 incluse"),
        (
            r"(?<!\w)(IVA|[Ii]va|[Cc]olazione|[Cc]ena|[Aa]cqua|[Ss]pedizione) (?:incluso(?!\w)|incl\.?(?!\w))",
            r"\1 inclusa",
        ),
        (r"(?<!\w)([Oo])tt\. (?=stato|cond|pos)", r"\1ttimo "),
        (r"(?<=[Ii]n )uff(?!\w)\.?", "ufficio"),
        (r"(?<!\w)([Cc])onf\. (?=da |di )", r"\1onfezione "),
        (r"(?<!\w)([Tt])g (?=(?:\d\d|XS|S|M|L|XL|XXL)(?!\w))", r"\1aglia "),
        (r"(?<!\w)([Vv])el\. max(?!\w)\.?", r"\1elocità massima"),
        (r"(?i)(?<=temperatura )min(?!\w)\.?", "minima"),
        (r"(?i)(?<=temperatura )max(?!\w)\.?", "massima"),
        (r"(?<=°, )max(?!\w)\.?", "massima"),
        (r"(?<!\w)([Aa])ltitudine ?(?=\d+(?:,\d+)? ?(?:cm|mm)|(?:cm|mm)(?!\w))", r"\1ltezza "),
        (
            r"(?<!\w)([Il]l|[Dd]al|(?:lun|mart|mercol|giov|ven)edì|sabato|mese|anno|week-?end) prossima(?!\w)",
            r"\1 prossimo",
        ),
        (r"(?<=[1-9]° )class\.(?=.)|(?<=[1-9]° )class(?=\. *$)", "classificato"),
        (r"(?<=[IVX] )Rep\.?(?=[ ,;]|$)", "Repubblica"),
        (r"(?<!\w)[Vv]\.o\. sott\. it\.", "versione originale sottotitoli in italiano"),
        (r"(?<![\w.])merc(?=,| (?:[eo] |\d|ore|h |alle|dalle|sera|mattina|pom))", "mercoledì"),
        (r"(?<![\w.])giov(?=,| (?:[eo] |\d|ore|h |alle|dalle|sera|mattina|pom))", "giovedì"),
        (r"(?<!\w)([Ss])pettabile (?=ore |alle |h )", r"\1pettacolo "),
        (r"(?<=l'att)\.ne(?!\w)", "enzione"),
        (r"(?<=\d )pers(?=\.)(?! *[a-zà-ù])", "persone"),
        (r"(?<=edì )pom(?!\w)\.?|(?<=sabato )pom(?!\w)\.?", "pomeriggio"),
        # Schools, books and laws
        (r"(?<![\w.@/])([Pp])ag (?=\d)", r"\1agina "),
        (r"(?<![\w.@/])([Pp])agg (?=\d)", r"\1agine "),
        (r"(?<!\w)(E(?=s\.)|e)s\.? ?(?=\d{1,2}(?:, | e |-)\d)", r"\1sercizi "),
        (r"(?<!\w)(?<!\bp\.)(?<!\bp\. )(E(?=s\.)|e)s\.? ?(?=\d{1,3}(?!\w|[.,]\d))", r"\1sercizio "),
        (r"(?<!\w)([Ee])s\.(?= ?:)", r"\1sempio"),
        (r"(?<!\w)([Dd])i mat\.?(?! *[A-Z])(?!\w)", r"\1i matematica"),
        (r"(?<!\w)([Cc])l\. ?(?=[1-5] ?[\^ªa°]| ?[1-5](?!\w))", r"\1lasse "),
        (r"(?<!\w)([Ee])d\. (?=\d)", r"\1dizione "),
        (r"(?<=\d,) co\. (?=\d)|(?<=\d) co\. (?=\d)", " comma "),
        (r"((?<!\w)(?i:art\.|articolo) ?\d+,?) c\. ?(?=\d)", r"\1 comma "),
        (r"(?<=[Dd]el )reg\.?(?! UE)(?!\w)(?=.)", "regolamento"),
        (r"(?<![\w/.,])110/110(?![\w/])", "110 su 110"),
        # Telephones
        (r"(?i)((?<!\w)(?:tel|telefono|cell|cellulare|fax)\.?:? ?)(0\d{1,3})/(\d{5,8})(?![\w/-])", r"\1\2 \3"),
        (r"(?<![\w.,/-])(3[2-9]\d)[./-](\d{6,7})(?![\w/-]|[.,]\d)", r"\1 \2"),
        (r"(?<= )[x×] (?=\d{1,2} volte)", ""),
        (r"(?<![\w./,-])1/2 (?:cpr?|compressa)(?!\w)\.?", "mezza compressa"),
        (r"(?<=\d )h ?/ ?sett(?:\.(?! *$)|(?!\w))", "ore a settimana"),
        (r"(?<=\d)h ?/ ?sett(?:\.(?! *$)|(?!\w))", " ore a settimana"),
        (r"(?<!\w)cm (?=(?:va|stai|state|mai|sempre)(?!\w))", "come "),
        # Doses: "x 3/die", "2 volte/die"
        (r"(?<= )[x×] ?(\d{1,2}) ?(?:volte)? ?/ ?(?:die|dì|giorno|gg)(?!\w)", r"\1 volte al giorno"),
        (r"(?<=\d )(volt[ae]) ?/ ?(?:die|dì|gg)(?!\w)", r"\1 al giorno"),
        (r"(?<![\w.,/])1 ?/ ?die(?!\w)", "una volta al giorno"),
        (r"(?<![\w.,/])(\d{1,2}) ?/ ?die(?!\w)", r"\1 volte al giorno"),
        (r"(?<= )i\.m\.(?= [a-z])", "intramuscolo"),
        (r"(?<=\d )(volt[ae]) ?/ ?sett(?:imana)?(?:\.(?! *$)|(?!\w))", r"\1 a settimana"),
        (r"(?<![\w.,])1 v\. (?=al? )", "una volta "),
        (r"(?<![\w.,])(\d{1,2}) v\. (?=al? )", r"\1 volte "),
        (r"(?<=\d h )sett\.(?=.)|(?<=\d ore )sett\.(?=.)", "settimanali"),
        (
            r"(?<!\w)(a|la|prossima|questa|ogni|per|alla|della|in|una|1) sett\.?(?=[ ,;?!)]*[a-z,;?!)])(?!\w)",
            r"\1 settimana",
        ),
        (r"(?<!\w)(a|la|prossima|questa|ogni|per|alla|della|in|una|1) sett(?=\.?[ \t]*$)", r"\1 settimana"),
        (r"(?<!\w)(?<!\d )([Ss])ett\. (?=\d{1,2}(?!\d|[.,/]\d))", r"\1ettimana "),
        # Each
        (r"(?<=€)/pers\.?(?!\w)", "/persona"),
        (r"(?<=[a-z]) ?/pers\.?(?!\w)", " a persona"),
        (r"(?<=€)/ ?(?:gg?|die)(?!\w)", "/giorno"),
        (r"(?<=\beuro)/(?=(?:mese|giorno|kg|mq|litro)(?!\w))", " al "),
        (r"(?<=\beuro)/(?=notte(?!\w))", " a "),
        (r"(?<=\beuro)/(?=(?:ora|anno)(?!\w))", " all'"),
        (r"(?<!\w)(lord[io]|nett[io]) ?/ ?mese(?!\w)", r"\1 al mese"),
        (r"(?<!\w)(lord[io]|nett[io]) ?/ ?anno(?!\w)", r"\1 all'anno"),
        # "Dosi x 4 pers.", "alle 20 x una pizza"
        (
            r"(?<=[a-zàèéìòù€%)°C]) x (?=\d)(?<!raggi x )(?<!asse x )(?<!\d [a-z] x )(?<!\d [cmk]m x )(?<!\d[cmk]m x )",
            " per ",
        ),
        (
            (
                r"(?<=\d) x (?=(?:una?|il|lo|la|i|gli|le|me|te|lui|lei|noi|voi|chi|cena|pranzo|favore|piacere|tutti"
                r"|due|tre)(?!\w))"
            ),
            " per ",
        ),
        (r"(?<=[a-zàèéìòù]) \+ (?=(?:tardi|presto|o meno|di|che|bello|grande|piccol[oai])(?!\w))", " più "),
        (r"(?<![\w<>=])< ?(?=\d+(?:,\d+)? ?(?:anni|mesi|€|kg|euro)(?!\w))", "meno di "),
        (r"(?<![\w<>=-])> ?(?=\d+(?:,\d+)? ?(?:anni|mesi|€|kg|euro)(?!\w))", "più di "),
        (r"(?<=\d )t(?=-shirts?(?!\w))", "T"),
        # Times
        (r"(?<=\d (?:cm|mm),) ?h\.? ?(?=\d)|(?<=\d (?:cm|mm)) h\.? ?(?=\d)", " altezza "),
        (r"(?<![\w/])(?<!\d )h\.? ?(?=\d{2,3} ?(?:cm|mm)(?!\w))", "altezza "),
        (
            (
                r"(?<![\w/])(?<!\d )(?!h ?24)h\.? ?(?=(?:[01]?\d|2[0-4])(?:[.:,][0-5]\d)?(?!\w|[.,:]\d| ?(?:cm|mm"
                r"|m)(?!\w)))"
            ),
            "ore ",
        ),
        (r"(?<![\w.,/])24/48 ?h(?!\w)", "24-48 ore"),
        (r"(?<!\w)([Pp])art\. ?(?=(?:ore |alle )?\d{1,2}[.:]\d\d)", r"\1artenza "),
        (r"(?<!\w)([Aa])rr\. ?(?=(?:ore |alle )?\d{1,2}[.:]\d\d)", r"\1rrivo "),
        (r"(?<!\w)([Bb])in\. ?(?=\d)", r"\1inario "),
        # Kitchen
        (r"(?<![\w./,-])1/2 l(?:t|itro)?(?!\w)", "mezzo litro"),
        (r"(?<![\w./,-])1/4 l(?:t|itro)?(?!\w)", "un quarto di litro"),
        (r"(?<![\w./,-])3/4 l(?:t|itro)?(?!\w)", "tre quarti di litro"),
        (r"(?<![\w./,-])1/2 h(?!\w)", "mezz'ora"),
        (r"(?<![\w./,-])1/2 (?=pensione|giornata|bottiglia|bustina|tazza|mela|dose|fetta|porzione)", "mezza "),
        (r"(?<!\w)e 1/2(?![\w/])", "e mezzo"),
        (r"(?<=[a-z\d] )g (?=\d{1,4}(?!\d|[.,/]\d| ?(?:kg|g|ml|%)(?!\w)))", "grammi "),
        (r"(?<!\w)([Aa]) (\d{2,3})°(?! ?[CF](?!\w))(?!\w)", r"\1 \2 gradi"),
        (r"(?i)((?:forno|cuocere|cottura|infornare)[^\n]{0,40}? )(\d{3})°(?! ?[CF])", r"\1\2 gradi"),
        # Football
        (r"(?<!\w)([AaDdNnSs][a-z]{1,2}l')(\d{1,3})'(?=[\s,;.:!?)-]|$)", r"\1\2° minuto"),
        (r"(?<=\d)'\+(?=\d(?!\d))", " più "),
        (r"(?<![\w.,/:-])(\d{1,2})-1(?=[ \t]*(?:$|[;:!?)\n]|[.,](?!\d)))", r"\1 a uno"),
        (r"(?<![\w.,])(\d{1,2}) a 1(?= per | contro |[ \t]*(?:$|[;!?)\n]|[.,](?!\d)))", r"\1 a uno"),
        # Years and tens
        (r"(?<=[a-z] )'(?=[4-9]\d(?![\w']))", ""),
        (r"(?<![\w.,/])((?:1?\d|2[01])[°º]) sec\.?(?! *$)(?!\w)", r"\1 secolo"),
        (r"(?<=\d)( ?)(g|mg|ml|l|L|kg)/(?:gg|die|giorno)(?!\w)", r"\1\2 al giorno"),
        (r"(?<=[a-z] )'(?=[2-9]0(?!\w))|(?<=[a-z] )'(?=[1-9]00(?!\w))", ""),
        # Electricity
        (r"(?<=\d)Ah(?!\w)|(?<=\dV \d\d) Ah(?!\w)", " ampere ora"),
        (r"(?<=\d) ?kVA(?!\w)", " kilovoltampere"),
        (
            (
                r"(?i)((?<!\w)(?:presa|fusibile|interruttore|caricatore|alimentatore|corrente|usb"
                r"|\d ?v)[ ,/:]{1,3}(?:\w+ )?)(\d{1,3}) ?A(?![\w-])"
            ),
            r"\1\2 ampere",
        ),
        (r"(?<=\d) ?cv(?!\w)", " CV"),
        (r"(?<![\w.,])(\d+,\d\d) (a|e|o) (\d+(?:,\d\d)?) ?(?:€|euro)(?!\w)", r"\1 € \2 \3 €"),
        (r"(?<=\d )msg(?!\w)", "messaggi"),
        (r"(?<=\b(?:tuoi|miei|suoi) )msg(?!\w)", "messaggi"),
        (r"(?<![\w.@/-])msg(?!\w)", "messaggio"),
        # "1 ° febbraio", "2 ° piano"
        (rf"(?<![\w.,/-])1 ?[°º] ?(?=(?i:{MONTHS})(?!\w))", "primo "),
        (rf"(?<![\w.,])(\d{{1,2}}) [°º] ?(?=(?:{MONTHS}|{RANKED})(?!\w))", r"\1° "),
        # A meter reading with a zero in front: "02754 mc"
        (r"(?<![\w.,])(0\d+) ?mc(?!\w)", r"\1 metri cubi"),
        (r"(?<=\b(?:al|il|un) )mc(?![\w/])", "metro cubo"),
        (r"(?<=\b(?:al|il|un) )(?:mq|m²|m2)(?![\w/])", "metro quadrato"),
        (r"(?<=\b(?:al|il|un) )[Kk]g(?![\w/])", "chilo"),
        (r"(?<=\b(?:al|il|un) )[Kk][Ww]h(?![\w/])", "chilowattora"),
        # A number after "n." that is said digit by digit has no other sign of its word.
        (r"(?<!\w)[Nn]\. ?(?=\d{7,12}(?![\w/]))", "numero "),
        # Before a mobile number, which is read early.
        (r"(?<!\w)([Tt])el\. ?(?=3[2-9]\d \d{6,7}(?!\w))", r"\1elefono "),
        (r"(?<!\w)([Cc])am\. (?=\d)", r"\1amera "),
        (r"(?<!\w)([Ii])nt\. ?(?=\d)", r"\1nterno "),
        (r"(?<=\d )pers(?:\.(?! *$)|(?![\w.]))", "persone"),
        (r"(?<!\w)([Mm])in\. (?=\d)", r"\1inimo "),
        (r"(?<!\w)([Mm])ax\. (?=\d)", r"\1assimo "),
        # "in casa max 4", but not "Boeing 737 Max 8"
        (r"(?m)((?:^|[,;:(] ?|(?<!\w)(?!air )[a-zà-ù\d][a-zà-ù]* )[Mm])ax (?=\d)(?<!\w Max )", r"\1assimo "),
        (r"(?<!\w)ca (?=\d)", "circa "),
        # "Viti x4", but not "Windows x64"
        (r"(?<=[a-z][a-zàèìòù] )[x×](?!86|64|32|16)(\d{1,2})(?= *(?:$|[,;!?)\n])|\.(?!\d))", r"per \1"),
    )
]


class Rules(rules.Rules):
    def prepare(self, text: str) -> str:
        text = re.sub("[’ʼ‘`´]", "'", text)
        text = re.sub(r"(?<!\w)(?<!alle )(?<!\bin )(\d+) cmq(?!\w)", r"\1 cm²", text)
        text = COUNT.sub(self._count, LAW.sub(self._law, SAINT.sub(self._saint, text)))
        text = re.sub(r"(?<![\w.])SS\. (?=Trinità|Annunziata|Vergine)", "Santissima ", text)
        text = re.sub(r"(?<![\w.])SS\. (?=Sacramento|Crocifisso|Redentore|Salvatore)", "Santissimo ", text)
        text = re.sub(r"(?<![\w.])SS\. (?=[A-Z][a-z]+(?:,| e(?:d)?) (?:S\. )?[A-Z])", "Santi ", text)
        text = FOR.sub("per", SHORTS.open(text))
        for what, by in OTHERS:
            text = what.sub(by, text)
        text = re.sub(r"(?<!\w)([1-5]) ?\^ ?(?=[A-Z](?!\w))", lambda m: CLASSES[int(m[1]) - 1] + " ", text)
        text = re.sub(r"(?<=classe )([1-5])\^", lambda m: CLASSES[int(m[1]) - 1], text)
        text = re.sub(r"(?<=classi )([1-5])e(?!\w)", lambda m: CLASSES[int(m[1]) - 1][:-1] + "e", text)
        for what in DAY_PLACES:
            text = what.sub(self._weekday, text)
        text = FOR_DAY.sub("per", text)
        text = re.sub(r"(?<!\w)([1-5])ª(?=[A-Z](?!\w))", lambda m: CLASSES[int(m[1]) - 1] + " ", text)
        text = HOUR_SPAN.sub(self._hours, text)
        text = DOTTED_HOUR.sub(r"\1\2:\3", text)
        text = HOURS_LAST.sub(self._run, HOURS_RUN.sub(self._run, text))
        text = MONEY.sub(r"\1\2 €", text)
        text = MONTH_YEAR.sub(lambda m: f"{SHORT_MONTHS[m[1].lower()]} ", text)
        text = MONTH_STOP.sub(lambda m: SHORT_MONTHS[m[1]], text)
        text = MONTH_END.sub(lambda m: SHORT_MONTHS[m[1]], text)
        text = MONTH_NAME.sub(lambda m: m[1] + SHORT_MONTHS[m[2].lower()], text)
        text = ONE_HOUR.sub(r"\1\2'1", text)
        text = ZERO_POINT.sub(lambda m: m[0] if SOFTWARE.search(ahead(m.string, m.start())) else f"0,{m[1]}", text)
        text = LASTS.sub(self._lasts, text)
        return DOTTED_DAY.sub(self._dotted, text)

    def fixed(self, text: str) -> list[Found]:
        """Say "30 anni" as "trent'anni"."""
        return [
            Found(m.start(), m.end(), None, self.language.say(self.language.first, int(m[1]))[:-1] + "'anni")
            for m in TENS.finditer(text)
        ]

    @staticmethod
    def _saint(found: re.Match[str]) -> str:
        name, place = found["name"] or found["any"], found["place"] or ""
        if name in {"Cuore", "Famiglia"}:
            return f"{place}{'Sacro' if name == 'Cuore' else 'Sacra'} {name}"
        if name[0] in "AEIOU":
            return f"{place}Sant'{name}"
        if name in FEMALE or (name.endswith("a") and name not in SAINT_A):
            return f"{place}Santa {name}"
        return f"{place}{'Santo' if name in SANTO or name.startswith('St') else 'San'} {name}"

    @staticmethod
    def _law(found: re.Match[str]) -> str:
        """Say "D.Lgs. 81/2008" as "decreto legislativo 81 del 2008"."""
        year = f"20{found[4]}" if (found[4] or "").startswith("0") else found[4]
        number = "numero " if found[2] else ""
        return f"{LAWS[found[1]]} {number}" + (f"{found[3]} del {year}" if year else "")

    @staticmethod
    def _count(found: re.Match[str]) -> str:
        """Say "2 cpr" as "2 compresse"."""
        return f"{found[1]} {COUNTED[found[2]][found[1] != '1']}"

    @staticmethod
    def _hours(found: re.Match[str]) -> str:
        """Say "7.30-20" as two times."""
        if not (found[2] or found[4]) or not 5 <= int(found[1]) < int(found[3]):
            return found[0]
        return f"{found[1]}:{found[2] or '00'}-{found[3]}:{found[4] or '00'}"

    @staticmethod
    def _run(found: re.Match[str]) -> str:
        """Say "3h28'15" as hours, minutes and seconds."""
        words = (("ora", "ore"), ("minuto", "minuti"), ("secondo", "secondi"))
        numbers = [*found.groups()] if len(found.groups()) == 3 else [*found.groups(), None]
        parts = [f"{int(n)} {word[int(n) > 1]}" for n, word in zip(numbers, words, strict=True) if n and int(n)]
        return " e ".join([", ".join(parts[:-1]), parts[-1]] if len(parts) > 1 else parts) or found[0]

    @staticmethod
    def _weekday(found: re.Match[str]) -> str:
        name = DAYS[found["day"].lower()]
        if name == "martedì" and re.search(r"(?<![\d:.,])\d\d? $", ahead(found.string, found.start())):
            # "dal 12 gen. al 30 mar."
            return found[0]
        return name.capitalize() if found["day"][0].isupper() else name

    @staticmethod
    def _lasts(found: re.Match[str]) -> str:
        hours, minutes = int(found[2]), int(found[3])
        said = [f"{hours} or{'a' if hours == 1 else 'e'}"] * (hours > 0)
        said += [f"{minutes} minut{'o' if minutes == 1 else 'i'}"] * (minutes > 0)
        return f"{found[1]} {' e '.join(said)}" if said else found[0]

    def _dotted(self, found: re.Match[str]) -> str:
        day, month = int(found[2]), int(found[3] or found[4])
        return f"{found[1]}{'primo' if day == 1 else day} {self.language.months[month - 1]}"
