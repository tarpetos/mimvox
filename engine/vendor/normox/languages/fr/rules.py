"""French: short forms of everyday life and of chats, dates with full stops, sizes with a letter."""

import re

from mimvox_normalizer import rules
from mimvox_normalizer.rules import SPACE, Shorts, ahead

SHORTS = Shorts(
    {
        "stp": "s'il te plaît",
        "tkt": "t'inquiète",
        "tqt": "t'inquiète",
        "dsl": "désolé",
        "ds": "dans",
        "bcp": "beaucoup",
        "slt": "salut",
        "bjr": "bonjour",
        "bsr": "bonsoir",
        "pcq": "parce que",
        "pck": "parce que",
        "psk": "parce que",
        "ajd": "aujourd'hui",
        "auj": "aujourd'hui",
        "qd": "quand",
        "tjs": "toujours",
        "tjrs": "toujours",
        "tjr": "toujours",
        "qqch": "quelque chose",
        "qqn": "quelqu'un",
        "cmtv": "comme tu veux",
        "jtm": "je t'aime",
        "msg": "message",
        "nn": "non",
        "jms": "jamais",
        "vrmt": "vraiment",
        "rdc": "rez-de-chaussée",
        "pces": "pièces",
        "ét.": "étage",
        "rte": "route",
        "tél": "téléphone",
        "tél.": "téléphone",
        "qté": "quantité",
        "kdo": "cadeau",
        "cdlt": "cordialement",
        "cordt": "cordialement",
        "cdlmt": "cordialement",
        "tlj": "tous les jours",
        "tlm": "tout le monde",
        "jsp": "je sais pas",
        "dvt": "devant",
        "pdt": "pendant",
        "vds": "vends",
        "tbe": "très bon état",
        "ttes": "toutes",
        "qques": "quelques",
        "qqs": "quelques",
        "rdvs": "rendez-vous",
        "aprèm": "après-midi",
        "aprem": "après-midi",
        "sdb": "salle de bains",
        "pdj": "petit-déjeuner",
        "ptit dej": "petit-déjeuner",
        "sté": "société",
        "cie": "compagnie",
        "appt": "appartement",
        "appt.": "appartement",
        "bât.": "bâtiment",
        "esc.": "escalier",
        "bur.": "bureau",
        "asc.": "ascenseur",
        "gar.": "garage",
        "réf.": "référence",
        "réf": "référence",
        "fact.": "facture",
        "cde": "commande",
        "resp.": "responsable",
        "serv.": "service",
        "dir.": "direction",
        "assoc.": "association",
        "éd.": "édition",
        "tabl.": "tableau",
        "coef.": "coefficient",
        "coeff.": "coefficient",
        "moy.": "moyenne",
        "temp.": "température",
        "prép.": "préparation",
        "vac.": "vacances",
        "inscr.": "inscription",
        "rens.": "renseignements",
        "suppl.": "supplément",
        "approx.": "environ",
        "incl.": "inclus",
        "sép.": "séparé",
        "prox.": "proche",
        "excep.": "exceptionnelle",
        "ttt": "traitement",
        "tps": "temps",
        "merc.": "mercredi",
    },
    small={
        "pk": "pourquoi",
        "mtn": "maintenant",
        "tt": "tout",
        "svt": "souvent",
        "num": "numéro",
        "cmt": "comment",
        "apt": "appartement",
        "gche": "gauche",
        "dte": "droite",
        "Ets": "Établissements",
        "Rdv": "Rendez-vous",
        "Apt": "Appartement",
        "SDB": "salle de bains",
        "pb": "problème",
        "pbs": "problèmes",
        "jrs": "jours",
        "gd": "grand",
        "gds": "grands",
    },
)
DAYS = {"lun": "lundi", "mar": "mardi", "mer": "mercredi", "jeu": "jeudi", "ven": "vendredi", "sam": "samedi"}
DAYS |= {"dim": "dimanche", "vend": "vendredi"}
MONTHS = "janv|févr?|mars|avril|mai|juin|juil|août|sept|oct|nov|déc"
BETWEEN = r"(?:et|ou|au|à|de|du|matin|midi|soir|après|fermé|ouvert)(?!\w)"
SHORT_MONTHS = {"janv": "janvier", "févr": "février", "fév": "février", "avr": "avril", "juil": "juillet"}
SHORT_MONTHS |= {"juill": "juillet", "sept": "septembre", "oct": "octobre", "nov": "novembre", "déc": "décembre"}
# "mer" is the sea and "jeu" a game, so without a full stop a day needs a clear place.
# After a dash the day ends a span ("lun. - ven."), which is read as one.
ALONE = r"(?<![\w.–-])(?<![–-] )"
DAY_PLACES = [
    re.compile(what)
    for what in (
        rf"{ALONE}(?P<day>(?i:lun|mer|jeu|vend?|sam|dim))\.(?= ?[,;:)/&]| {BETWEEN}| \d)",
        rf"{ALONE}(?P<day>(?i:mar))\.(?= ?[,;:)/&]| {BETWEEN}| \d{{1,2}} (?:{MONTHS}))",
        r"(?m)(?<= (?:et|au|ou|le) )(?P<day>lun|mar|mer|jeu|ven|sam|dim)(?=\.[ \t]*$)",
        rf"{ALONE}(?P<day>(?i:lun|mar|mer|jeu|ven|sam|dim))(?= \d{{1,2}} (?:{MONTHS})| \d{{1,2}} ?h(?!\w))",
        rf"{ALONE}(?P<day>lun|ven|sam|dim)(?= (?:matin|midi|soir|après-midi|(?:et|ou) (?:lun|sam|dim)(?!\w)))",
        r"(?<=di (?:et|ou) )(?P<day>sam|dim)(?![\w.-])",
        rf"{ALONE}(?P<day>(?i:lun|mar|mer|jeu|ven|sam|dim))(?= (?:[12]?\d|3[01])(?: à \d| vers| ?:|,|\.? *$))",
        r"(?<=\bsf )(?P<day>lun|mar|mer|jeu|ven|sam|dim)(?!\w)(?:\.(?! *$))?",
        r"(?<=\bsauf )(?P<day>lun|mar|mer|jeu|ven|sam|dim)(?!\w)(?:\.(?! *$))?",
        rf"{ALONE}(?<!\b[Ll]a )(?<!\ben )(?<!\bde )(?<!\ble )(?P<day>mar|mer|jeu)(?= (?:matin|soir|après-midi)(?!\w))",
        r"(?<!\w)(?:ce|le|du|au|chaque|pour) (?P<day>lun|ven|sam|dim)(?![\w.-])",
    )
]
DAY = "lun|mar|mer|jeu|ven|sam|dim"
SPAN = re.compile(rf"(?<![\w.-])((?i:{DAY}))\.? ?[-–] ?((?i:{DAY}))(?![\w-])(?:\.(?! *$))?")
# "lu-ve 8h", "Lu, ma, je : 9h": two letters are a day only beside others.
SHORT_DAYS = {"lu": "lundi", "ma": "mardi", "me": "mercredi", "je": "jeudi", "ve": "vendredi", "sa": "samedi"}
SHORT_DAYS["di"] = "dimanche"
SHORT_DAY = f"(?i:{'|'.join(SHORT_DAYS)})"
SHORT_SPAN = re.compile(
    rf"(?<![\w.'-])({SHORT_DAY})\.? ?[-–] ?({SHORT_DAY})(?![\w'-])\.?(?=,? ?:|,? \d|,? de \d|,? (?:et )?{SHORT_DAY}\W)"
)
SHORT_LIST = re.compile(rf"(?<![\w.'-]){SHORT_DAY}(?:(?:, ?| et | & |/){SHORT_DAY})+(?=,? ?:|,? \d{{1,2}} ?h| de \d)")
DIMENSIONS = re.compile(r"(?<!\w)([Dd])im\.(?= ?:? ?[LlHh]?\.? ?\d+(?:,\d+)? ?(?:cm|mm|m)? ?[x×])")
MONTH_YEAR = re.compile(rf"(?<!\w)({'|'.join(SHORT_MONTHS)})\. (?=(?:19|20)\d\d(?!\d))")
# "3 févr.," and "14 janv. à 9h" keep no full stop.
MONTH_END = re.compile(rf"(?<=[\dr] )({'|'.join(SHORT_MONTHS)})(?=\.[ \t]*(?:$|\n))")
MONTH_STOP = re.compile(rf"(?<=\d )({'|'.join(SHORT_MONTHS)})\.(?=[,;:)]| [a-zà-ÿ\d–-])")
# "le 27.12", "du 1.7. au 15.7.": a number with decimals has a comma here, a version stands after its name.
DOTTED_DAY = re.compile(
    r"(?<!\w)((?:[Ll]e|[Aa]u|[Dd]u) )(0?[1-9]|[12]\d|3[01])\.(?:(0[1-9]|1[0-2])(?:\.(?=[ ,;)]))?|([1-9])\.(?=[ ,;)]))"
    rf"(?![\d%€$°]|[.,]\d|{SPACE}?(?:[kcm]?m|k?g|l|L|cl|ml|h|[GMTK]o|[GM]Hz|euros?|pour|millions?|milliards?)(?!\w))"
)
# Sizes with a letter: "L 210 cm", "L 210 x l 90 x H 75 cm".
SIDES = {"L": "longueur", "l": "largeur", "H": "hauteur", "h": "hauteur", "P": "profondeur"}
# What stands before "le" and "la" of an address: "14 bis, av. Foch".
HOUSE = r"(?<!\w)(\d{1,4}(?: ?(?:bis|ter|[A-C]))?,? )"
STREET = r"(?=(?:du|des|de la|de|d'|[A-ZÉÈ][\w'-]))"
CAPITAL = "[A-ZÀÂÇÉÈÊÎÔ]"
MISTER = re.compile(
    rf"(?<![\w.@-])(?<!\d )(?<!\bM\. )M\.(?![A-Z]\.) ?(?=(?!Sc\b|Night\b|Pokora\b){CAPITAL}[\w.'-]|et M(?:me"
    rf"|adame)|l(?:e|a|es) [a-zA-Z]|l')"
)
# A capital word before "M." is a first or a last name, except these.
GREETS = re.compile(
    rf"(?:(?<!\w)(?i:bonjour|bonsoir|cher|merci|avec|pour|de|chez|à|a|et|ou|par|selon|que|comme|rdv|salut"
    rf"|contact|attn|dr"
    rf"|mais|signé|dont|sur|sans|directeur|maire|président|réalisateur|resp|gérant)"
    rf"|(?<!{CAPITAL})(?<!\w)[a-zà-ÿ][\w'-]*|[^\w\s]|\d) $"
)
INITIALS = re.compile(rf"(?<!\w)(?!M\.){CAPITAL}\. ?(?:{CAPITAL}[\w'-]+(?:,| et| &) )?$")
NEXT_INITIAL = re.compile(rf"{CAPITAL}[\w'-]+(?:,| et| &) (?!M\.){CAPITAL}\. ?{CAPITAL}")
# "RDV 9.30", "de 14.00 à 15.30"
HOUR = r"([01]?\d|2[0-3])\.([0-5]\d)(?![\d%€$£/]|[.,]\d| ?(?:[€$£%°]|euros?|[kcm]?m[²2]?|k?g|[mc]?l|kW|V|sur)(?!\w))"
DOTTED_HOUR = re.compile(
    rf"(?i)(?<!\w)((?:rdv|rendez-vous|réunion|départ|arrivée|train|dès|vers|jusqu'à|à partir de|ouvre|ferme"
    rf"|messe)(?: à)? ){HOUR}"
)
HOUR_SPAN = re.compile(rf"(?<![\w.,/-]){HOUR}( ?(?:à|-|–) ?){HOUR}")
NUMBER = r"\d+(?:[.,]\d+)?"
SIDE = rf"[LlHhP]\.? ?:? ?{NUMBER}(?: ?(?:cm|mm|m)(?!\w))?"
SIZE = re.compile(
    rf"(?<![\w.'-])(?:{SIDE}(?: ?[x×*,/-] ?| ))*[LlHhP]\.? ?:? ?{NUMBER} ?(?:cm|mm|m)(?![\w²³])"
    rf"|(?<![\w.'-]){SIDE}(?: ?[x×*] ?{SIDE})+(?![\w²³])"
)
ONE_SIDE = re.compile(rf"( ?[x×*/-] ?|, ?| |^)([LlHhP])\.? ?:? ?(?={NUMBER})")
# Short forms after a number, with their plural.
COUNTED = {
    "cp": "comprimé",
    "cps": "comprimé",
    "cpr": "comprimé",
    "gél": "gélule",
    "gel": "gélule",
    "sach": "sachet",
    "amp": "ampoule",
    "bouff": "bouffée",
    "pl": "place",
}
COUNT = re.compile(
    r"(?<![\w.,/-])(1/2|(?:\d ?- ?)?\d{1,3}) ?(cps|cpr|cp|gél|gel(?=\.)|sach|amp(?=\.)|bouff|pl(?=\.(?! ?(?:du"
    r"|des|d'|de la|[A-ZÉÈ]))))"
    r"(?!\w)(\.(?![ \t]*(?:$|\n)))?"
)
# "1/2 pension", "1/2 h"
HALF = re.compile(
    r"(?<![\w./,-])(?:(\d+) )?1/2[ -](?=(?:pension|finale|journée|tarif|heure|baguette|tasse|cuillère|bouteille"
    r"|page|dose|part|tour|litre"
    r"|kilo|sachet|poivron|pomme|botte|poulet|lune|frère|sœur|siècle|douzaine|verre|comprimé)s?(?!\w))"
)
HALF_HE = re.compile(r"(?:tarif|tour|litre|kilo|sachet|poivron|poulet|frère|siècle|verre|comprimé)")
PARTS = {"l": "litre", "L": "litre", "kg": "kilo", "h": "heure"}
PART = re.compile(r"(?<![\w./,-])(1/2|1/4|3/4) ?(l|L|kg|h|d'heure)(?![\w/'²-])\.?")
# "3h28'15"
RUN = re.compile(
    r"(?<![\w.,:/°])(?<!° )(?![4-7]'(?:0?\d"
    r"|1[01])(?!\d))(?:(\d{1,2}) ?h ?)?([0-5]?\d) ?['′] ?([0-5]\d)(?: ?(?:[\"”″]|'{2}|s(?!\w)))?(?![\w'\"])"
)
FLAT = re.compile(
    r"(?i)(?<!\w)(?:m²|m2|pièces|appart\w*|maison|étage|loue|loyer|cuisine|sdb|villa|studio|T[1-6])(?!\w)"
)
UNIT = r"(?: ?(?:€|euros?|[cm]?l|L|k?g|mg|min|mn|h|s)(?![\w²³/]))"
DATE_MONTH = "janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre"
OTHERS = [
    (re.compile(what), by)
    for what, by in (
        # Addresses: "14 bis av. Jean-Jaurès", "5 ch. du Moulin"
        (HOUSE + r"r\. ?" + STREET, r"\1rue "),
        (HOUSE + r"all\. ?" + STREET, r"\1allée "),
        (HOUSE + r"imp\. ?" + STREET, r"\1impasse "),
        (HOUSE + r"pl\. ?" + STREET, r"\1place "),
        (HOUSE + r"(?:fg|fbg)\.? " + STREET, r"\1faubourg "),
        (HOUSE + r"sq\. ?" + STREET, r"\1square "),
        (HOUSE + r"(?:rte|rte\.) " + STREET, r"\1route "),
        (HOUSE + r"ch\. ?(?=(?:du |des |de la |de l'|d'))", r"\1chemin "),
        (
            (
                r"(?<!\w)([Aa])v(?:\.|e\.?) ?(?!J\.|J-|JC|Jésus)(?=(?:du|des|de la|de l'|de|d') ?[A-ZÉÈa-zé]"
                r"|[A-ZÉÈ][\w'-]{2})"
            ),
            r"\1venue ",
        ),
        (r"(?<!\w)([Bb])(?:l?v?d|oul)\. ?(?=[A-ZÉÈd])", r"\1oulevard "),
        (r"(?<!\w)([Rr])és\. (?=(?:[Ll]es?|[Ll]a|du|des|de la|[A-ZÉÈ])(?!\w*:))", r"\1ésidence "),
        (r"(?<!\w)([Rr])és(?:a?\.|a) ?(?=:|au |obligatoire|conseillée|\d)", r"\1éservation "),
        (r"(?<!\w)ss (?=asc)", "sans "),
        (r"(?<=[eèr] )dr(?:\.(?! *$)|(?=\.? *$|,))", "droite"),
        (r"(?<!\w)(à|a) dr(?!\w)\.?(?! *[A-Z])", r"\1 droite"),
        (r"(?<!\w)à g\.(?= [a-z])", "à gauche"),
        # "ch. 412" in a hospital, "ch. double"
        (r"(?<!\w)([Cc])h\.? (?=\d{3}(?!\d)|double|simple|twin|d'hôtes?|parentale|meublée|individuelle)", r"\1hambre "),
        (r"(?<=\+ )ch\.?(?!\w)|(?<=€ de )ch\.?(?!\w)", "charges"),
        (r"((?i:hôtel|hôpital|clinique|étages?)[^\n]{0,12}, )ch\.? (?=\d{1,3}(?!\d))", r"\1chambre "),
        (r"(?<![\w.])([2-9]) ét\.(?=.)", r"\1 étages"),
        (r"(?<![\w.])St\. (?=[A-ZÉ][a-zé])", "Saint "),
        (r"(?<![\w.])N\.-?D\. (?=de |d'|du |des )", "Notre-Dame "),
        (r"(?<=(?:m²|m2) )hab\.?(?!\w)", "habitables"),
        (r"(?<!\w)([Ll])ot\. (?=(?:[Ll]e|[Ll]a|[Ll]es|du|des)(?!\w))", r"\1otissement "),
        (r"(?<=[Ss]alle )poly\.", "polyvalente"),
        (r"(?<=/mois )(?:cc|CC)(?!\w)", "charges comprises"),
        (r"(?<!\w)([ÉéEe])p\. ?(?=:? ?\d+(?:,\d+)? ?(?:mm|cm))", r"\1paisseur "),
        (r"(?<!\w)([Vv])oit\. ?(?=\d)", r"\1oiture "),
        (r"(?<=, )pl\. ?(?=\d)", "place "),
        (r"(?<!\w)([Oo])uv\. (?=(?:des|exc|à)(?!\w))", r"\1uverture "),
        (r"(?<!\w)([Oo])uv\. (?=(?:du|de|le|les|tous|\d))", r"\1uvert "),
        # Mail and offices
        (r"(?m)(?<![\w.])cdt(?=[,.!]|[ \t]*$)", "cordialement"),
        (r"(?m)(?<![\w.])Cdt(?=,|\.? *$)", "Cordialement"),
        (r"(?<!\w)(?:Mr|MR)\.? (?=[A-ZÉÈ][a-zé-]+(?!\w))", "Monsieur "),
        (
            r"(?m)((?<!\w)(?:chez|de|par|avec|à|notaire|avocate?|et) |^)Me (?=[A-ZÉÈ][a-zé]+[\w-]*(?!\w))",
            r"\1Maître ",
        ),
        (r"(?<!\w)Me (?=[A-ZÉÈ][\w-]+(?: [A-ZÉÈ][\w-]+)?,? (?:notaire|avocate?|huissier))", "Maître "),
        (r"(?<=[Ii]e )[Rr]ép\.(?! *$)|(?<=Ve )[Rr]ép\.(?! *$)", "République"),
        (r"(?<=[Ii]e )[Rr]ép(?=\. *$)|(?<=Ve )[Rr]ép(?=\. *$)", "République"),
        # Trains leave at "dép. 14h04"
        (r"(?<!\w)([Dd])ép\. ?(?=(?:à |: ?)?\d{1,2} ?[h:.])", r"\1épart "),
        (r"(?<!\w)([Aa])rr\. ?(?=(?:à |: ?)?\d{1,2} ?[h:.])", r"\1rrivée "),
        (r"(?<!\w)(\d{1,2}(?:er|e|è|ème)) arr\.(?=(?: *$)?)", r"\1 arrondissement"),
        (r"(?<!\w)([Dd])éb\. ?(?=(?:à |: ?)?\d{1,2} ?[h:.])", r"\1ébut "),
        (r"(?<!\w)(à|a) déb(?:\.(?! *$)|(?=\.? *$|,))", r"\1 débattre"),
        (r"(?<!\w)([Pp])ort\. ?(?=:? ?(?:0|\+33 ?)[67])", r"\1ortable "),
        (r"(?<=h du )mat(?!\w)|(?<=h\d\d du )mat(?!\w)|(?<=heures du )mat(?!\w)", "matin"),
        (r"(?<=[a-zé]\.)(?=\d{1,2}h\d\d(?!\w))", " "),
        # A span whose first hour has minutes: "7h30-9h"
        (r"(?<![\w.,:/-])(\d{1,2} ?h ?[0-5]\d) ?[-–—] ?(?=\d{1,2} ?h(?![a-z]))", r"\1 à "),
        (r"(?<=\d)(h(?:[0-5]\d)?) ?/ ?(\d{1,2}h(?:[0-5]\d)?) ?[-–] ?(?=\d{1,2}h(?:[0-5]\d)? ?/)", r"\1 à \2, "),
        (r"(?<![\w.,:/-])(?<![-–à] )(?!24)(\d{1,2} ?h(?:[0-5]\d)?) ?/ ?(?=\d{1,2} ?h(?![a-z]))", r"\1 à "),
        (
            r"(?<![\w])(RV|Rv) (?=(?:demain|à \d|le \d|lundi|mardi|mercredi|jeudi|vendredi|samedi)(?!\w))",
            "rendez-vous ",
        ),
        # Doses: "1 cp x 3/j", "3x/jour"
        (r"(?<= )[x×] ?(\d{1,2}) ?(?:fois|x)? ?/ ?j(?:r|our)?\.?(?!\w)", r"\1 fois par jour"),
        (r"(?<![\w.,/])(\d{1,2}) ?(?:fois|[x×]) ?/ ?j(?:r|our)?\.?(?!\w)", r"\1 fois par jour"),
        (r"(?<![\w.,/])(\d{1,2}) ?(?:fois|[x×]) ?/ ?sem(?:aine|\.)?(?!\w)", r"\1 fois par semaine"),
        (r"(?<![\w.,/])(\d{1,2}) ?(?:fois|[x×]) ?/ ?mois(?!\w)", r"\1 fois par mois"),
        (r"(?<![\w.,/])(\d{1,2})/(jour|semaine|mois|an)(?!\w)", r"\1 par \2"),
        (r"(?<=€) ?/ ?j(?:r|our)?s?(?!\w)", "/jour"),
        (r"(?<=/)sem(?:\.(?! *$)|(?!\w))", "semaine"),
        (r"(?<!\w)(brut|net|CC|HC|HT|TTC) ?/ ?(?=(?:mois|an|heure|jour|semaine)(?!\w))", r"\1 par "),
        (r"(?<![\w])([1-3])(?:er|e|è|ème|eme|nd) sem\.(?=.)", r"\1e semestre"),
        (r"(?<!\w)([Ss])em\.?(?= (?:\d|prochaine|dernière|suivante|du|de))", r"\1emaine"),
        (r"(?<!\w)(la|en|par|1) sem\.(?! *$)", r"\1 semaine"),
        (r"(?<![\w.,/])([2-9]|1\d) sem\.(?! *$)", r"\1 semaines"),
        (r"(?<=\d)( ?)(g|mg|ml|l|L|kg)/j(?:our|r)?(?!\w)", r"\1\2 par jour"),
        # "7 €/élève", "3 €/m", "15 €/10 €"
        (r"(?<=€)/(?=(?!mois|jour|heure|nuit|semaine|personne|pers|litre)[^\W\d_]{4,}(?!\w))", " par "),
        (r"(?<=€) ?/ ?(?:m|ml)(?![\w²³])", " par mètre"),
        (r"(?<=€) ?/ ?(?=\d+(?:,\d\d)? ?€)", ", "),
        (r"(?<=\d )art\.(?= [a-zé])", "articles"),
        (r"(?<!\w)((?:iPhone|iphone|Galaxy S|Pixel) ?\d{1,2}) (?=\d{2,4} ?[GT]o)", r"\1, "),
        (r"(?<=\d) ?cv(?!\w)", " ch"),
        # "- de 6 ans", "+ 18 ans"
        (r"(?<![\w-])- ?(?=de \d{1,3} ?(?:ans|mois|€|euros?|kg|km|min|h|jours|%)(?!\w))", "moins "),
        (r"(?<![\w.,])(?<!\d )\+ ?(?:de )?(?=\d{1,2} ans(?!\w))", "plus de "),
        (
            r"(?<=[Ll]es )- ?(?=\d{1,2} ans(?!\w))|(?<=[,(;:] )[-–] ?(?=\d{1,2} ans(?: gratuit| ?[:,;)]|\.? *$))",
            "moins de ",
        ),
        (r"(?<![\w<>=])< ?(?=\d+(?:,\d+)? ?(?:ans|mois|€|kg|euros)(?!\w))", "moins de "),
        (r"(?<![\w<>=-])> ?(?=\d+(?:,\d+)? ?(?:ans|mois|€|kg|euros)(?!\w))", "plus de "),
        (r"(?<=[a-zé]) \+ (?=de? |tard|tôt|vite|loin|petit|grand)", " plus "),
        (r"(?<![\w.])[àÀ] ?\+(?! ?\d)", "à plus"),
        (r"(?<![\w.])(?:[àÀ]|a) (?:tte|tt'?h|toute)(?=[ ,.!]* *(?:$|[,.!?\n]))", "à tout à l'heure"),
        # Times: "4 x 25 €", but sizes are joined with another word.
        (rf"(?<![\w.,/-])(?<![x×] )(\d{{1,3}}) ?[x×] ?(?=\d+(?:[.,]\d+)?{UNIT}(?! ?[x×]))", r"\1 fois "),
        (r"(?<=[a-zé]) [x×] (?=\d+(?:,\d+)? ?(?:€|euros))", " fois "),
        (r"(?<!\w)([23]) ?[x×] ?8(?=\W|$)(?! ?(?:cm|mm|m)(?!\w))(?<=[23][x×]8)", r"\1 huit"),
        (
            r"(?<![\w.,/-])(?<![x×] )(\d{1,2}) ?[x×] ?(?=\d{1,3} (?!mètres|centi|milli|pouces)[a-zé]{3,}s(?!\w))",
            r"\1 fois ",
        ),
        # Money without its sign
        (
            (
                r"(?i)(?<!\w)((?:sous-)?total|montant|à payer|somme|payé|coûté|dépensé|vaut|réglé|remboursé|loyer|prix)"
                r"( (?:de |à )?|(?: TTC)? ?: ?)(\d+,\d\d)(?![\d%]| ?[€%$£\w]| ?[-–/] ?\d)"
            ),
            r"\1\2\3 €",
        ),
        (r"(?<![\w.,])(\d+,\d\d)(?= (?:à|et|ou) \d+(?:,\d\d)? ?(?:€|euros)(?! le mètre))", r"\1 €"),
        # Clothes
        (r"(?<!\w)T\. ?(?=(?:3[2-9]|4\d|5[0-6]|[SMLX]{1,3})(?!\w))", "taille "),
        (
            (
                r"(?i)(?<!\w)(robe|jean|jupe|pull|veste|pantalon|manteau|chemise|t-shirt) T ?(?=(?:3[2-9]|4\d"
                r"|5[0-6])(?!\d))"
            ),
            r"\1 taille ",
        ),
        (
            r"(?i)(?<!\w)(chaussures|baskets|bottes|sandales|bottines|chaussons|tongs|pantoufles) p\. ?(?=\d\d(?!\d))",
            r"\1 pointure ",
        ),
        (r"(?<=\d )t(?=-?shirts?(?!\w))", "T"),
        (r"(?<=\d (?:cm|mm), )H\.? ?:? ?(?=\d)|(?<=\d (?:cm|mm) )H\.? ?:? ?(?=\d)", "hauteur "),
        # Electricity
        (r"(?<=\d)Ah(?!\w)|(?<=\dV \d\d) Ah(?!\w)", " ampères-heures"),
        (r"(?<=\d) ?kVA(?!\w)", " kilovoltampères"),
        (
            (
                r"(?i)((?<!\w)(?:prise|fusible|disjoncteur|chargeur|alimentation|intensité|courant|usb"
                r"|\d ?v)[ ,/:]{1,3}(?:\w+ )?)(\d{1,3}) ?A(?![\w-])"
            ),
            r"\1\2 ampères",
        ),
        # School and books
        (r"(?<!\w)([Ee])x(?:o|os|\.)? ?(?=\d{1,2}(?!\w|[.,]\d))", r"\1xercice "),
        (r"(?<!\w)([Ee])x(?:\. ?)(?=: ?\w)", r"\1xemple "),
        (r"(exercices? \d{1,2}(?:(?:, | et |-)\d{1,2})*,?) p\.? ?(?=\d)", r"\1 page "),
        (r"(?<!\w)([Ll]es|[Dd]es|[Aa]ux) p\. ?(?=\d)", r"\1 pages "),
        (r"(?<![\w.])p\. ?(?=\d{1,4} ?(?:-|–|à|et) ?\d{1,4}(?!\d|[.,/]\d| ?[a-zé€%]))", "pages "),
        (r"(?<!\w)([Aa])l\. ?(?=\d{1,2}(?!\d))", r"\1linéa "),
        (r"(?<!\w)([Ff])ig\. ?(?=\d)", r"\1igure "),
        # "août 19, 2016"
        (rf"(?<!\w)({DATE_MONTH}) (\d{{1,2}}), (?=(?:19|20)\d\d(?!\d))", r"\2 \1 "),
        # Codes
        (r"(?<!\w)(SIRE[TN]) ?(:|n°)? ?(\d{3}) ?(\d{3}) ?(\d{3})(?: ?(\d{5}))?(?!\d)", r"\1\2 \3, \4, \5, \6"),
        (r"(?i)((?:digi)?code ?:? ?)(\d)(\d)(\d)(\d) ?([A-Z])(?!\w)", r"\1\2 \3 \4 \5 \6"),
        (r"(?<!\w)([JH])-(?=\d{1,3}(?![\w-]))", r"\1 moins "),
        (r"(?<![\w.,/])(?<!\d )(?<!/)km (?=\d{1,3}(?:[.,]\d)?(?!\d| \d))", "kilomètre "),
        # Kitchen
        (r"(?<![\w.,])([1-6](?:/2)?) ?cc (?=de (?!cylindrée)|d')", r"\1 càc "),
        (r"(?<![\w.,/])(\d{1,2})/(\d{1,2})(?= ?(?:pers|personnes|ans|parts)(?!\w))", r"\1 à \2"),
        # Halves
        (r"(?<![\w./,-])1/2 (?:c\.? ?|cuil(?:lère|\.)? ?)à ?(?:s(?:oupe|\.)?)(?!\w)", "une demi-cuillère à soupe"),
        (r"(?<![\w./,-])1/2 (?:c\.? ?|cuil(?:lère|\.)? ?)à ?(?:c(?:afé|\.)?)(?!\w)", "une demi-cuillère à café"),
        (r"(?<=\d )(an|ans|jours?|mois|kg|kilos?|litres?) (?:et )?1/2(?!\w|/)", r"\1 et demi"),
        (r"(?<=\d )(heures?|h) (?:et )?1/2(?!\w|/)", r"\1 et demie"),
        # Chats
        (r"(?m)(?:^|(?<=[.!?,] ))C (?=(?:bon|pas|koi|quoi|ok|cool)(?!\w))", "C'est "),
        (
            (
                r"(?<![\w.@/'-])c(?= (?:koi|quoi|pas|bon|ok|cool|mort|trop|toujours|qui|où|quand|combien|comment"
                r"|super|bien|vrai|fait|chaud|nul|parti)(?!\w))"
            ),
            "c'est",
        ),
        (r"(?<=c'est )koi(?!\w)|(?<![\w@/-])koi(?= ?\?| tu )", "quoi"),
        (r"(?<![\w.@/'-])[Gg](?= (?:pas|vu|fait|eu|pris|reçu|oublié|faim|fini|mangé|trop|besoin|envie)(?!\w))", "j'ai"),
        (r"(?<![\w@/-])qq(?= [a-zé]+[sx](?!\w))", "quelques"),
        (r"(?<![\w@/-])ts (?=les )", "tous "),
        (
            r"(?<![\w@/-])sf (?=(?:le |lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche|lun|dim|sam|jours|week))",
            "sauf ",
        ),
        (r"(?<!\w)j\. (?=fériés?)", "jours "),
        (r"(?<!\w)cv ?(?=\?)", "ça va "),
        (r"(?<=\d )msg(?!\w)", "messages"),
        (r"(?<=\d )(?:pcs|p\.)(?=,? (?:\d+ ?m[²2]|cuisine))", "pièces"),
        # "le kg", "prix au m2", "par kWh"
        (r"(?<=\b(?:[Ll]e|[Aa]u|[Dd]u) )kg(?![\w/])", "kilo"),
        (r"(?<=\b[Pp]ar )kg(?![\w/])", "kilo"),
        (r"(?<=\b(?:[Ll]e|[Aa]u|[Dd]u) )(?:m²|m2)(?![\w/])", "mètre carré"),
        (r"(?<=\b[Pp]ar )(?:m²|m2)(?![\w/])", "mètre carré"),
        (r"(?<=\b(?:[Ll]e|[Aa]u|[Dd]u) )(?:m³|m3)(?![\w/])", "mètre cube"),
        (r"(?<=\b(?:[Ll]e|[Aa]u|[Dd]u) )[kK][Ww]h(?![\w/])", "kilowatt-heure"),
        (r"(?<=\b[Pp]ar )[kK][Ww]h(?![\w/])", "kilowatt-heure"),
        (r"(?<=\b(?:[Ll]e|[Aa]u) )km(?![\w/])", "kilomètre"),
        # "200K de fichiers", but not "en 4K de"
        (r"(?<![\w.,])(\d{2,3})[kK](?= (?:de |d'|vues|abonnés|followers|personnes|euros))", r"\1 000"),
        # "tu me dois 23,50 pour le resto"
        (
            (
                r"(?<!\w)((?:me|te|lui|nous|vous|leur) (?:dois|doit|devez|doivent) |[Çç]a (?:fait|coûte) )(\d+,\d\d)"
                r"(?= (?:pour|chacun|chacune|en tout|au total|de plus)(?!\w)| ?[?!;)]|[,.] |\.? *$)"
            ),
            r"\1\2 €",
        ),
        (r"(?<=€ )(?:cc|CC)(?!\w)", "charges comprises"),
        (r"(?<=€ )(?:hc|HC)(?!\w)", "hors charges"),
        (r"(?<=[Hh]ors )ch\.", "charges"),
        (r"(?<=\d )r\. (?=(?:de|du|des|d'|[A-ZÉ][a-zé]))", "rue "),
        (r"(?<![\w.])([Pp])l\. (?=(?:de|du|des|d'|[A-ZÉ][a-zé]))", r"\1lace "),
        (r"(?<![\w.])([Ii])mp\. (?=(?:de|du|des|d'))", r"\1mpasse "),
        (r"(?<!\w)([Vv])ol\. ?(?=\d)", r"\1olume "),
        (r"(?<!\w)([Nn])o\.? (?=\d)", r"\1uméro "),
        (r"(?<!\w)([Mm])in\. (?=\d)", r"\1inimum "),
        (r"(?<!\w)([Mm])ax\. (?=\d)", r"\1aximum "),
        # "à 3 max 4", but not "Nike Air Max 90"
        (r"(?m)((?:^|[,;:(] ?|(?<!\w)(?!air )[a-zà-ÿ\d][a-zà-ÿ]* )[Mm])ax (?=\d)(?<!\w Max )", r"\1aximum "),
        (r"(?<=\d) pers(?![\w.])", " personnes"),
        (
            r"(?<![\w.@/-])pr(?= (?:les?|la|un|une|moi|toi|lui|nous|vous|eux|ce|ça|ma|mon|ta|ton|demain|\d+)(?!\w))",
            "pour",
        ),
        (r"(?<=\d )mns(?!\w)", "minutes"),
        (r"(?<!\w)env (?=\d)", "environ "),
        (r"(?<!\w)([Tt])el(?= ?:? ?0\d)", r"\1éléphone"),
        # "Vis x4", but not "Windows x64"
        (r"(?<=[a-zé][a-zé] )[x×](?!86|64|32|16)(\d{1,2})(?= *(?:$|[,;!?)\n])|\.(?!\d))", r"fois \1"),
    )
]


class Rules(rules.Rules):
    def prepare(self, text: str) -> str:
        text = SHORTS.open(re.sub("[’ʼ‘`´]", "'", text))
        text = DIMENSIONS.sub(r"\1imensions", text)
        text = MISTER.sub(self._mister, text)
        text = SHORT_SPAN.sub(lambda m: f"{SHORT_DAYS[m[1].lower()]} à {SHORT_DAYS[m[2].lower()]}", text)
        text = SHORT_LIST.sub(self._short_days, text)
        if FLAT.search(text):
            # "T3, 2 ch." has bedrooms, "90 ch." of a car horses.
            text = re.sub(r"(?<![\w.,])([1-9]) ch(?:\.(?! *$)|(?![\w.]))", r"\1 chambres", text)
            text = text.replace("1 chambres", "1 chambre") if re.search(r"(?<!\d)1 chambres", text) else text
        text = SPAN.sub(lambda m: f"{DAYS[m[1].lower()]} à {DAYS[m[2].lower()]}", text)
        for what in DAY_PLACES:
            text = what.sub(self._weekday, text)
        for what, by in OTHERS:
            text = what.sub(by, text)
        text = COUNT.sub(self._count, text)
        text = HALF.sub(self._half, PART.sub(self._part, text))
        text = DOTTED_HOUR.sub(r"\1\2h\3", HOUR_SPAN.sub(self._hours, text))
        text = RUN.sub(self._run, text)
        text = MONTH_YEAR.sub(lambda m: f"{SHORT_MONTHS[m[1]]} ", text)
        text = MONTH_STOP.sub(lambda m: SHORT_MONTHS[m[1]], text)
        text = MONTH_END.sub(lambda m: SHORT_MONTHS[m[1]], text)
        text = SIZE.sub(self._size, text)
        return DOTTED_DAY.sub(self._dotted, text)

    @staticmethod
    def _mister(found: re.Match[str]) -> str:
        before, after = ahead(found.string, found.start()), found.string[found.end() :][:60]
        if INITIALS.search(before) or NEXT_INITIAL.match(after):
            return found[0]
        return "Monsieur " if not before.strip() or before[-1] in '\n([«"-' or GREETS.search(before) else found[0]

    @staticmethod
    def _short_days(found: re.Match[str]) -> str:
        said = re.sub(r"\w+", lambda m: SHORT_DAYS.get(m[0].lower(), m[0]), found[0])
        return said[0].upper() + said[1:] if found[0][0].isupper() else said

    @staticmethod
    def _count(found: re.Match[str]) -> str:
        """Say "2 cp." as "2 comprimés"."""
        many = found[1] not in {"1", "1/2"}
        return f"{'demi' if found[1] == '1/2' else found[1]} {COUNTED[found[2]]}{'s' * many}"

    @staticmethod
    def _part(found: re.Match[str]) -> str:
        """Say "1/2 l" as "un demi-litre" and "3/4 h" as "trois quarts d'heure"."""
        unit = PARTS.get(found[2], "heure")
        if found[1] == "1/2":
            return f"{'une' if unit == 'heure' else 'un'} demi-{unit}"
        return f"{'un quart' if found[1] == '1/4' else 'trois quarts'} {"d'" if unit == 'heure' else 'de '}{unit}"

    @staticmethod
    def _half(found: re.Match[str]) -> str:
        if found[1]:
            return found[0]
        before = ahead(found.string, found.start())
        if re.search(r"(?i)(?<!\w)(?:la|le|les|en|une?|des|à|cette?) $", before) or re.match(
            r"pension|finale|tarif", found.string[found.end() :]
        ):
            return "demi-"
        return ("un" if HALF_HE.match(found.string, found.end()) else "une") + " demi-"

    @staticmethod
    def _hours(found: re.Match[str]) -> str:
        """Say "14.00 à 15.30" as hours, but not "1.20 à 1.50", which may be a price."""
        if not 6 <= int(found[1]) < int(found[4]):
            return found[0]
        return f"{found[1]}h{found[2]}{found[3]}{found[4]}h{found[5]}"

    @staticmethod
    def _run(found: re.Match[str]) -> str:
        """Say "3h28'15" as hours, minutes and seconds."""
        parts = [(found[1], "heure"), (found[2], "minute"), (found[3], "seconde")]
        return " ".join(f"{int(n)} {word}{'s' * (int(n) > 1)}" for n, word in parts if n and int(n))

    @staticmethod
    def _weekday(found: re.Match[str]) -> str:
        name = DAYS[found["day"].lower()]
        return found[0][: found.start("day") - found.start()] + (
            name.capitalize() if found["day"][0].isupper() else name
        )

    @staticmethod
    def _size(found: re.Match[str]) -> str:
        """Say "L 210 x l 90 cm" as "longueur 210, largeur 90 cm"; a lone "l" is more often a mistake for "1"."""
        before = ahead(found.string, found.start())
        if before.lower().endswith("taille ") or (
            found[0][0] in "lhP" and not ONE_SIDE.search(found[0], 1) and not re.search(r"\d ?(?:cm|mm|m),? $", before)
        ):
            return found[0]
        return ONE_SIDE.sub(lambda m: ("" if not m[1] else ", " if m[1].strip() else " ") + f"{SIDES[m[2]]} ", found[0])

    def _dotted(self, found: re.Match[str]) -> str:
        day, month = int(found[2]), int(found[3] or found[4])
        return f"{found[1]}{'1er' if day == 1 else day} {self.language.months[month - 1]}"
