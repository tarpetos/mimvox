"""German short forms, times, prices and ordinals as people type them in chats, notes and adverts."""

import re

from mimvox_normalizer.rules import ahead

NBSP = "[ \u00a0]"
WORD = r"[A-Za-zÄÖÜäöüß]"
DAYS = {"Mo": "Montag", "Di": "Dienstag", "Mi": "Mittwoch", "Do": "Donnerstag", "Fr": "Freitag", "Sa": "Samstag"}
DAYS["So"] = "Sonntag"
DAY = "(?:Mo|Di|Mi|Do|Fr|Sa|So)"
MONTHS = {
    "Jan": 0,
    "Feb": 1,
    "Febr": 1,
    "Mrz": 2,
    "Mär": 2,
    "Apr": 3,
    "Jun": 5,
    "Jul": 6,
    "Aug": 7,
    "Sept": 8,
    "Sep": 8,
}
MONTHS |= {"Okt": 9, "Nov": 10, "Dez": 11}
MONTH = "Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember"
# With a full stop these mean one thing wherever they stand.
SHORTS = {
    "tägl": "täglich",
    "tgl": "täglich",
    "wöchentl": "wöchentlich",
    "wchtl": "wöchentlich",
    "monatl": "monatlich",
    "mtl": "monatlich",
    "jährl": "jährlich",
    "stündl": "stündlich",
    "telef": "telefonisch",
    "geschl": "geschlossen",
    "zw": "zwischen",
    "verh": "verheiratet",
    "erm": "ermäßigt",
    "neuw": "neuwertig",
    "Fam": "Familie",
    "Geschw": "Geschwister",
    "Gebr": "Gebrüder",
    "Hrn": "Herrn",
    "Frl": "Fräulein",
    "Fa": "Firma",
    "Inh": "Inhaber",
    "Az": "Aktenzeichen",
    "Hst": "Haltestelle",
    "Etg": "Etage",
    "Erw": "Erwachsene",
    "Grdst": "Grundstück",
    "Wfl": "Wohnfläche",
    "Wohnfl": "Wohnfläche",
    "Nfl": "Nutzfläche",
    "Hj": "Halbjahr",
    "Mitgl": "Mitglieder",
    "Besichtig": "Besichtigung",
    "Hausaufg": "Hausaufgaben",
    "Frühst": "Frühstück",
    "Gartenant": "Gartenanteil",
    "Temp": "Temperatur",
    "Pfr": "Pfarrer",
    "abh": "abholen",
    "umst": "umsteigen",
    "gegr": "gegründet",
    "sportl": "sportlich",
    "versandkostenfr": "versandkostenfrei",
    "Abf": "Abfahrt",
    "Ank": "Ankunft",
    "Anf": "Anfang",
    "Abh": "Abholung",
    "Abspr": "Absprache",
    "Vereinb": "Vereinbarung",
    "Reserv": "Reservierung",
    "Tischreserv": "Tischreservierung",
    "Öffnungsz": "Öffnungszeiten",
    "Sprechz": "Sprechzeiten",
    "Einl": "Einlass",
    "Beg": "Beginn",
    "Endst": "Endstand",
    "Mannsch": "Mannschaft",
    "Wdh": "Wiederholungen",
    "Vollz": "Vollzeit",
    "Teilz": "Teilzeit",
    "Überw": "Überweisung",
    "Krankschr": "Krankschreibung",
    "Hackfl": "Hackfleisch",
    "Schnittl": "Schnittlauch",
    "Elternspr": "Elternsprechtag",
    "Umst": "Umstieg",
    "Rechn": "Rechnung",
    "Barz": "Barzahlung",
    "Bhf": "Bahnhof",
    "Terr": "Terrasse",
    "Blk": "Balkon",
    "Nachm": "Nachmittag",
    "Vorm": "Vormittag",
    "Unterr": "Unterricht",
    "Prüf": "Prüfung",
    "Adr": "Adresse",
    "Ansprechp": "Ansprechpartner",
    "Abschn": "Abschnitt",
    "Kto": "Konto",
    "Verp": "Verpackung",
    "Durchschn": "Durchschnitt",
    "spätest": "spätestens",
    "frühest": "frühestens",
    "geg": "gegen",
    "zus": "zusammen",
    "getr": "getragen",
    "mitbr": "mitbringen",
    "gült": "gültig",
    "san": "saniert",
    "renov": "renoviert",
    "möbl": "möbliert",
    "entf": "entfällt",
    "sof": "sofort",
    "zahlb": "zahlbar",
    "gepl": "geplant",
    "unverb": "unverbindlich",
    "kostenl": "kostenlos",
    "schriftl": "schriftlich",
    "mündl": "mündlich",
    "persönl": "persönlich",
    "vorauss": "voraussichtlich",
    "voraussichtl": "voraussichtlich",
    "regelm": "regelmäßig",
    "jew": "jeweils",
    "versch": "verschiedene",
    "div": "diverse",
    "insg": "insgesamt",
    "durchschn": "durchschnittlich",
    "nä": "nächste",
}
SHORT = re.compile(rf"(?<![\w.@/&-])({'|'.join(sorted(SHORTS, key=len, reverse=True))})\.(?![\w@-]|\.\w)")
# Verses and parts of words are left: "Vers. 5".
NUMBERED = {
    "Aufg": "Aufgabe",
    "Ausg": "Ausgabe",
    "Gl": "Gleis",
    "Jg": "Jahrgang",
    "Wo": "Woche",
    "Geb": "Gebäude",
    "Abt": "Abteilung",
    "Übg": "Übung",
    "Hs": "Haus",
}
BEFORE_NUMBER = re.compile(rf"(?<![\w.-])(?<!\d )({'|'.join(NUMBERED)})\. ?(?=\d{{1,3}}(?!\d|\.\d|\. [A-ZÄÖÜ]))")
# "zu verm.", "Putzhilfe ges.": these are short for other words elsewhere.
PLAIN = [
    (re.compile(what, re.MULTILINE), by)
    for what, by in (
        (r"(?<!\w)(?:u\. ?Ä\.|u\. ?ä\.)", "und Ähnliches"),
        (r"(?<!\w)o\. ?[Ää]\.", "oder Ähnliches"),
        (r"(?<!\w)u\. ?dgl\.", "und dergleichen"),
        (r"(?<!\w)u\. ?s\. ?w\.", "und so weiter"),
        (r"(?<!\w)[Uu]\. ?A\. ?w\. ?g\.", "Um Antwort wird gebeten"),
        (r"(?<=[Zz]u )verm\.", "vermieten"),
        (r"(?<=[Zz]u )verk\.", "verkaufen"),
        (r"(?<=[a-zäöüß.] )ges\.(?=,| *$| (?:zum|ab|für|f\.|per|als|mit|bis)(?!\w))", "gesucht"),
        (r"(?<=[a-zäöüß.,] )n\. (?=(?:Absprache|Abspr|Vereinb|Bedarf|Hause|Anmeld|d(?:em|er|en))(?:\w*))", "nach "),
        (r"(?<=[a-zäöüß.] )f\. (?=[A-ZÄÖÜ][a-zäöüß]|\d|den |die |das )", "für "),
        (r"(?<=[a-zäöüß] )m\. (?=[A-ZÄÖÜ][a-zäöüß]{2})", "mit "),
        (r"(?<=[a-zäöüß.] )a\. (?=(?:0?[1-9]|[12]\d|3[01])\. ?(?:(?:0?[1-9]|1[0-2])\.|[JFMASOND][a-zä]{2}))", "am "),
        (r"(?<!\w)p\. ?P\.(?!\w)|(?<=\d )pP(?!\w)", "pro Person"),
        (r"(?<=[\d%€] )p\. ?a\.(?!\w)", "pro Jahr"),
        (r"(?<!\w)Ausg\. (?=[A-Z](?!\w))", "Ausgang "),
        (r"(?<!\w)Gr\. (?=(?:\d?X{0,3}[SL]|M)(?![\w.]))", "Größe "),
        (r"(?<![\w-])(?!Komp)([A-ZÄÖÜ][a-zäöüß]{2,})pl\.(?= \d|,)", r"\1platz"),
        (r"(?<!\w)(Hinter|Vorder|Reihen|Mehrfamilien|Einfamilien|Ferien|Wohn)hs\.", r"\1haus"),
        (r"(?<!\w)(Mathe|Deutsch|Englisch|Klassen|Haus|Garten|Bau|Büro|Fach)arb\.", r"\1arbeit"),
        (r"(?<!\w)([Ss])tellvertr\. (?=[A-ZÄÖÜ])", r"\1tellvertretender "),
        # "16.Nov.2023"
        (
            r"(?<![\w.])(\d{1,2}\.) ?(Jan|Feb|Mrz|Apr|Jun|Jul|Aug|Sept?|Okt|Nov|Dez)\.(?=(?:19|20)\d\d(?!\d))",
            r"\1 \2. ",
        ),
        (r"(?<=[a-zäöüß])(?<!stell)vertr\.(?=,| )", "vertrag"),
        (r"(?<=[a-zäöüß]{3})str\.(?= *$)", "straße."),
        (r"(?<!\w)(WG|\d)-Zi\.(?!\w)", r"\1-Zimmer"),
        (r"(?<=-)Zi\.-App\.", "Zimmer-Apartment"),
        (r"(?<=Zimmer-)App\.", "Apartment"),
        (r"Std\.-Wo\.?(?!\w)", "Stunden-Woche"),
        (r"(?<!\w)Ref\. (?=[A-ZÄÖÜ][a-zäöüß])", "Referat "),
        (r"(?<!\w)1 geh\. TL(?!\w)", "ein gehäufter Teelöffel"),
        (r"(?<!\w)1 geh\. EL(?!\w)", "ein gehäufter Esslöffel"),
        (r"(?<!\w)1 gestr\. TL(?!\w)", "ein gestrichener Teelöffel"),
        (r"(?<!\w)1 gestr\. EL(?!\w)", "ein gestrichener Esslöffel"),
        (r"(?<=\d )geh\. (?=[TE]L)", "gehäufte "),
        (r"(?<=\d )gestr\. (?=[TE]L)", "gestrichene "),
        (r"(?<!\w)1 Msp\.?(?!\w)", "eine Messerspitze"),
        (r"(?<=\d )Msp\.?(?!\w)", "Messerspitzen"),
        # "VVK 14,-/AK 17,-"
        (r"(?<=\d),[-–]{1,2}/(?=AK|Abendk)", " €, "),
        (r"(?<=\d),[-–]{1,2}/(?=[A-ZÄÖÜ])", " €/"),
        (r"(?<!\w)1 Pr\. (?=[A-ZÄÖÜ])", "eine Prise "),
        (r"(?<!\w)1 (?=(?:abends|morgens|mittags|tägl|täglich)(?!\w))", "eine "),
        (r"(?<=[a-zäöüß])gr\. ?(?=\d)", "größe "),
        (r"(?<=\d )S\./Min\.?(?!\w)", "Seiten pro Minute"),
        (r"(?<!\w)Hl\. (?=Messe|Familie|Nacht|Kommunion|Drei|Schrift)", "Heilige "),
        (r"(?<!\w)EG-Whg\.?(?!\w)", "Erdgeschosswohnung"),
        (r"(?<!\w)DZ(?!\w)(?= \d|,| *$| mit| inkl)|(?<=[Ii]m )DZ(?!\w)", "Doppelzimmer"),
        (r"(?<!\w)EZ (?=\d{2,3} ?€)|(?<=[Ii]m )EZ(?!\w)", "Einzelzimmer "),
        (r"(?<!\w)[Vv]\.a\.G\.", "VaG"),
        (r"(?<!\w)z\. ?H(?:d|ä?nd)\.(?: v\.)?", "zu Händen"),
        (r"(?<!\w)i\. ?A\. (?=[A-ZÄÖÜ])", "im Auftrag "),
        (r"(?<!\w)i\. ?V\. (?=[A-ZÄÖÜ][a-zäöüß])", "in Vertretung "),
        (r"(?<!\w)HZ (?=\d)", "Halbzeit "),
        (r"(?<!\w)Halbzeit (\d{1,2}):(\d{1,2})(?![\d:])", r"Halbzeit \1 zu \2"),
        (r"(?<!\w)([Mm]it \d+) (?:Pkt\.?|Punkte)(?!\w)", r"\1 Punkten"),
        (r"(?<=\d )(?<!\d\. )Mannsch\.", "Mannschaften"),
        (r"(?<!\w)(Menü|Gericht|Tisch) 1 (?=\d)", r"\1 eins "),
        (r"(?<!\w)um 1(?= (?:oder|od\.)|\?|,(?!\d))", "um eins"),
        (r"(?<!\w)(um|gegen|ab|bis|oder|so) 1/2 (?=\d{1,2}(?![\d./,:]\d|\d))", r"\1 halb "),
        (r"(?<!\w)(um|gegen|ab|bis|oder|so) 3/4 (?=\d{1,2}(?![\d./,:]\d|\d))", r"\1 drei viertel "),
        (r"(?<=\d )St\.(?= [a-zäöü])", "Stück"),
        # "Müller u. Sohn", "8-12 u. 14-18 Uhr", but not "u. a." or the name "u. A. Meier".
        (r"(?<=[\w.,)%€] )u\. (?=[\w(](?!\.)|\d)", "und "),
        (r"(?<!\w)od\. (?=\w)", "oder "),
        (r"(?<=\d )o\. (?=\d)|(?<=[a-zäöüß] )o\. (?=[a-zäöüß]{3})", "oder "),
        (r"(?<!\w)inn\. (?=\d)", "innerhalb von "),
        (r"(?<!\w)gem\. (?=§|Art\.|Abs\.|Artikel|Paragraf)", "gemäß "),
        (r"(?<!\w)([Ll])t\. (?=§)", r"\1aut "),
        (r"(?<!\w)zw (?=\d{1,2} ?(?:und|u\.|-) ?\d)", "zwischen "),
        (r"(?<![\w.])(?<!\d )[Mm]in\. (?=\d)", "mindestens "),
        (r"(?<!\w)(?<![A-Z]\w{2} )max (?=\d+(?:[.,]\d+)? ?[A-Za-zäöüß€%°])", "maximal "),
        (r"(?<!\w)(bis |[Ss]o )?spät\. (?=\d|am |bis |um )", r"\1spätestens "),
        (r"(?<!\w)höchst\. (?=\d)", "höchstens "),
        (r"(?<![\w.] )(?<![a-zäöüß] )(?<!\w)R\. ?(?=\d{1,4}(?!\w))|(?<=(?:in|im) )R\. ?(?=\d)", "Raum "),
        (r"(?<!\w)Tel\.(?=[Nn]ummer)", "Telefon"),
        (r"(?<!\w)z\. (?=\d{1,2}\.)", "zum "),
        # "v. 3.2.25" is a date, "Teil 2 v. 3" and "3. v. links" are none.
        (
            (
                r"(?<![\w.])v\. ?(?=(?:0?[1-9]|[12]\d|3[01])\. ?(?:[-–] ?\d|(?:0?[1-9]|1[0-2])\.|Jan|Feb|März|Mrz"
                r"|Apr|Mai|Ju[nl]|Aug|Sep|Okt|Nov|Dez))"
            ),
            "vom ",
        ),
        (
            (
                r"(?<![\w.])v\. (?=\d|(?:oben|unten|links|rechts|hinten|vorne?|hier|mir|dir|uns|euch|der|dem|den"
                r"|einem|einer)(?!\w))"
            ),
            "von ",
        ),
        (r"(?<=[a-zäöüß] )v\. (?=[A-ZÄÖÜ][a-zäöüß]{2})(?!Chr)", "von "),
        (r"(?<!\w)geb\. (?=(?:am|in|im) )", "geboren "),
        (r"(?<!\w)geb\. (?=\d{1,2}\. ?(?:\d|[A-Z]))", "geboren am "),
        (r"(?<!\w)geb\. (?=\d{4}(?!\d))", "geboren "),
        (r"(?<!\w)gest\. (?=(?:am|in|im) )", "gestorben "),
        (r"(?<!\w)gest\. (?=\d{1,2}\. ?(?:\d|[A-Z]))", "gestorben am "),
        (r"(?<!\w)gest\. (?=\d{4}(?!\d))", "gestorben "),
        (
            r"(?<![\w.,:/-])(\d{1,2}) (?=(?:Jan|Feb|Mrz|Mär|Apr|Jun|Jul|Aug|Sept?|Okt|Nov|Dez)\. (?:19|20)\d\d(?!\d))",
            r"\1. ",
        ),
        (r"(?<!\w)Pl\. (?=(?:der|des|am) )", "Platz "),
        (r"(?<!\w)Dipl\.-(?=Ing|Kfm|Kff|Psych|Päd|Biol|Phys|Inf|Bibl)", "Diplom-"),
        (r"(?<!\w)Diplom-Ing\.", "Diplom-Ingenieur"),
        (r"(?<!\w)Diplom-Kfm\.", "Diplom-Kaufmann"),
        (r"(?<!\w)Std\.-", "Stunden-"),
        (
            (
                r"(?<!\w)(?:li|re)(?:\.(?=,| *$|\))|\.?(?= (?:oben|unten|hinten|vorne?|abbiegen)(?!\w))"
                r"|\.(?= (?:und|oder)(?!\w)))"
            ),
            None,
        ),
        (r"(?<!\w)Ki\. ?(?=\d)", "Kinder "),
        (r"(?<=\d )Pkt\.?(?!\w)", "Punkte"),
        (r"(?<!\w)1 (?:Tbl|Tabl|Tabl?ette)\.?(?!\w)", "eine Tablette"),
        (r"(?<=\d )(?<!/\d )(?:Tbl|Tabl)\.?(?!\w)", "Tabletten"),
        (r"((?:(?<!\w)(?!EUR|CHF|USD|Euro)[A-ZÄÖÜ]\w+|\w{3}straße|\w{3}str\.) )1(?=, )", r"\1eins"),
        (
            (
                r"(?<!\w)((?:von|ab|mit|vor|seit|in|zwischen) \d{1,2}(?: ?(?:-|–|bis"
                r"|und) ?\d{1,2})?)(?<! 1) J\.(?! [A-ZÄÖÜ]| *$)"
            ),
            r"\1 Jahren",
        ),
        (
            r"(?<!\w)((?:von|ab|mit|vor|seit|in|zwischen) \d{1,2}(?: ?(?:-|–|bis|und) ?\d{1,2})?)(?<! 1) J\.",
            r"\1 Jahren.",
        ),
        (r"(?<!\w)1 (?:Kps|Kaps)\.?(?!\w)", "eine Kapsel"),
        (r"(?<=\d )(?:Kps|Kaps)\.?(?!\w)", "Kapseln"),
        (r"(?<=\d )(?:Pckg|Pkg|Packg)\.?(?!\w)", "Packungen"),
        (r"(?<=\d )Bd\. (?=[A-ZÄÖÜ][a-zäöüß])", "Bund "),
        (r"(?<=\d )(?:St|Stck)\.(?= *$|,)", "Stück"),
        (r"(?<=\d )Tg\.(?= [A-ZÄÖÜ])", "Tage"),
        (r"(?<=\d\d )J\.? alt(?!\w)|(?<=\d )J\.? alt(?!\w)", "Jahre alt"),
        # "10 Std./Wo.", "2x/Woche"
        (r"(?<=\d )(Std|Min|Tg)\./(?=[A-Z])", r"\1/"),
        (r"/Wo\.?(?!\w)", "/Woche"),
        (r"(?<=\d)[xX×]/(?=(?:Tag|Woche|Monat|Jahr)(?!\w))", "x pro "),
        (r"€ ?/ ?(?=(?!100 )\d{1,3} ?(?:[Mm]in|Std|k?g|ml|l|St|Pers|Tage?)(?!\w))", "€ für "),
        (r"(?<!\w)([Øø⌀]) (?=[a-zäöü])", "Durchmesser "),
        (r"(?<!\w)ø ?(?=\d)", "Durchmesser "),
        (r"(?<!\w)([Üü]) ?(?=[2-7]0(?!\d))", r"\1 "),
        (r"(?<!\w)Kd\.?-?Nr\.?(?!\w)", "Kundennummer"),
        (r"(?<!\w)(?:Rg|Rng|Rechn|RE|Re)\.?-?Nr\.?(?!\w)", "Rechnungsnummer"),
        (r"(?<!\w)Vers\.?-Nr\.?(?!\w)", "Versicherungsnummer"),
        (r"(?<!\w)Pers\.?-Nr\.?(?!\w)", "Personalnummer"),
        (r"(?<!\w)Auftr\.?-Nr\.?(?!\w)", "Auftragsnummer"),
        (r"(?<!\w)Tel\.?-?[Nn]r\.?(?!\w)", "Telefonnummer"),
        # Letters in place of the words that everybody says.
        (r"(?<!\w)(\d+)-?(?:ZKB|Zi\.?KB)(?!\w)", r"\1 Zimmer, Küche, Bad"),
        (r"(?<=\d )ZKB(?!\w)", "Zimmer, Küche, Bad"),
        (r"(?<!\w)(Kaution:? \d(?:,\d)?) ?MM(?!\w)", r"\1 Monatsmieten"),
        (r"(?<=\d )MM(?= Kaution)", "Monatsmieten"),
        (r"(?<!\w)VB (?=\d{2,3}(?!\d|[.,]\d{3})|\d{1,3}\.\d{3}(?!\d)|\d[\d.]* ?(?:€|Euro))", "Verhandlungsbasis "),
        (r"(?<=€ )VB(?!\w)|(?<=Euro )VB(?!\w)|(?<=\d0 )VB(?=[,.]| *$)", "Verhandlungsbasis"),
        (r"(?<!\w)FP:? (?=\d[\d.]* ?(?:€|Euro))", "Festpreis "),
        (r"(?<!\w)MBW(?!\w)", "Mindestbestellwert"),
        (r"(?<!\w)DHH(?!\w)", "Doppelhaushälfte"),
        (r"(?<!\w)NP:? (?=\d{2,}(?:[.,]\d+)? ?(?:€|Euro|,|$))", "Neupreis "),
        (r"(?<!\w)VVK:? (?=\d)", "Vorverkauf "),
        (r"(?<=€, )AK (?=\d)", "Abendkasse "),
        (r"(?<!\w)(?:AK|Abendk\.):? (?=\d+(?:,\d\d)? ?(?:€|Euro))", "Abendkasse "),
        # A decade as in English: "casino 1920s".
        (r"(?<![\w.,:/$€-])((?:1[5-9]|20)\d0)['’]?s(?![\w'’])", r"\1er"),
        (r"(?<!\w)([Dd]en|[Dd]ie|[Dd]er) ([2-9]0)s(?![\w'’])", r"\1 \2er"),
        # English groups of thousands before a noun: "50,000 Münzen".
        (
            (
                r"(?<![\w.,])([1-9]\d{0,2}),(000)(?= [A-ZÄÖÜ][a-zäöüß]{2})(?! (?:\w*(?:meter|gramm|liter|watt|volt"
                r"|hertz)|Tonne|Prozent|Euro|Grad|Sekunde|Minute|Stunde|Ampere|Bar|Dollar|Franken|Punkte|Volt|Liter"
                r"|Meter|Gramm|Zoll|Promille))"
            ),
            r"\1.\2",
        ),
        (r"(?<!\w)([BHTL])[x×]([BHTL])[x×]([BHTL])(?!\w)", None),
        (r"(?<!\w)([BHTL])[x×]([BHTL])(?!\w)", None),
        (r"(?:(?<=, )|(?<=^))([BHT]) ?(?=\d+(?:,\d+)? ?(?:cm|mm|m)(?!\w))", None),
        (r"(?<!\w)W ?(\d\d) ?[/ ] ?L ?(\d\d)(?!\d)", None),
    )
]
SIDES = {"B": "Breite", "H": "Höhe", "T": "Tiefe", "L": "Länge"}
FLAT = re.compile(
    r"(?i)(?<!\w)(?:\w*zimmer|zi\.?|whg\.?|\w*wohnung|qm|m²|nk|miete|balkon|kaution|warm|kalt|zkb|etage)(?!\w)"
)
FLAT_WORDS = [
    (re.compile(what), by)
    for what, by in (
        (r"(?<!\w)KM:? (?=\d{3}|\d\.\d{3})", "Kaltmiete "),
        (r"(?<!\w)WM:? (?=\d{3}|\d\.\d{3})", "Warmmiete "),
        (r"(?<=[\d€] )NK(?!\w)|(?<!\w)NK(?= ?:? ?(?:ca\. ?)?\d)", "Nebenkosten"),
        (r"(?<!\w)HK(?!\w)", "Heizkosten"),
        (r"(?<=\d )VG(?!\w)", "Vollgeschosse"),
        (r"(?<![\w.] )(?<!\w)EG(?= *$|,|\))", "Erdgeschoss"),
    )
]
GROUND = re.compile(r"(?<!\w)([Ii]m|[Ii]ns|[Vv]om|[Zz]um) (EG|OG|UG|DG)(?![\w-])")
FLOORS = {"EG": "Erdgeschoss", "OG": "Obergeschoss", "UG": "Untergeschoss", "DG": "Dachgeschoss", "HG": "Hochparterre"}
CHURCH = re.compile(
    r"(?<!\w)([Ee]v|[Kk]ath)\. (?=[A-ZÄÖÜ]?[\w-]*?(?P<noun>[Kk]irche|[Gg]emeinde|[Kk]ita|[Jj]ugend|[Pp]farrei"
    r"|[Ss]chule|[Ee]he|[Aa]kademie|[Kk]indergarten|[Pp]farrer|[Gg]ottesdienst|[Ff]riedhof|[Kk]irchenchor"
    r"|[Kk]irchentag|[Pp]farramt|[Kk]rankenhaus|[Gg]emeindehaus|[Gg]emeindezentrum|[Pp]farrhaus|[Gg]ymnasium)(?!\w))"
)
# Nouns after an ordinal, with their gender. Short ones are always opened, long ones only where no word bends them.
NOUNS = {
    "OG": ("Obergeschoss", "n"),
    "UG": ("Untergeschoss", "n"),
    "DG": ("Dachgeschoss", "n"),
    "Etg.": ("Etage", "f"),
    "Hj.": ("Halbjahr", "n"),
    "Jg.": ("Jahrgang", "m"),
    "Lj.": ("Lehrjahr", "n"),
    "Std.": ("Stunde", "f"),
    "Wo.": ("Woche", "f"),
    "Mannsch.": ("Mannschaft", "f"),
    "Mannschaft": ("Mannschaft", "f"),
    "Geb.": ("Geburtstag", "m"),
    "Impf.": ("Impfung", "f"),
    "Kl.": ("Klasse", "f"),
    "Pl.": ("Platz", "m"),
    "Aufl.": ("Auflage", "f"),
    "Bd.": ("Band", "m"),
    "HZ": ("Halbzeit", "f"),
    "BL": ("Bundesliga", "f"),
    "WK": ("Weltkrieg", "m"),
}
LONG = {"m": "Stock|Termin|Gang|Eingang|Hof|Versuch|Teil|Tag|Monat|Platz|Akt|Gang|Durchgang|Lauf|Spieltag|Advent"}
LONG["f"] = "Etage|Dosis|Impfung|Stunde|Woche|Klasse|Runde|Halbzeit|Mahnung|Reihe|Rate|Schicht|Tür|Auflage"
LONG["n"] = (
    "Obergeschoss|Untergeschoss|Dachgeschoss|Stockwerk|Halbjahr|Kind|Spiel|Semester|Gehalt|Quartal|Lehrjahr"
    "|Drittel|Viertel"
)
GENDERS = {noun: gender for gender, nouns in LONG.items() for noun in nouns.split("|")}
ORDINAL = re.compile(
    rf"(?<![\w.,:/–-])([1-9]\d?)\. ?(?:(?P<short>{'|'.join(map(re.escape, NOUNS))})(?!\w)"
    rf"|(?P<day>{DAY})(?![\w-])\.?(?= im |, | *$| [A-ZÄÖÜ])|(?P<long>{'|'.join(GENDERS)})(?![\w-]))"
)
ENDINGS = [
    (
        r"(?i:im|am|vom|zum|beim|dem|den|des|einem|einen|jeden|jedem|diese[nm]|nächste[nm]|letzte[nm]|alle)",
        "en",
        "en",
        "en",
    ),
    (r"(?i:zur|einer|dieser|jeder)", "", "en", ""),
    (r"(?i:der)", "e", "en", ""),
    (r"(?i:die|das|ins|diese|jede|dieses)", "e", "e", "e"),
    (r"(?i:ab|mit|nach|seit|von|in|bei|aus)", "em", "er", "em"),
    (r"(?i:für|ohne|gegen|durch|bis)", "en", "e", "es"),
]
STARTS = re.compile(r"(?:^|[,;:(+/|–•]|\n) ?$")

CLOCK = r"(?:[01]?\d|2[0-4])[.:][0-5]\d"
HOUR = r"(?:[01]?\d|2[0-4])(?:[.:][0-5]\d)?"
NO_CLOCK = (
    r"(?!(?<=\.0[1-9])\.|(?<=\.1[0-2])\.|\d|[.,:/]\d|\.[^\W\d]| ?[-–] ?\d| ?(?:%|€|\$|°|Euro|Prozent|Grad"
    r"|[ckmd]?m[²³]?|k?g|[mc]?l|[kMG]?W|[MGT]B|[MG]Hz|kWh|[Mm]io|[Mm]rd|Mill|Meter|Liter|Punkte|Kilo\w*|mal|Uhr|h"
    r"|Zoll|Sek|Min|Std|Stunden|Jahre|und \d+[.,]\d)(?!\w))"
)
NAMED_DAY = rf"(?:{'|'.join(DAYS.values())}|{DAY})"
AT = (
    r"(?:Einlass|Treff|Treffen|Treffpunkt|Abfahrt|Ankunft|Abflug|Landung|Anpfiff|Anstoß|Uhrzeit|Einlaß|Dienstbeginn"
    r"|Silvester|[Hh]eute|[Mm]orgen|[Gg]estern|[Üü]bermorgen|[Ff]rüh|[Aa]bends?|[Mm]ittags?|[Nn]achmittags?"
    r"|[Vv]ormittags?|[Mm]orgens|[Nn]achts?|[Ee]rst|[Ss]chon|geht'?s|Bus|Zug|S-Bahn|Fähre)"
)
# After these "20.10" may be a day.
OR_DAY = rf"(?:{NAMED_DAY}|Beginn|Start|Aufbau|Abbau|Schluss|Ende|Abholung|Termin)"
# "Treff 14.45", "erst um 16.30", "Fr 20.15": decimals have a comma here, so the full stop is one of a time.
AT_TIME = re.compile(
    rf"(?<!\w)((?:{AT}|{OR_DAY}(?!,?:? \d\d?\.(?:0[1-9]|1[0-2])))(?:,|:)? (?:(?:um|ab|gegen|bis"
    rf"|so) )?)({CLOCK}){NO_CLOCK}"
)
# Two buses in a row, or a time that ends the line.
NEXT_TIME = re.compile(rf"(?<![\d:])(\d\d?:\d\d(?: Uhr)?(?:,| oder| und| bzw\.) )({CLOCK}){NO_CLOCK}")
PAIR_TIME = re.compile(rf"(?<![\w.,:/§-])({CLOCK})(?= (?:und|oder|u\.|od\.) \d\d?(?:[.:]\d\d)? ?Uhr)")
AFTER_DATE = re.compile(rf"((?:{MONTH}|\d\.(?:0?[1-9]|1[0-2])\.), )({CLOCK}){NO_CLOCK}")
LOOSE_TIME = re.compile(
    r"(?<![\w.,:/§-])((?:[6-9]|1\d|2[0-3])\.[0-5][05])(?=\?|!| (?:da|dort|zuhause|daheim|los|fertig|Feierabend"
    r"|Schluss)(?!\w))"
)
LEAVES = re.compile(rf"(?<![\w.,:/-])({CLOCK})(?= (?:ab|an|los)(?: *$|[,;.!)]| (?:[A-ZÄÖÜ]|in|nach|von)))")
ARRIVES = re.compile(rf"(?<!\w)((?:ab|an|bis|nach|vor|gegen|um|von) )({CLOCK}){NO_CLOCK}")
# "9.30-11 Uhr", "18-19.30": times end in a five or a zero.
FIVES = r"\.[0-5][05]"
SPAN = re.compile(
    rf"(?<![\w.,:/§-])(?<![§] )((?:[01]?\d|2[0-4])(?:{FIVES}|:[0-5]\d)?)( ?[-–] ?| bis )((?:[01]?\d"
    rf"|2[0-4])(?:{FIVES}|:[0-5]\d)?)(?P<hour> ?(?:Uhr|h)(?!\w))?(?(hour)|{NO_CLOCK})"
)
SECTION = re.compile(
    r"(?i)(?:§|(?<!\w)(?:kap(?:itel|\.)|abschnitt|version|ziffer|punkt|abb\.?|abbildung|tabelle|tab\.|nr\.?|nummer"
    r"|vers\w*|note|artikel|art\.|bild|aufgabe|übung|zimmer|raum|psalm|seite)) ?$"
)
# "h" is an hour of the clock after these: "Mo-Fr 9-20h", "ab 21h", "5.3., 19 h".
HOURS = re.compile(
    r"(?<![\w.,:/-])(\d\d?(?::[0-5]\d)?(?: ?[-–] ?\d\d?(?::[0-5]\d)?| (?:und|bis"
    r"|u\.) \d\d?)?) ?h(?![\w/])(?! ?\d)(?! (?:\w*[Dd]ienst|\w*[Ss]chicht|[Ss]ervice|Akku|Flug|Fahrt|lang|später|vor"
    r"|nach|am Tag|pro|täglich|Laufzeit))"
)
CLOCK_BEFORE = re.compile(
    rf"(?:(?<!\w)(?:um|ab|gegen|von|{NAMED_DAY}\.?|[Hh]eute|[Mm]orgen|geöffnet|offen|Öffnungszeiten)[:,]? ?|\d\.,? )$"
)
UNITS = (
    r"(?:%|°|[mckdµ]?m[²³]?(?!\w)|k?g(?!\w)|[mcd]?l(?!\w)|k?Wh?(?!\w)|[MGTk]B(?!\w)|[MG]?Hz|V(?!\w)|A(?!\w)|x(?!\w)"
    r"|h(?!\w)|s(?!\w)|Uhr|Mio|Mrd|Mill|Prozent|Promille|Punkt|Meter|Zentimeter|Millimeter|Liter|Gramm|Kilo|Tonnen"
    r"|Grad|mal(?!\w)|Zoll|Sek|Min|Std|Stunden|Jahre|Dioptrien|PS|TL|EL|Tassen|€|\$|Euro|Dollar|Franken"
    r"|[A-Z]{3}(?!\w)|DM(?!\w)|Mark(?!\w)|Kronen|Pfund|Fr\.|ct|Cent)"
)
AMOUNT = r"\d{1,3}(?:\.\d{3})*,\d\d"
PAID = (
    r"(?:[Kk]oste[nt]\w*|[Pp]reis|[Ee]intritt|[Zz]ahl(?:e|en|t|st)|[Bb]ezahl(?:e|en|t)|krieg(?:e|st|t)|bekomm(?:e|st"
    r"|t)|schulde(?:n|st|t)?|[Bb]etrag|[Rr]echnung(?: über)?|\w*[Ll]ohn|[Tt]rinkgeld|[Vv]ersand|[Pp]orto|[Pp]fand"
    r"|[Ss]umme|[Gg]esamtsumme|[Nn]etto|[Bb]rutto|[Ee]rmäßigt|[Vv]orverkauf|[Aa]bendkasse|Verhandlungsbasis|Neupreis"
    r"|[Mm]iete|[Gg]ebühr|[Bb]eitrag|[Ss]pende|Erwachsene|Kinder|[Ff]ür|Karten zu|Tickets zu|zuzüglich|zzgl\.?"
    r"|Euro plus|[Ss]tatt|[Ee]inkauf)"
)
AFTER_AMOUNT = (
    rf"(?!\d|[.,:/-]\d| ?{UNITS})(?= *$|[,;.!?)]| (?:/|\+|von|vom|im|in|inkl|inklusive|statt|pro|bei|und|oder"
    r"|für|zurück|extra|bar|je|bis|plus|an|am|noch|weil|wegen|wg|kosten|zzgl|zuzüglich|abzugeben|gekostet|bezahlt"
    r"|ist|mehr|weniger|die|das|mit|auf|Versand|Porto|Eintritt)(?!\w))"
)
PRICE = re.compile(
    rf"((?:(?<=€)|(?<=€ ))\+ ?|(?<!\w){PAID}:? (?:(?:nur|noch|je|ca\.|circa|jetzt|insgesamt|mir|dir|dafür|von"
    rf"|über) ){{0,3}})({AMOUNT}){AFTER_AMOUNT}"
)
PRICE_PER = re.compile(
    r"(?<![€$] )(?<![A-Z]{3} )(?<![\w.,€$])(\d{1,3},\d\d)(?=/(?:Monat|Mon|Std|Stunde|Tag|Nacht|Person|Pers|kWh|m²|qm"
    r"|kg|Stück|Stk|Woche|Jahr|Liter|l)(?!\w)| (?:pro (?:Person|Stück|Stunde|Monat|Tag|Nacht)|zusammen)(?!\w))"
)
PRICE_STATT = re.compile(rf"(?<![\w.,])({AMOUNT})(?= statt {AMOUNT} ?(?:€|Euro))")
GOODS = re.compile(
    r"(?i)(?<!\w)\w*(?:kaffee|kuchen|cola|bier|wein|wasser|limo|limonade|pommes|wurst|brot|brötchen|eis|pizza|döner"
    r"|salat|suppe|schnitzel|tee|saft|schorle|erwachsene|kinder|eintritt|ticket|karte|waffeln?|burger|brezel|käse"
    r"|eier|milch|butter|nudeln|cappuccino|espresso|torte|croissant|steak|frühstück|menü|hähnchen|-pack|mittagstisch"
    r"|tagesgericht|buffet)(?:[ ,][^\n]{0,25})?,? (?=\d{1,3},\d\d(?!\d))"
)
LISTED = re.compile(
    rf"(?<![\w.,])({AMOUNT})(?=[,;](?!\d)| */| *$| (?:zzgl|inkl|zuz|und |\+)| \w*[A-ZÄÖÜ])(?! ?{UNITS})"
)

HALVES = {
    "Std": ("Stunde", "Stunden", "f"),
    "Stunde": ("Stunde", "Stunden", "f"),
    "h": ("Stunde", "Stunden", "f"),
    "Tbl": ("Tablette", "Tabletten", "f"),
    "Tabl": ("Tablette", "Tabletten", "f"),
    "Tablette": ("Tablette", "Tabletten", "f"),
    "Tasse": ("Tasse", "Tassen", "f"),
    "Pckg": ("Packung", "Packungen", "f"),
    "Fl": ("Flasche", "Flaschen", "f"),
    "l": ("Liter", "Liter", "m"),
    "Liter": ("Liter", "Liter", "m"),
    "TL": ("Teelöffel", "Teelöffel", "m"),
    "EL": ("Esslöffel", "Esslöffel", "m"),
    "Tag": ("Tag", "Tage", "m"),
    "kg": ("Kilogramm", "Kilogramm", "n"),
    "Kilo": ("Kilo", "Kilo", "n"),
    "Pfd": ("Pfund", "Pfund", "n"),
    "Pck": ("Päckchen", "Päckchen", "n"),
    "Jahr": ("Jahr", "Jahre", "n"),
    "Hähnchen": ("Hähnchen", "Hähnchen", "n"),
    "Brot": ("Brot", "Brote", "n"),
}
HALF_NOUN = re.compile(
    rf"(?<![\w./,-])(?P<whole>\d{{1,2}} ?)?(?P<part>1/2|1/4|3/4|1/8|3/8|½|¼"
    rf"|¾) ?(?P<noun>{'|'.join(sorted(HALVES, key=len, reverse=True))})(?!\w)(?P<stop>\.?)"
)
HALF_MORE = re.compile(r"(?<![\w./,:-])(\d{1,2})(?: 1/2| ?½)(?![\w/]|[.,]\d)(?! ?(?:Zoll|\"))")
DOSE = re.compile(r"(?<![\w.,/-])(\d) ?[x×] ?([1-3])(?= (?:tägl|täglich|tgl|am Tag|Tabl|Tbl|Kapsel)(?!\w))")
ACCOUNT = re.compile(
    r"(?<!\w)((?:BLZ|Konto(?:-?Nr\.?|nummer)?|Notdienst|Feuerwehr|Polizei|Rettung|Bereitschaftsdienst):? )(\d{5,10}"
    r"|11[026])(?![\w/-]|[.,]\d| \d)"
)
OFTEN = re.compile(r"(?<![\w.,/-])(\d)(?: ?[-–] ?| bis )(\d) ?[xX×](?= [^\W\d_]|/)")
METER = re.compile(r"(?<![\w.,/-])(0\d{2,6}) ?(m³|kWh)(?!\w)")
PLAN = re.compile(r"(?<![\w.,:/-])\d(?:-\d){2,3}(?![\w:/-]|[.,]\d)")
SLASH_PHONE = re.compile(r"(?<![\w./-])(0\d{2,4})(?: ?/ ?|-)(\d{4,9})(?![\w/]|[.,]\d| ?(?:Uhr|h)(?!\w))")
SPACED_PHONE = re.compile(r"(?<![\w./-])(0\d{2,4}) [-–/] (?=\d{2,}(?: \d{2,}){1,4}(?!\d))")
PAGE_OF = re.compile(r"(?<!\w)(Seite|Blatt|Teil|Folge) (\d{1,2})/(\d{1,2})(?![\w/]|[.,]\d)")
MONTH_YEAR = re.compile(
    r"(?<!\w)((?:Stand|seit|ab|bis|EZ|HU|TÜV|MHD|Baujahr|Bj\.|Erstzulassung|Ausgabe|haltbar bis"
    r"|gültig bis)(?: neu)?:? (?:bis )?)(0?[1-9]|1[0-2])/(\d\d)(?![\w/%]|[.,]\d)"
)
SHORT_MONTH = "|".join(sorted(MONTHS, key=len, reverse=True))
MONTH_PAIR = re.compile(
    rf"(?<![\w.-])({MONTH}|{SHORT_MONTH})\.?( ?[-–/] ?)({MONTH}|{SHORT_MONTH})(?!\w)\.?(?! ?\d\d?(?!\d))"
)
MONTH_SPAN = re.compile(rf"(?<!\w)((?:{MONTH}) (?:20)?[0-3]\d) ?[-–] ?(?=(?:{MONTH}) (?:20)?[0-3]\d(?!\d))")
DATE_SPAN = re.compile(
    r"(?:(?<!\w)(vom|Vom|von|Von) )?(?<![\w.,/-])(0?[1-9]|[12]\d|3[01])\.(0?[1-9]|1[0-2])\.?[-–](0?[1-9]|[12]\d"
    r"|3[01])\.(0?[1-9]|1[0-2])\.((?:20)\d\d)?(?![\w-]|[.,]\d)"
)
# "vom 3.2.25": no version stands after these words.
# "8. Jan. Neue Termine": a day that opens a sentence.
FIRST_DAY = re.compile(
    r"(?m)(?:^|(?<=[a-z]\. ))(\d{1,2})\. (Jan|Feb|Mrz|Apr|Jun|Jul|Aug|Sept?|Okt|Nov|Dez)\. (?=[A-ZÄÖÜ])"
)
DATED = re.compile(
    r"(?<!\w)((?:[Vv]om|[Aa]m|[Zz]um|[Dd]en|Stand:?|Datum:?) )(0?[1-9]|[12]\d|3[01])\.([1-9]|1[0-2])\.(\d\d)(?![\w%]"
    r"|[.,:/-]\w)"
)
# "in 1:58:12", "10 km in 52:30": how long somebody ran.
RAN = re.compile(
    r"(?<!\w)([Ii]n|Zeit:?|Zeit von) (?:(\d{1,2}):)?([0-5]?\d):([0-5]\d)(?![\d:]|[.,]\d| ?(?:Uhr|h|[Mm]in|Std)(?!\w))"
)
RUN = re.compile(r"(?i)\d ?km(?!\w)|marathon|gelaufen|lauf(?!end)|gerannt|geschwommen|\d ?m (?!²)|kilometer|geradelt")
MINUTE = re.compile(
    r"(?<!\w)((?:in|ab|seit|bis zu) der|[Zz]ur) (\d{1,3})(?:\. ?(?=[Mm]in)| )[Mm]in(?:ute)?(?!\w)(?:\.(?=[,;)]"
    r"| [a-zäöü]))?"
)
BIRTHDAY = re.compile(
    r"(?<!\w)([Zz]um|[Ii]hrem|[Ss]einem|[Mm]einem) (3[2-9]|[4-9]\d|100)\.(?=(?P<end> *$)|[,!?)]| (?:von|am|an|und"
    r"|in)(?!\w))"
)
ONE_CODE = re.compile(r"(?<![\w.,:/-])1 (?=([A-Z]{3,5})(?!\w))")

PERSON = re.compile(
    r"(?<![\w.–-])(?<![–-] )(?P<title>Hr\.?|Fr\.) ?(?=(?:Dr|Prof|Dipl|Pfr|von(?! \d)|van|de)(?!\w)"
    r"|(?P<name>[A-ZÄÖÜ][a-zäöüß]+)(?P<after>.?))"
)
DAY_SEEN = re.compile(r"(?<!\w)(?:Mo|Di|Mi|Do|Sa|So)(?:\.(?!\w)|[ -–/](?:Mo|Di|Mi|Do|Fr|Sa|So)(?!\w))")
AFTER_FRIDAY = (
    r"(?:Abend|Nachmittag|Vormittag|Mittag|Morgen|Nacht|Früh|Uhr|Ruhetag|Feiertag|Januar|Februar|März|April|Mai|Juni"
    r"|Juli|August|September|Oktober|November|Dezember|Jan|Feb|Mär|Mrz|Apr|Jun|Jul|Aug|Sep|Sept|Okt|Nov|Dez)"
)
DAY_LIST = re.compile(rf"(?<![\w.–-])({DAY}\.?(?:(?:, ?| ?[/+&] ?| (?:und|oder) ){DAY}(?!\w)\.?)+)(?![\w–-]| [–-])")
DAY_TO_DAY = re.compile(rf"(?<![\w.–-])({DAY})\.? bis ({DAY})(?![\w-])\.?(?=[,:;)]? )")
DAY_ALONE = [
    re.compile(what, re.MULTILINE)
    for what in (
        r"(?<![\w.–-])(?<![–-] )(?P<day>Mo|Di|Mi|Do|Fr|Sa)\.?(?= (?:geschlossen|Ruhetag|frei|zu)(?: *$|[,.;!]))",
        r"(?<![\w.–-])(?<![–-] )(?P<day>So)\.?(?= (?:geschlossen|Ruhetag)(?!\w)| (?:und|\+|&) (?:Feiertag|Ftg))",
        r"(?<=[a-zäöüß] )(?P<day>Mo|Di|Mi|Do|Fr|Sa)(?= (?:auch|wieder|dann|Zeit|frei|nicht|mit)(?!\w))",
        (
            rf"(?<![\w.–-])(?<![–-] )(?P<day>Mo|Di|Mi|Do|Sa|So)\.?(?=:? {CLOCK}{NO_CLOCK})(?!\.? \d\d?\.(?:0[1-9]"
            rf"|1[0-2]))"
        ),
        r"(?<=\d: )(?P<day>Mo|Di|Mi|Do|Fr|Sa)(?= frei)",
        rf"(?:^|(?<=[,;] ))(?P<day>{DAY})\.?(?=:? {CLOCK}{NO_CLOCK})",
        rf"^(?P<day>{DAY})\.?(?=: )",
        r"^(?P<day>Mo|Di|Mi|Do|Fr|Sa)\.?(?= (?:nur|kein|erst)(?!\w))",
        r"(?<![\w.–-])(?<![–-] )(?P<day>Mo|Di|Mi|Do|Fr|Sa|So)\.?(?= nach (?:Absprache|Vereinbarung))",
        # A full stop inside of the sentence: "kriegst Fr. zurück", but "50 Fr. zurück" are francs.
        r"(?<=[a-zäöüß,] )(?P<day>Mo|Di|Mi|Do|Fr|Sa)\.(?= [a-zäöü]{2})",
        rf"(?<![\w.–-])(?<![–-] )(?P<day>{DAY})\.?(?=:? {HOUR} ?[-–] ?{HOUR}(?: ?Uhr| ?h(?!\w)|[,;]| *$))",
        rf"(?<![\w.–-])(?<![–-] )(?P<day>{DAY})\.?(?=:? {CLOCK} ?[-–] ?{CLOCK}{NO_CLOCK})",
        r"(?<!\w)(?:nächste|letzte|vorige|kommende)[nrs] (?P<day>Mo|Di|Mi|Do|Fr|Sa|So)\.(?= )",
        rf"(?<!\w)(?:[Aa]m|[Jj]eden|[Bb]is|[Aa]b) (?P<day>{DAY})\.(?= \d)",
    )
]
WEEK = re.compile(
    r"(?i:(?<!\w)(?:nächste|diese|letzte|jede|kommende|vorige|halbe|ganze|pro|die|eine|der|einer|dieser"
    r"|nächster) )Wo(?:\.|(?!\w))"
)
UNIT_STOP = re.compile(r"(?<=\d )(Tg|Wo|Mon|Std|Min|Sek|J|Pers|Stk)\.(?= (?P<next>[\d(]|\w+))")


class Everyday:
    def __init__(self, language) -> None:  # noqa: ANN001
        self.language = language
        self.begins = frozenset(language.everyday.get("ends", {}).get("before", ()))

    def say(self, number: int) -> str:
        return self.language.say(self.language.first, number) or str(number)

    def nth(self, number: int) -> str:
        """The ordinal without its ending: "dritt"."""
        return self.language.say("%spellout-ordinal", number).removesuffix("e")

    def open(self, text: str) -> str:
        """The text with short forms opened, and with times and prices written so that nothing else fits."""
        said = self._open(text)
        return said[0].upper() + said[1:] if text[:1].isdigit() and said[0].islower() else said

    def _open(self, text: str) -> str:
        # "8:15 am Schulhof" is no English morning.
        text = re.sub(r"(?<![\d:])(\d\d?:[0-5]\d) (?=am (?:\d|[A-ZÄÖÜa-zäöü]))", r"\1 Uhr ", text)
        text = self._words(text)
        text = MONTH_PAIR.sub(self._months, self._days(text))
        if not re.search(r"\d|½|¼|¾", text):
            return text
        text = ORDINAL.sub(self._ordinal, text)
        return self._numbers(self._prices(self._times(self._dates(text))))

    # Words.

    def _words(self, text: str) -> str:
        text = PERSON.sub(self._person, text)
        text = SHORT.sub(self._short, text)
        text = BEFORE_NUMBER.sub(lambda m: f"{NUMBERED[m[1]]} ", text)
        for what, by in PLAIN:
            text = what.sub(self._letters if by is None else by, text)
        text = CHURCH.sub(self._church, text)
        text = WEEK.sub(lambda m: re.sub(r"Wo\.?$", "Woche", m[0]) + (self._stop(m) if m[0][-1] == "." else ""), text)
        text = GROUND.sub(lambda m: f"{m[1]} {FLOORS[m[2]]}", text)
        if FLAT.search(text):
            for what, by in FLAT_WORDS:
                text = what.sub(by, text)
        return text

    def _short(self, found: re.Match[str]) -> str:
        if found[1] == "Erw" and re.search(r"\d $", ahead(found.string, found.start())):
            # "2 Erw." is counted, and the number bends it.
            return found[0]
        return SHORTS[found[1]] + self._stop(found)

    def _stop(self, found: re.Match[str]) -> str:
        """The full stop of a short form that ends the sentence too."""
        rest = found.string[found.end() :]
        if not rest.strip(" ") or rest.lstrip(" ").startswith("\n"):
            return "."
        word = re.match(rf" ({WORD}+)", rest)
        return "." if word and word[1] in self.begins else ""

    @staticmethod
    def _letters(found: re.Match[str]) -> str:
        """Letters that stand for words: "li." is "links", "BxH" is "Breite mal Höhe"."""
        if found[0][:2] in {"li", "re"}:
            left = "links" if found[0][0] == "l" else "rechts"
            return left + ("." if found[0][-1] == "." and not found.string[found.end() :].strip() else "")
        if found[0][0] == "W":
            return f"W {found[1]}, L {found[2]}"
        if len(found.groups()) == 1:
            return f"{SIDES[found[1]]} "
        return " mal ".join(SIDES[side] for side in found.groups())

    @staticmethod
    def _person(found: re.Match[str]) -> str:
        """Tell the woman of "Fr. Weber" from the day of "Fr. Sommerfest"."""
        text, name = found.string, found["name"]
        before = ahead(text, found.start())
        if found["title"].startswith("Hr"):
            if re.search(r"\d ?$", before):
                return found[0]
            bent = re.search(r"(?i)(?<!\w)(?:bei|mit|von|an|für|zu|gegen|ohne|durch|den|dem) $", before)
            return "Herrn " if bent else "Herr "
        day = re.search(r"(?i)(?<!\w)(?:am|jeden|bis|ab|vom|nächsten|letzten) $", before)
        if day or (name and (re.fullmatch(AFTER_FRIDAY, name) or DAY_SEEN.search(text))):
            return found[0]
        # Nouns that no family has: the end of the word tells.
        if name and re.search(
            r"(?:ung|heit|keit|fest|abend|markt|kurs|training|termin|party|tag|dienst|probe|chor|yoga)$", name.lower()
        ):
            return found[0]
        return "Frau "

    @staticmethod
    def _church(found: re.Match[str]) -> str:
        noun = found["noun"].lower()
        word = {"e": "evangelisch", "E": "Evangelisch", "k": "katholisch", "K": "Katholisch"}[found[1][0]]
        if re.search(
            r"(?i)(?<!\w)(?:der|dem|den|des|einer|einem|im|am|vom|zum|zur|beim) $", ahead(found.string, found.start())
        ):
            masculine = noun in {"kindergarten", "pfarrer", "gottesdienst", "friedhof", "kirchenchor", "kirchentag"}
            nominative = masculine and re.search(r"(?i)(?<!\w)der $", ahead(found.string, found.start()))
            return f"{word}{'e' if nominative else 'en'} "
        if noun in {"kindergarten", "pfarrer", "gottesdienst", "friedhof", "kirchenchor", "kirchentag"}:
            return f"{word}er "
        neuter = noun in {"pfarramt", "krankenhaus", "gemeindehaus", "gemeindezentrum", "pfarrhaus", "gymnasium"}
        return f"{word}{'es' if neuter else 'e'} "

    # Days and dates.

    def _days(self, text: str) -> str:
        text = DAY_LIST.sub(self._day_list, text)
        text = DAY_TO_DAY.sub(lambda m: f"{DAYS[m[1]]} bis {DAYS[m[2]]}", text)
        for what in DAY_ALONE:
            text = what.sub(lambda m: m[0][: m.start("day") - m.start()] + DAYS[m["day"]], text)
        return text

    @staticmethod
    def _day_list(found: re.Match[str]) -> str:
        days = re.findall(DAY, found[1])
        if len(set(days)) < len(days):
            return found[0]
        signs = re.sub(rf"(?<!\w){DAY}\.?(?!\w)", "\n", found[1]).split("\n")[1:-1]
        said = DAYS[days[0]]
        for i, (sign, day) in enumerate(zip(signs, days[1:], strict=True)):
            last = i == len(days) - 2
            between = sign if sign.strip() not in {"/", "+", "&"} else " und " if last else ", "
            said += between + DAYS[day]
        return said + ("." if found[0].endswith(".") and not found.string[found.end() :].strip() else "")

    def _months(self, found: re.Match[str]) -> str:
        """Say "Jan.-März" and "Sept./Okt." with a word between."""
        first, last = (self.language.months[MONTHS[name]] if name in MONTHS else name for name in found.group(1, 3))
        if first == last:
            return found[0]
        stop = "." if found[0][-1] == "." and not found.string[found.end() :].strip() else ""
        return f"{first}{' und ' if '/' in found[2] else ' bis '}{last}{stop}"

    def _dates(self, text: str) -> str:
        months = self.language.months

        def month_year(m: re.Match[str]) -> str:
            sure = re.match(r"Stand|EZ|HU|TÜV|MHD|Bau|Bj|Erst|halt|gült", m[1]) or len(m[2]) == 2
            if not sure:
                return m[0]
            return f"{m[1]}{months[int(m[2]) - 1]} {'20' if int(m[3]) < 50 else '19'}{m[3]}"

        def first_day(m: re.Match[str]) -> str:
            month = next(name for name in months if name.startswith({"Mrz": "Mär"}.get(m[2], m[2][:3])))
            return f"{self.nth(int(m[1])).capitalize()}er {month} "

        def span(m: re.Match[str]) -> str:
            if m[6] and m[1]:
                return m[0]
            ending = "en" if m[1] else "er"
            days = [f"{self.nth(int(m[i]))}{ending} {months[int(m[i + 1]) - 1]}" for i in (2, 4)]
            start = f"{m[1]} " if m[1] else ""
            return f"{start}{days[0]} bis {days[1]}" + (f" {m[6]}" if m[6] else "")

        text = DATED.sub(
            lambda m: f"{m[1]}{m[2]}. {months[int(m[3]) - 1]} {'20' if int(m[4]) < 40 else '19'}{m[4]}", text
        )
        text = FIRST_DAY.sub(first_day, text)
        text = MONTH_SPAN.sub(r"\1 bis ", text)
        return DATE_SPAN.sub(span, MONTH_YEAR.sub(month_year, text))

    def _ordinal(self, found: re.Match[str]) -> str:
        number, before = int(found[1]), ahead(found.string, found.start())
        if found["short"]:
            noun, gender = NOUNS[found["short"]]
        elif found["day"]:
            noun, gender = DAYS[found["day"]], "m"
        else:
            noun, gender = found["long"], GENDERS[found["long"]]
        place = "mfn".index(gender) + 1
        ending = None
        for row in ENDINGS:
            if re.search(rf"(?<!\w){row[0]} $", before):
                ending = row[place] or None
        if ending is None and (STARTS.search(before) or re.fullmatch(r"Etage|Stock|\w+geschoss", noun)):
            ending = {"m": "er", "f": "e", "n": "es"}[gender]
        elif ending is not None and found["long"]:
            # The way of all other words reads these.
            return found[0]
        dotted = found[0][-1] == "."
        stop = self._stop(found) if dotted else ""
        if ending is None:
            return found[0] if found["long"] else f"{found[1]}. {noun}{stop}"
        said = self.nth(number) + ending
        begins = not before.strip() or re.search(r"[.!?\n]\s*$", before)
        return f"{said[0].upper() + said[1:] if begins else said} {noun}{stop}"

    # Times.

    def _times(self, text: str) -> str:
        text = SPAN.sub(self._span, text)
        # "Einlass: 19.45" is read by the way of all languages.
        text = AT_TIME.sub(lambda m: m[0] if self._alone(m, m[1]) else m[1] + self._clock(m[2]), text)
        text = LOOSE_TIME.sub(self._loose, text)
        text = PAIR_TIME.sub(lambda m: m[1].replace(".", ":"), text)
        text = AFTER_DATE.sub(lambda m: m[1] + self._clock(m[2]), text)
        text = NEXT_TIME.sub(lambda m: m[1] + self._clock(m[2]), text)
        timed = LEAVES.search(text) or re.search(
            r"(?<!\w)(?:Abfahrt|Ankunft|Zug|ICE|IC|RE|RB|S-Bahn|Bus|Flug|Fähre|Rückfahrt|Hinfahrt)(?!\w)", text
        )
        text = LEAVES.sub(lambda m: self._clock(m[1]), text)
        if timed:
            text = ARRIVES.sub(lambda m: m[1] + self._clock(m[2]), text)
        text = HOURS.sub(self._hours, text)
        text = MINUTE.sub(lambda m: f"{m[1]} {self.nth(int(m[2]))}en Minute", text)
        return RAN.sub(self._ran, text)

    @staticmethod
    def _clock(written: str) -> str:
        return written.replace(".", ":") + " Uhr"

    @staticmethod
    def _alone(found: re.Match[str], before: str) -> bool:
        """Whether nothing but a label with a colon stands around."""
        return before.endswith(": ") and not found.string[found.end() :].strip()

    def _loose(self, found: re.Match[str]) -> str:
        before = ahead(found.string, found.start())
        return found[0] if self._alone(found, before) or SECTION.search(before) else self._clock(found[1])

    def _span(self, found: re.Match[str]) -> str:
        first, last = found[1], found[3]
        before = ahead(found.string, found.start())
        if "." not in first + last or SECTION.search(before):
            return found[0]
        low, high = (float(re.sub("[:]", ".", end)) for end in (first, last))
        both = "." in first and "." in last
        if not found["hour"] and (
            low >= high or (both and not re.search(rf"{NAMED_DAY}\.?,? $|(?:^|\n) *$|[Vv]on $", before))
        ):
            return found[0]
        # "von 1.10-1.20" may be two days.
        if both and not found["hour"] and max(int(end.split(".")[1]) for end in (first, last)) <= 12:
            return found[0]
        # A long list of numbers has ranges such as "2.10-3" too.
        if not found["hour"] and not both and not re.match(r" *(?:$|[,;.)]| [A-ZÄÖÜ])", found.string[found.end() :]):
            return found[0]
        return f"{first.replace('.', ':')} bis {last.replace('.', ':')}{found['hour'] or ' Uhr'}"

    @staticmethod
    def _hours(found: re.Match[str]) -> str:
        before, numbers = ahead(found.string, found.start()), [int(n) for n in re.findall(r"(?<!:)\d+", found[1])]
        if max(numbers) > 24:
            return found[0]
        starts = not before.strip() and 6 <= numbers[0] <= 23 and re.match(r" ?[A-ZÄÖÜ]", found.string[found.end() :])
        pair = len(numbers) > 1
        between = pair and re.search(r"(?<!\w)[Zz]wischen $", before)
        if not (CLOCK_BEFORE.search(before) or starts or between) or (before.endswith("von ") and not pair):
            return found[0]
        return f"{found[1]} Uhr"

    def _ran(self, found: re.Match[str]) -> str:
        if not RUN.search(found.string) or (not found[2] and int(found[3]) < 10):
            return found[0]
        dative = found[1].lower() == "in"
        parts = []
        for digits, noun in ((found[2], "Stunde"), (found[3], "Minute"), (found[4], "Sekunde")):
            if number := int(digits or 0):
                one = "einer" if dative else "eine"
                parts.append(f"{one} {noun}" if number == 1 else f"{self.say(number)} {noun}n")
        return f"{found[1]} {' '.join(parts)}" if parts else found[0]

    # Prices and other numbers.

    def _prices(self, text: str) -> str:
        text = PRICE_STATT.sub(self._price, PRICE_PER.sub(self._price, text))
        for _ in range(2):
            text = PRICE.sub(lambda m: m[1] + self._price(m, 2), text)
        if len(GOODS.findall(text)) and len(LISTED.findall(text)):
            text = LISTED.sub(self._price, text)
        return text

    @staticmethod
    def _price(found: re.Match[str], group: int = 1) -> str:
        return f"{found[group].removesuffix(',00')} €"

    def _numbers(self, text: str) -> str:
        text = ACCOUNT.sub(lambda m: m[1] + " ".join(self.say(int(d)) for d in m[2]), text)
        text = DOSE.sub(lambda m: f"{self.say(int(m[1]))}mal {self.say(int(m[2]))}", text)
        text = OFTEN.sub(lambda m: f"{self.say(int(m[1]))} bis {self.say(int(m[2]))}mal", text)
        unit = {"m³": "Kubikmeter", "kWh": "Kilowattstunden"}
        text = METER.sub(lambda m: f"{' '.join(self.say(int(d)) for d in m[1])} {unit[m[2]]}", text)
        text = HALF_MORE.sub(self._half_more, HALF_NOUN.sub(self._half, text))
        text = PLAN.sub(lambda m: self._begin(m, " ".join(self.say(int(n)) for n in m[0].split("-"))), text)
        text = SLASH_PHONE.sub(
            lambda m: ", ".join(" ".join(self.say(int(d)) for d in part) for part in m.groups()), text
        )
        text = SPACED_PHONE.sub(r"\1 ", text)
        text = PAGE_OF.sub(
            lambda m: f"{m[1]} {self.say(int(m[2]))} von {self.say(int(m[3]))}" if int(m[2]) <= int(m[3]) else m[0],
            text,
        )
        text = BIRTHDAY.sub(lambda m: f"{m[1]} {self.nth(int(m[2]))}en" + ("." if m["end"] is not None else ""), text)
        # "ob 1 QNT oder 1000 QNT"
        text = ONE_CODE.sub(lambda m: "ein " if re.search(rf"\d\d ?{m[1]}(?!\w)", m.string) else m[0], text)
        return UNIT_STOP.sub(self._unit_stop, text)

    @staticmethod
    def _begin(found: re.Match[str], said: str) -> str:
        begins = not ahead(found.string, found.start()).strip()
        return said[0].upper() + said[1:] if begins else said

    def _half_more(self, found: re.Match[str]) -> str:
        """Say "2 1/2" as "zweieinhalb"."""
        number = int(found[1])
        return self._begin(found, f"{'ein' if number == 1 else self.say(number)}einhalb") + " " * (
            found.string[found.end() : found.end() + 1].isalpha()
        )

    def _half(self, found: re.Match[str]) -> str:
        one, many, gender = HALVES[found["noun"]]
        part = {"½": "1/2", "¼": "1/4", "¾": "3/4"}.get(found["part"], found["part"])
        stop = self._stop(found) if found["stop"] else ""
        before = ahead(found.string, found.start())
        if found["whole"]:
            number = int(found["whole"])
            if part != "1/2":
                return found[0]
            return self._begin(found, f"{'ein' if number == 1 else self.say(number)}einhalb {many}{stop}")
        bent = re.search(r"(?i)(?<!\w)(?:in|nach|seit|vor|mit|von|aus) $", before)
        if part == "1/2":
            endings = {"f": ("eine halbe", "einer halben"), "m": ("ein halber", "einem halben")}
            said = endings.get(gender, ("ein halbes", "einem halben"))[bent is not None]
            if gender == "m" and re.search(r"(?i)(?<!\w)(?:für|um|noch) $", before):
                said = "einen halben"
        elif one == "Stunde" and part in {"1/4", "3/4"}:
            article = "einer" if bent else "eine"
            return self._begin(found, f"{article} {'Viertel' if part == '1/4' else 'Dreiviertel'}stunde{stop}")
        else:
            said = {"1/4": "ein viertel", "3/4": "drei viertel", "1/8": "ein achtel", "3/8": "drei achtel"}[part]
        return self._begin(found, f"{said} {one}{stop}")

    def _unit_stop(self, found: re.Match[str]) -> str:
        """Drop the full stop of "10 Tg. Urlaub", which would look like the end of a sentence."""
        return found[0] if found["next"] in self.begins else found[1]
