"""English short forms, times, prices and sizes as people type them in chats, notes and adverts."""

import re

from mimvox_normalizer.rules import ahead

DAYS = {"Mon": "Monday", "Tue": "Tuesday", "Tues": "Tuesday", "Wed": "Wednesday", "Weds": "Wednesday"}
DAYS |= {
    "Thu": "Thursday",
    "Thur": "Thursday",
    "Thurs": "Thursday",
    "Fri": "Friday",
    "Sat": "Saturday",
    "Sun": "Sunday",
}
DAY = "(?:Mon|Tues?|Weds?|Thu(?:rs?)?|Fri|Sat|Sun)"
MONTHS = {
    "Jan": "January",
    "Feb": "February",
    "Mar": "March",
    "Apr": "April",
    "Jun": "June",
    "Jul": "July",
    "Aug": "August",
}
MONTHS |= {"Sept": "September", "Sep": "September", "Oct": "October", "Nov": "November", "Dec": "December"}
MONTH = (
    "(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?"
    "|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
# Short forms with a full stop, and those that need none.
DOTTED = {
    "Rte": "Route",
    "Univ": "University",
    "Lk": "Lake",
    "Bros": "Brothers",
    "approx": "approximately",
    "Approx": "Approximately",
    "avg": "average",
    "Avg": "Average",
    "acct": "account",
    "Acct": "Account",
    "appt": "appointment",
    "Appt": "Appointment",
    "dept": "department",
    "mgr": "manager",
    "Mgr": "Manager",
    "assoc": "associate",
    "asst": "assistant",
    "Asst": "Assistant",
    "req": "required",
    "reqd": "required",
    "flt": "flight",
    "Flt": "Flight",
    "Ltd": "Limited",
    "Messrs": "Messrs",
    "Sq": "Square",
    "Cres": "Crescent",
    "Pkwy": "Parkway",
    "Hwy": "Highway",
    "Gdns": "Gardens",
    "min": "minimum",
    "max": "maximum",
}
PLAIN_WORDS = {
    "hrs": "hours",
    "mins": "minutes",
    "wks": "weeks",
    "mths": "months",
    "yrs": "years",
    "Yrs": "Years",
    "wpm": "words per minute",
    "qty": "quantity",
    "Qty": "Quantity",
    "appt": "appointment",
    "appts": "appointments",
    "dept": "department",
    "Dept": "Department",
    "mgr": "manager",
    "b'day": "birthday",
    "bf": "boyfriend",
    "gf": "girlfriend",
    "mtg": "meeting",
    "approx": "approximately",
    "ppl": "people",
    "Acct": "Account",
    "acct": "account",
    "accts": "accounts",
    "Hwy": "Highway",
    "Pkwy": "Parkway",
    "reqd": "required",
    "req'd": "required",
    "tmrw": "tomorrow",
    "c/o": "care of",
}
PLAIN_WORDS |= {word[0].upper() + word[1:]: by[0].upper() + by[1:] for word, by in PLAIN_WORDS.items() if word != "c/o"}
DOT = re.compile(rf"(?<![\w.@/&-])(?<!\d )({'|'.join(DOTTED)})\.(?![\w@-]|\.\w)")
WORDS = re.compile(
    rf"(?<![\w.@/&'-])(?<!\d )(?<!\d)({'|'.join(sorted(PLAIN_WORDS, key=len, reverse=True))})(?![\w@/'-]"
    r"|\.\w)(?:\.(?= [a-z\d]))?"
)
STREET = {"Ln": "Lane", "Rd": "Road", "Ave": "Avenue", "Blvd": "Boulevard", "Dr": "Drive", "Ct": "Court", "Pl": "Place"}
STREET |= {
    "Hwy": "Highway",
    "Pkwy": "Parkway",
    "Sq": "Square",
    "Cres": "Crescent",
    "Ter": "Terrace",
    "Cl": "Close",
    "St": "Street",
}
STREET |= {"Gdns": "Gardens", "Cir": "Circle", "Trl": "Trail"}
SIDES = {"N": "North", "S": "South", "E": "East", "W": "West"}
# "45 Mill Ln", "220 W. 5th St.": the number of a house stands before the name.
ADDRESS = re.compile(
    rf"(?<![\w.,:/-])(\d{{1,5}}[a-zA-Z]? )((?:[NSEW]\.? )?(?:(?!and |of |or )(?:[A-Z][a-z'’]+|\d{{1,3}}(?:st|nd|rd"
    rf"|th)|[A-Z]) ){{1,3}})({'|'.join(STREET)})(?!\w)(?P<stop>\.(?=,| [A-Za-z\d]| *$|\)))?"
)
UK_CODE = re.compile(r"(?<![\w.-])([A-Z]{1,2}\d[A-Z\d]?) ?(\d)([A-Z]{2})(?![\w-])")
ROAD = re.compile(r"(?<!\w)((?:[Tt]he|[Oo]n|[Oo]ff|and|or|via|to|from) )([ABM])(\d{3,4})(?![\w-]|[.,]\d)")
PLAIN = [
    (re.compile(what, re.MULTILINE), by)
    for what, by in (
        # "Dr Khan", but "12 Maple Dr Apartment"; "St Mary's", but "High St Leeds".
        (r"(?:(?<=^)|(?<=[a-z,;:(] )|(?<=[.!?] ))Dr(?= [A-Z][a-z])", "Doctor"),
        (
            r"(?:(?<=^)|(?<=[a-z,;:(] )|(?<=[.!?] ))St(?= [A-Z][a-z]+(?:'s|’s|s)?(?!\w))(?! (?:Pancras|Ives) St)",
            "Saint",
        ),
        (r"(?<=[A-Z][a-z] )St\.?(?=,| [a-z])|(?<=[a-z]{3} )(?<=High )St(?!\w)", "Street"),
        (r"(?<=[a-z]),? Jr\.?(?=[,;)]| [a-z]| *$)", " Junior"),
        (r"(?<=[a-z])(?<![Tt]he),? Sr\.?(?=[,;)]| [a-z]| *$)", " Senior"),
        (r"(?<!\w)Col\. (?=[A-Z][a-z])", "Colonel "),
        (r"(?<!\w)Jct\.? (?=\d)", "Junction "),
        (r"(?<=(?:Hwy|way) \d\d\d) N(?= to|,| *$)|(?<=(?:Hwy|way) \d\d) N(?= to|,| *$)", " North"),
        (r"(?<=(?:Hwy|way) \d\d\d) S(?= to|,| *$)|(?<=(?:Hwy|way) \d\d) S(?= to|,| *$)", " South"),
        (r"(?<=[A-Z][a-z]{3} )Ct\.?(?=,| *$)|(?<=[a-z]{4} )Ct\.?(?=,| *$)", "Court"),
        (r"(?<=[A-Z][a-z]{3} )Ln\.?(?=,| *$)|(?<=[a-z]{4} )Ln\.?(?=,| *$)", "Lane"),
        (r"(?<=Co\. )Ltd(?!\w)|(?<=[a-z] )Ltd(?=[,;)]| [a-z]| *$)", "Limited"),
        (r"(?<!\w)avail\.?(?=[,;)]| *$| (?:from|now|in|on|for|until|immediately|this|next)(?!\w))", "available"),
        (r"(?<!\w)nr(?= (?:the|[A-Z][a-z]))", "near"),
        (r"(?<=(?:st|nd|rd|th) )Bn\.?(?!\w)", "Battalion"),
        (r"(?<!\w)Ind\. Est\.?(?!\w)", "Industrial Estate"),
        # Weeks, years and other units that stand alone.
        (r"(?<!\w)([Tt]his|[Nn]ext|[Ll]ast|[Ee]very|[Pp]er|[Aa]|[Ee]ach|the|one|half|all|of) wk(?!\w)", r"\1 week"),
        (r"(?<!\w)wk(?= of )", "week"),
        (r"(?<!\w)([Ww])k\.? ?(?=\d{1,2}(?!\d))", r"\1eek "),
        (r"(?<!\w)([Ww])ks\.? ?(?=\d)", r"\1eeks "),
        (r"(?<!\w)([Yy])r\.? ?(?=\d{1,2}(?!\d))", r"\1ear "),
        (r"(?<!\w)([Yy])rs\.? ?(?=\d)", r"\1ears "),
        (r"(?<!\w)([Tt]his|[Nn]ext|[Ll]ast|[Ee]very|[Pp]er|[Ee]ach|the|one) yr(?!\w)", r"\1 year"),
        (r"(?<=\d )(?:yr|yrs) olds?(?!\w)", "year old"),
        (r"(?<=\d)-?yr-old(?!\w)", "-year-old"),
        (
            (
                r"(?<=[a-z\d] )exp\.(?= req)|(?<=(?:yrs|ars|rs'|ork) )exp\.?(?=,| *$)"
                r"|(?<=[a-z\d] )exp\.?(?=(?: needed| required| preferred| essential))"
            ),
            "experience",
        ),
        (r"(?<!\w)([Ee])xp\.? ?(?=(?:0?[1-9]|1[0-2])/\d\d(?!\d))", r"\1xpires "),
        (r"(?<!\w)req\.?(?=,| *$)", "required"),
        (r"(?<=[£$€]\d)( ?)dep\.?(?!\w)|(?<=[£$€]\d\d)( ?)dep\.?(?!\w)|(?<=[£$€]\d\d\d)( ?)dep\.?(?!\w)", " deposit"),
        (r"(?<!\w)([Dd])ep\.? (?=\d{1,2}[.:]\d\d)", r"\1eparts "),
        (r"(?<!\w)([Aa])rr\.? (?=\d{1,2}[.:]\d\d)", r"\1rrives "),
        (r"(?<!\w)pp (?=\d)", "pages "),
        (r"(?<![\w.])(?<!\d )p (?=\d{1,3}(?![\d%]))", "page "),
        (r"(?<!\w)([Cc])h\.? (?=\d)", r"\1hapter "),
        (r"(?<!\w)([Ee])x\.? (?=\d{1,2}[a-e]?(?![\w%-]))", r"\1xercise "),
        (r"(?<!\w)pg\.? ?(?=\d)", "page "),
        (r"(?<!\w)([Pp]age \d{1,3},?) qs? ?(?=\d+[-–])", r"\1 questions "),
        (r"(?<!\w)([Pp]age \d{1,3},?) q ?(?=\d)", r"\1 question "),
        (r"(?<!\w)([Ii])nv\. ?(?=#?\d)", r"\1nvoice "),
        (r"(?<!\w)([Ee])t al\.(?=,? \(?\d{4})", r"\1t al"),
        (r"(?<=\d(?:st|nd|rd|th) )c\.(?= [a-z])", "century"),
        (r"(?<!\w)rm(?= to (?:let|rent))", "room"),
        (r"(?<=[\w.] )sq\.? ?ft\.?(?= [a-z])", "square feet"),
        (r"(?<!\w)M(in|ax)\. (?=\d|[a-z])", r"M\1imum "),
        # "min. 2 nights", but "5 min. 30 sec."
        (
            (
                r"(?<![\w.])(?<!\d )(?<!\d-)([Mm])in\.? (?=\d+ (?:nights?|people|guests|days|persons?|order|spend"
                r"|weeks|hours))"
            ),
            r"\1inimum ",
        ),
        (r"(?<![\w.])(?<!\w )max (?=\d+ [a-z])|(?<=[a-z,] )max (?=\d+ [a-z])", "maximum "),
        (r"(?<=\d )doz\.?(?!\w)", "dozen"),
        (r"(?<!\w)1 pkt\.?(?!\w)", "1 packet"),
        (r"(?<=\d )pkts?\.?(?!\w)", "packets"),
        (r"(?<!\w)1 pk\.?(?!\w)", "1 pack"),
        (r"(?<=\d )pks?\.?(?!\w)", "packs"),
        (r"(?<!\w)1 pr\.? (?=[a-z])", "1 pair of "),
        (r"(?<=\d )prs?\.? (?=[a-z]+s(?!\w))", "pairs of "),
        (r"(?<!\w)1 pt\.? (?=[a-z]{3})", "1 pint "),
        (r"(?<=\d )pts?\. (?=(?:of )?(?:milk|cream|water|stock|beer|cider|broth|ice cream|\w*berries))", "pints "),
        (r"(?<!\w)1 qt\.?(?!\w)", "1 quart"),
        (r"(?<=\d )qts?\.?(?!\w)", "quarts"),
        (r"(?<!\w)1 gal\.?(?!\w)", "1 gallon"),
        (r"(?<=\d )gals?\.?(?!\w)", "gallons"),
        # Plural units never bend before a word: "25 mins late", "2 lbs. potatoes".
        (r"(?<![\w.,])1 (?:hrs|mins)(?!\w)", "1 hour"),
        (r"(?<!:\d)(?<!:\d\d)(?<=\d) ?hrs\.?(?=[ ,;)]| *$|/)(?! (?:notice|shift|service))", " hours"),
        (r"(?<=\d) ?mins\.?(?=[ ,;)x]| *$|/)", " minutes"),
        (r"(?<=\d) ?lbs\.?(?=[ ,;)]| *$|/)", " pounds"),
        (r"(?<=\d) ?wks\.?(?=[ ,;)]| *$)", " weeks"),
        (r"(?<=\d) ?(?:mths|mos)\.?(?=[ ,;)]| *$)", " months"),
        (r"(?<=\d) ?yrs\.?(?=[ ,;)]| *$)", " years"),
        (r"(?<=\d) ?secs\.?(?=[ ,;)]| *$)", " seconds"),
        (r"(?<=\d) ?hrs?/wk(?!\w)", " hours a week"),
        (r"(?<=\d) hours?/(?:wk|week)(?!\w)", " hours a week"),
        (r"(?<=\d) hours?/day(?!\w)", " hours a day"),
        (r"(?<=\d) ?p/h(?!\w)", " per hour"),
        (r"(?<=\d) ?p/w(?!\w)", " per week"),
        (r"(?<=\d) ?p/m(?!\w)", " per month"),
        (r"(?<=\d) ?p/p(?!\w)", " per person"),
        (r"(?<=\d),? (?:ono|ONO)(?!\w)", " or nearest offer"),
        (r"(?<=\d),? (?:obo|OBO)(?!\w)", " or best offer"),
        (r"(?<=\d) ?@ ?(?=[£$€]?\d)", " at "),
        (r"(?<=[A-Za-z)] )@ (?=[£$]?\d+(?:\.\d+)? ?(?:kg|lbs?|%|each|ea|per|mph|[ap]m))", "at "),
        (r"(?<=\d)s(?= (?:rest|hold|plank|sprints?|intervals?|recovery)(?!\w))", " seconds"),
        (r"(?<=\dk) mi(?!\w)\.?", " miles"),
        (r"(?<=\d)w(?= (?:bulbs?|lamps?|charger|speakers?|motor|panel|heater)(?!\w))", " watt"),
        (r"(?<=[\w)] )per lb(?!\w)", "per pound"),
        (r"(?<=\d)in (?=(?:long|wide|high|deep|tall|thick|by)(?!\w))", " inches "),
        (
            (
                r"(?<=[ \n]1)in(?= [a-z])|(?<=\d)in(?= (?:[A-Z]|screen|pipe|tyre|tire|wheels?|pot|pan|tin|cake|pizza"
                r"|waist|leg|piece))"
            ),
            " inch",
        ),
        (
            (
                r"(?<=\d )c\. (?=(?:flour|sugar|milk|water|butter|oil|rice|broth|stock|cream|cheese|chopped|oats"
                r"|nuts|brown|white|self|whole)(?!\w))"
            ),
            "cups ",
        ),
        (r"(?<!\w)((?:1|\d/\d) )cups (?=[a-z])", r"\1cup "),
        (
            (
                r"(?<!\w)([Ww]eigh(?:s|ed|t|ing)?(?: is| about| now)? \d{1,2}|[Ll]ost \d{1,2}"
                r"|[Gg]ained \d{1,2}) ?st(?= \d|,| *$)"
            ),
            r"\1 stone",
        ),
        (r"(?<= )0(\d)(?= (?:plate|reg)(?!\w))", r"oh \1"),
        (r"(?<=pages )(\d{1,3})[-–](?=\d{1,3}(?!\d))", r"\1 to "),
        (
            (
                r"(?<=\d )sq\.? ?f(?:t|eet)\.?(?= (?:lot|house|home|flat|apartment|space|unit|studio|office|garden"
                r"|warehouse)(?!\w))"
            ),
            "square foot",
        ),
        # "12hr shift", "24 hr garage"
        (
            (
                r"(?<=\d)[ -]?hrs?\.?(?= (?:garage|notice|shift|service|support|helpline|access|delivery|security|gym"
                r"|care|clock|window|period|drive|flight|walk|fast|format|day|wait|parking)(?!\w))"
            ),
            " hour",
        ),
        # How often: "1x week", "3x/week".
        (r"(?<![\w.,/-])1 ?x ?(?:/ ?)?(?:a )?(day|week|month|year)(?!\w)", r"once a \1"),
        (r"(?<![\w.,/-])1 ?x daily(?!\w)", "once daily"),
        (r"(?<![\w.,/-])(\d{1,2}) ?x ?(?:/ ?)?(day|week|month|year)(?!\w)", r"\1 times a \2"),
        (r"(?<![\w.,/-])(\d{1,2}) x (?=(?!by|and|the|as|per|more|\w+er than)[a-z]{3})", r"\1 "),
        (r"(?<=[a-z] )x ?(\d{1,3})(?= *(?:$|[,;)]| reps))", r"times \1"),
        # The room and the size of a flat.
        (r"(?<=\d) ?(?:BR|bd|bdrm)(?!\w)[/,]? ?", " bedroom, "),
        (r"(?<=\d) ?(?:BA|ba)(?!\w)", " bath"),
        (r"(?<= bath )apt\.?(?!\w)|(?<= bedroom, )apt\.?(?!\w)", "apartment"),
        (r" bedroom, (?=[a-z])", " bedroom "),
        (r" bedroom, (?= *$|[,.;)])", " bedroom"),
        (r"(?<!\w)1BR(?!\w)", "one bedroom"),
        # "8-late", "from 6 til 8"
        (r"(?<=\d) ?[-–] ?late(?!\w)", " till late"),
        (r"(?<=[ap]m)[-–]late(?!\w)", " till late"),
        (r"(?<=\d\d )k\.?o\.?(?=,| *$)", "kick-off"),
        # "9 a.m.-5 p.m."
        (r"(?<=\d) ?([ap])\.m\.? ?[-–] ?(?=\d)", r" \1m-"),
        (r"(?<![\w.,:/-])(\d{1,2}:[0-5]\d) ?([ap])(?![\w.'’])", r"\1 \2m"),
        # Letters with a hyphen are the start of a word: "4 t-shirts", "3 l-shaped".
        (r"(?<![\w.,:/-])(\d{1,3}) (?=[A-Za-z]-(?!long|wide|high|deep|tall|thick)[a-z]{2,})", None),
        # Sizes in feet: "6' x 4' shed", "6ft 2in".
        (r"(?<![\w.,])(\d{1,3})['’′] ?[x×] ?(\d{1,3})['’′](?![\w'’\"])", r"\1 foot by \2 foot"),
        (r"(?<![\w.,])(\d) ?ft\.? ?(\d{1,2}) ?in(?:s|ch|ches)?(?!\w)\.?", r"\1 feet \2 inches"),
        (r"(?<=\d/\d )[x×] ?(?=\d)", "by "),
        (r"(?<!\w)([Ss]izes? \d{1,2})-(?=\d{1,2}(?!\d))", r"\1 to "),
        (r"(?<!\w)W ?(\d\d) ?[/ ] ?L ?(\d\d)(?!\d)", "W \\1, L \\2"),
        (r"(?<!\w)12[.:]00 (?=noon|midnight)", "twelve "),
        (
            (
                r"(?<!\w)(16|21|4|3|9):(9|10|3|2|16)(?=(?<=16:9)\)|(?<=21:9)\)| (?:aspect|ratio|screen|display|video"
                r"|format|widescreen|monitor|image|picture)(?!\w))"
            ),
            r"\1 by \2",
        ),
        (r"(?<=ratio of )(\d{1,3}):(\d{1,3})(?![\d:])|(?<=[Rr]atio )(\d{1,3}):(\d{1,3})(?![\d:])", None),
        (r"(?<=[Ss]quare \()1:1(?=\))", "one to one"),
        # Amperes, where volts or a fuse show them.
        (r"(?<=\d) ?A(?= (?:fuse|charger|plug|breaker|socket|circuit|battery|supply)(?!\w))", " amp"),
        (r"(?<=[^\w][-−]\d\d\d)A(?!\w)|(?<=[^\w][-−]\d\d)A(?!\w)", " amps"),
        # Part numbers of standards: "ISO/IEC 30108-1:2015".
        (r"(?<!\w)((?:ISO|IEC|EN|BS|DIN)[A-Z/ ]{0,12} ?\d{3,5})-(\d{1,2}):(?=(?:19|20)\d\d(?!\d))", r"\1 dash \2, "),
        (r"(?<!\w)((?:ISO|IEC|EN|BS|DIN)[A-Z/ ]{0,12} ?\d{3,5}):(?=(?:19|20)\d\d(?!\d))", r"\1, "),
        (
            (
                r"(?<!\w)([1-9]\d{3}) ([A-Z])([A-Z])(?= (?:Amsterdam|Rotterdam|Utrecht|Den Haag|The Hague|Eindhoven"
                r"|Groningen|Leiden|Delft|Haarlem)(?!\w))"
            ),
            r"\1 \2 \3",
        ),
    )
]
# A number before a box or a tin says its size: "8oz steak", "6 x 330ml cans".
UNITS = {
    "oz": "ounce",
    "ml": "milliliter",
    "L": "liter",
    "l": "liter",
    "g": "gram",
    "kg": "kilogram",
    "lb": "pound",
    "mm": "millimeter",
}
UNITS |= {"GB": "gigabyte", "TB": "terabyte", "MB": "megabyte"}
UNITS |= {"cl": "centiliter", "gal": "gallon", "cm": "centimeter", "in": "inch"}
SIZED = re.compile(
    r"(?<![\w.,/-])(\d+(?:\.\d+)?)[ -]?(oz|ml|L|l|g|kg|lb|mm|cl|gal|cm|GB|TB|MB)\.?(?= (?:cans?|stick|card|drive"
    r"|disk|phone|laptop|model|tins?|bottles?|jars?|bags?|glass(?:es)?|packs?|boxe?s?|cups?|mugs?|steaks?|burgers?"
    r"|cartons?|tubs?|packets?|bars?|jacks?|lens(?:es)?|drill|bits?|pipes?|hose|screws?|nails?|gap|hole|socket|tank"
    r"|bucket|fillets?|parcel|dumbbells?|kettlebells?)(?!\w))"
)
OUNCES = re.compile(
    r"(?<![\w.,/])(\d+(?:\.\d+)?) ?(?:(oz)\.?(?= (?:of|butter|cheese|cream|chocolate|sugar|flour|meat|beef|chicken"
    r"|pasta|milk|water|nuts|fish)(?!\w)|,| *$)|(tbsp|tsp)\.?(?= [a-z]|,| *$))"
)
MANY = {"oz": ("ounce", "ounces"), "tbsp": ("tablespoon", "tablespoons"), "tsp": ("teaspoon", "teaspoons")}
HALVES = {
    "lb": "pound",
    "lbs": "pound",
    "hr": "hour",
    "hrs": "hour",
    "mi": "mile",
    "oz": "ounce",
    "tsp": "teaspoon",
    "tbsp": "tablespoon",
}
HALVES |= {"hour": "hour", "cup": "cup", "cups": "cup", "pt": "pint", "in": "inch", "yr": "year", "pound": "pound"}
HALF = re.compile(
    r"(?<![\w./,-])(?P<whole>\d{1,2} )?(?P<part>1/2|1/4|3/4|1/3|2/3) ?(?P<unit>lbs?|hrs?|mi|oz|yr|pt)\.?(?!\w)"
)
PARTS = {"1/2": "a half", "1/4": "a quarter", "3/4": "three quarters", "1/3": "a third", "2/3": "two thirds"}
# "2 x 5L", "20 x £1": how many of them, no size.
TIMES = re.compile(
    r"(?<![\w.,/-])(?<![x×] )(\d{1,3}) ?[x×] ?(?!\d+ ?[x×])(?=[£$€]\d|\d00 ?m(?!\w)|\d+(?:\.\d+)? ?(?:[Ll]|ml|mL|cl|g"
    r"|kg|mg|oz|lbs?|p|mins?|minutes?|hours?|hrs?|pints?|pack|GB|TB|W|V|AA|liters?|litres?|(?:milliliter|liter|gram|ounce"
    r"|kilogram|pound) [a-z]+)(?!\w))"
)
FEW = re.compile(r"(?<!\w)(\d{1,2}) sets? x (?=\d)")
UNDER = re.compile(r"(?<!\w)([Uu]nder|[Oo]ver|[UuO])([- ]?)(\d{1,2})s(?!\w)(?! (?:ago|later|left|remaining))")
MID = re.compile(r"(?<!\w)([Mm]id|[Ee]arly|[Ll]ate|[Pp]re|[Pp]ost)-(\d0)s(?!\w)")
TIMBER = re.compile(r"(?<![\w.,/-])(\d{1,2})x(\d{1,2})s(?!\w)")
SHORT_YEAR = re.compile(r"(?<![\w'’‘\"])['’‘](\d\d)(?![\d'’]|s(?!\w)|\w|[.,:]\d)(?=(?P<rest>[^\n]*))")
WORD_YEAR = re.compile(r"(?<![\w./@#:&_=-])([A-Za-z]{3,})((?:19|20)\d\d)(?![\w²³°'’%]|[./:@_-]\w|,\d)")
BOX = re.compile(r"(?<!\w)((?:P\.? ?O\.? )?Box )(\d{3,6})(?![\w,-]|\.\d)")
REFERENCE = re.compile(
    r"(?<!\w)((?:[Rr]ef(?:erence)?|[Aa]cc(?:oun)?t|[Ii]nvoice|[Bb]ooking ref|[Pp]olicy)(?: no"
    r"| number)?[.:]?:? ?#?)([A-Z]{1,3})?(\d{4,12})(?![\w/-]|[.,]\d| \d| [a-z]+s(?!\w))"
)
DECIMAL_ROOM = re.compile(r"(?<!\w)([Rr]ooms?|Rm\.?|rm\.?) (\d{1,2})\.(\d\d)(?!\d|[.,]\d)")
HUNDRED = re.compile(r"(?<!\w)((?:at|by|from|until|till?) )0([1-9])00(?![\w-]|[.,:]\d)")
LETTER_STREET = re.compile(r"(?<![\w.,:/-])(\d{1,5}) ([A-Z]) St(?:\.(?=[,)]| [a-z\d]| *$)|(?![\w.]))")
OVEN = re.compile(r"(?i)(?<!\w)(?:bak(?:e|ing)|oven|preheat|heat|roast|cook|fan|grill|fry|broil)(?!\w)")
HEAT = re.compile(r"(?<![\w.,])(\d{3}) ?([CF])(?![\w°-])(/(?=\d))?")

# Days.
DAY_SPAN = re.compile(rf"(?<![\w.@–-])({DAY})\.? ?[-–] ?({DAY})(?![\w–-])")
DAY_JOINED = re.compile(rf"(?<![\w.@–-])({DAY}(?:(?:, ?| ?[/+&] ?| and | or ){DAY}(?!\w))+)(?![\w–-]| [–-])")
DAY_PLACES = [
    re.compile(what, re.MULTILINE)
    for what in (
        # "Weds 5 March", "Sun 3rd Aug"
        rf"(?<![\w.@/–-])(?<![–-] )(?P<day>{DAY})\.?(?=,? \d{{1,2}}(?:st|nd|rd|th)? {MONTH}(?!\w))",
        # "1st Sun in Lent", "last Tues of the month"
        (
            r"(?<!\w)(?:1st|2nd|3rd|4th|5th|[Ff]irst|[Ss]econd|[Tt]hird|[Ff]ourth|[Ll]ast|[Ee]very"
            rf"|[Ee]ach) (?P<day>{DAY})(?![\w'-])"
        ),
        rf"(?<=[a-z,;] )(?<![Tt]he )(?<!\b[Aa] )(?<!\b[Mm]y )(?P<day>{DAY})(?= *$)",
        rf"^(?P<day>{DAY})\.?(?=:? \d{{1,2}}(?:[.:]\d\d)? ?(?:[-–]|to |[ap]m))",
        rf"^(?P<day>{DAY})(?=: )",
        (
            rf"(?<!\w)(?:[Cc]losed|[Oo]pen|[Bb]y|[Uu]ntil|[Tt]il|[Tt]ill|[Oo]n) (?P<day>{DAY})(?=[,.;!?)]| (?:and|or"
            r"|for|if|at|but)(?!\w))"
        ),
        rf"(?<=[a-z,;] )(?<![Tt]he )(?P<day>{DAY})\.?(?=,? {MONTH}?\.? ?\d{{1,2}}(?:[.:]\d\d)? ?(?:[-–] ?\d|[ap]m))",
    )
]
MONTH_ALONE = re.compile(
    r"(?<!\w)((?:from|until|till?|since|by|in|before|after"
    rf"|\d{{1,2}} ?[-–] ?\d{{1,2}}) )({'|'.join(MONTHS)})(?=[,;!?)]| *$)"
)
MONTH_PAIR = re.compile(rf"(?<![\w./-])({MONTH})\.?( ?[-–/] ?)({MONTH})(?![\w'/-])\.?(?! ?\d{{1,2}}(?!\d))")

# Times and prices with a full stop are said in two halves: "seven forty-five", "two fifty".
HALVED = r"(?:1?\d|2[0-3])\.[0-5]\d"
PRICED = r"\d{1,3}\.\d\d"
MEASURE = (
    r"(?:%|°|[x×](?!\w)|percent|per cent|million|billion|trillion|thousand|points?|times|[mckdµ]?m[²³]?(?!\w)|kg"
    r"|g(?!\w)|mg|[mc]?[lL](?!\w)|[kMG]?W(?!\w)|[kMGT]B|[kMG]?Hz|[mk]?V(?!\w)|A(?!\w)|s(?!\w)|in(?:ch|ches)(?!\w)|ft"
    r"|feet|foot|yards?|mi(?!\w)|miles?|mph|km|met(?:er|re)s?|lit(?:er|re)s?|gallons?|ounces?|oz|lbs?|pounds?|acres?"
    r"|hectares?|square|cubic|sq|seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|months?|years?|degrees?"
    r"|tons?|tonnes?|grams?|kilos?|kilograms?|inch|out of|GPA|average|bps|basis|runs?|goals?|assists|rebounds"
    r"|and \d+\.\d)"
)
NO_MEASURE = rf"(?!\d|[.,:/]\d|[-–]?[A-Za-z]|%| ?{MEASURE})"
CONNECTION = (
    r"(?:[Tt]rain|[Bb]us|[Ff]erry|[Ff]light|[Bb]oat|[Dd]eparts?|[Aa]rrives?|[Dd]eparting|[Aa]rriving|[Kk]ick[- ]off"
    r"|KO|[Dd]oors(?: open)?|[Oo]n stage|[Gg]ets in|[Bb]and|[Mm]eet(?:ing)?|[Ss]tarts?(?: at)?|[Ss]tarting"
    r"|[Ff]inish(?:es)?|[Ee]nds?|[Oo]pens?|[Cc]loses?|[Rr]egistration|[Aa]ssembly|[Ll]unch|[Dd]inner|[Bb]reakfast"
    r"|[Dd]rop[- ]off|[Pp]ick[- ]up|[Cc]lass|[Tt]oday|[Tt]omorrow|[Tt]onight|[Hh]ome|[Hh]ere|[Tt]here"
    rf"|{DAY}|(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)days?)"
)
CLOCK_WORD = re.compile(
    rf"(?<!\w)({CONNECTION},? (?:(?:at|by|from|about|around|before|after|til|till|until|for"
    rf"|is) )?)({HALVED}){NO_MEASURE}"
)
BEFORE_CLOCK = "at (?:about |around )?|by |from |till? |until |before |after |around |about |since |between |the "
AT = re.compile(rf"(?<!\w)({BEFORE_CLOCK})({HALVED})(?:(?=ish)|{NO_MEASURE})")
# A line that speaks of the day, so that "about 7.45" is no number.
OF_DAY = re.compile(
    r"(?i)(?<!\w)(?:[ap]\.?m|train'?s?|bus|kick|meet|meeting|home|school|doors|pick|drop|class|tonight|tomorrow"
    r"|today|mon|tues?|weds?|thu(?:rs)?|fri|sat|sun|\w+day|morning|afternoon|evening|night|lunch|dinner|breakfast"
    r"|o'clock|appointment|dentist|doctor|gp|see you|start|starts|open|opens|close|closes|leave|leaving|arrive|early"
    r"|late|back|there|service|assembly|registration|appt|call|ring|til|platform|party|training|practice|rehearsal"
    r"|session|sessions|free|check|gets in|stage|out by|services)(?!\w)|\d[ap]m(?!\w)"
)
NOT_DAY = re.compile(
    r"(?i)(?:%|(?<!\w)(?:percent|rate|rates|rated|rating|gpa|average|shares?|stock|trading|traded|index|yield|odds"
    r"|ratio|versions?|v\d|chapter|section|figure|table|ph|score|scored|value|valued|mean|median|million|billion|usd"
    r"|eur|gbp|inflation|barrel|dollar|level)(?!\w))"
)
AFTER_CLOCK = re.compile(
    rf"(?<![\w.,:/$£€#+-])({HALVED})(?= (?:(?:and|or|&) \d{{1,2}}(?:[.:]\d\d)? ?[ap]\.?m|kick[- ]off|ko|start"
    r"|registration|assembly|til|till|pick[- ]up|drop[- ]off|train|bus|ferry|show|service|noon|session|class|sharp"
    r"|for (?:lunch|dinner|breakfast)|from platform|to [A-Z][a-z]+)(?!\w))"
)
CLOCK_SPAN = re.compile(
    r"(?<![\w.,:/$£€#+-])((?:1?\d|2[0-3])(?:\.[0-5][05])?)( ?[-–] ?| to | til | till | until )((?:1?\d"
    rf"|2[0-3])(?:\.[0-5][05])?)(?P<half> ?[ap]\.?m(?!\w))?{NO_MEASURE}"
)
THEN = re.compile(rf"(?<=\d:\d\d)((?:,| and| or|, [A-Za-z' ]{{2,20}}(?: at)?) )({HALVED}){NO_MEASURE}")
GOODS = re.compile(
    r"(?i)(?<!\w)(?:coffee|cake|tea|cakes|beer|wine|soup|sandwich|sandwiches|lunch|pizza|chips|fries|burgers?|milk"
    r"|bread|eggs|entry|entrance|adults?|kids|children|tickets?|programme|parking|postage|p&p|breakfast|brunch|juice"
    r"|coke|water|toast|bacon|roll|rolls|raffle|cookies|salad|dessert|pint|pie)(?!\w)"
)
PAID = re.compile(
    r"(?<!\w)((?i:was|were|is|cost|costs|paid|pay|owe|owes|owed|price|price is|only|just|now|for|charge|charged|tip"
    r"|fee|total|totals?(?: is)?|plus|each|spent|bill was)"
    rf":? (?:you |me |him |her |only |just )?)({PRICED})(?=,(?!\d)|\.(?!\d)| *$|[;!?)]| (?:each|per|for|a|an"
    r"|on|at|in|with|incl|plus|and|or|so|if|extra|all|by|to)(?!\w)(?! \d+\.\d))"
)
LISTED = re.compile(
    rf"(?<![\w.,:/$£€#+-])(?<!(?:at|by) )({PRICED})(?=,(?!\d)|\.(?!\d)| *$|[;)]| (?:each|per head|pp|p/p"
    r"|and [a-z])(?!\w))"
)
SOLD = re.compile(
    r"(?i)(?<!\w)(?:cost|costs|paid|pay|owe|price|each|sale|lunch|dinner|tickets?|entry|charge[ds]?|quid|bucks|cash"
    r"|tesco|aldi|lidl|bill|fee|spent)(?!\w)"
)

# Dates with a slash: the month first, but the day first in a British line.
BRITISH = re.compile(
    r"(?i)£|(?<!\w)(?:mum|mums|cancelled|programme|centre|fortnight|weds|jab|gp|litres?|metres?|colour|half[- ]term"
    r"|term time|whilst|cheers|uni|bank holiday|holidays?|hols|favourite|organis\w+|neighbour\w*|tyres?|bloke|loo"
    r"|nhs|ta|swimming's)(?!\w)|(?-i:[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2})"
)
SLASH_DATE = re.compile(
    r"(?<!\w)((?:[Oo]n|[Uu]ntil|[Tt]ill?|[Dd]ue(?: by| on)?|[Bb]efore|[Bb]ack(?: on)?|[Bb]y|[Ff]rom|[Ss]ince"
    r"|[Ss]tarts?(?: on)?|[Ss]tarting|[Ee]nds?|[Tt]hru|[Tt]hrough|[Ww]eek of|RSVP(?: by)?|[Dd]eadline:?|[Dd]ate:?"
    r"|[Ww]as|[Nn]ot|[Oo]f|[Bb]orn|[Aa]ppt|[Aa]ppointment|[Bb]egins?|[Dd]elivery:?|[Aa]fter"
    rf"|{DAY}|(?:Mon|Tues|Wednes|Thurs|Fri|Satur|Sun)day),? )(\d{{1,2}})/(\d{{1,2}})(?![\w/%\"”″]"
    r"|[.,-]\d)(?! ?(?:of|inch|inches|in\.|cups?|acres?|lbs?|miles?|mi|full|empty|the)(?!\w))"
)
SLASH_START = re.compile(
    r"(?m)^(\d{1,2})/(\d{1,2})(?= (?:closed|open|party|meeting|class|game|dinner|appt|no school|@|at \d)(?!\w)|: )"
)
SLASH_SPAN = re.compile(
    r"(?<![\w./-])(\d{1,2})/(\d{1,2})(?: ?[-–] ?| to | through | thru )(\d{1,2})/(\d{1,2})(?![\w/%]|[.,-]\d)"
)
EXPIRES = re.compile(
    r"(?<!\w)([Ee]xpires|[Ee]xpiry(?: date)?:?|[Vv]alid (?:thru|until|to)|[Bb]est before:?|MOT(?: til| until| till"
    r"| due)?) (0?[1-9]|1[0-2])/([2-4]\d)(?![\d/])"
)
RAN = re.compile(r"(?<!\w)([Ii]n|P[BR]:?) (\d{1,2}):([0-5]\d):([0-5]\d)(?![\d:]|[.,]\d)")
PERSONAL_RUN = re.compile(
    r"(?<!\w)((?:my|first|1st|second|2nd|a|the|did|weekly|sunday|charity|fun|next|last|run|ran|walk)(?: first| 1st"
    r"| last)?) (\d{1,2})[kK](?=,|\.(?!\d)|!| *$| (?:this|in|on|run|race|walk|today|yesterday|tomorrow|PB|PR|time"
    r"|training|for charity)(?!\w))",
    re.IGNORECASE,
)
BEST = re.compile(r"(?<![\w.,$£€])(\d{1,2})[kK](?= (?:PB|PR|race|run|time))|(?<=PB )(\d\d)\.([0-5]\d)(?!\d)")


class Everyday:
    def __init__(self, language) -> None:  # noqa: ANN001
        self.language = language

    def say(self, digits: str | int) -> str:
        return self.language.say(self.language.first, int(digits)) or str(digits)

    def spell(self, digits: str) -> str:
        return " ".join(self.say(digit) for digit in digits)

    def many(self, digits: str) -> str:
        """The plural of a number: "twelves", "fifties", "sixes"."""
        said = self.say(digits)
        return said[:-1] + "ies" if said.endswith("y") else said + ("es" if said.endswith("x") else "s")

    def halves(self, written: str) -> str:
        """Say "7.45" as "seven forty-five", "9.05" as "nine oh five" and "12.00" as "twelve"."""
        head, tail = written.replace(":", ".").split(".")
        if tail == "00":
            return self.say(head)
        return f"{self.say(head)} {'oh ' * (tail[0] == '0')}{self.say(tail)}"

    def open(self, text: str) -> str:
        """The text with short forms opened, and with times and prices written so that nothing else fits."""
        said = self._open(text)
        return said[0].upper() + said[1:] if text[:1].isdigit() and said[0].islower() else said

    def _open(self, text: str) -> str:
        text = self._days(self._words(text))
        if not re.search(r"\d", text):
            return text
        text = self._dates(text)
        return self._numbers(self._prices(self._times(text)))

    # Words.

    def _words(self, text: str) -> str:
        text = REFERENCE.sub(self._reference, text)
        text = HUNDRED.sub(lambda m: f"{m[1]}zero {self.say(m[2])} hundred", text)
        text = DECIMAL_ROOM.sub(lambda m: f"{m[1]} {self.halves(f'{m[2]}.{m[3]}')}", text)
        text = LETTER_STREET.sub(lambda m: f"{self._house(m[1])} {m[2]} Street", text)
        text = ADDRESS.sub(self._address, text)
        text = DOT.sub(lambda m: DOTTED[m[1]] + self._stop(m), text)
        text = SIZED.sub(lambda m: f"{m[1]} {UNITS[m[2]]}", text)
        text = HALF.sub(self._half, text)
        text = OUNCES.sub(lambda m: f"{m[1]} {MANY[m[2] or m[3]][m[1] != '1']}" + self._stop(m), text)
        for what, by in PLAIN:
            text = what.sub(self._number if by is None else lambda m, by=by: m.expand(by) + self._stop(m), text)
        text = WORDS.sub(lambda m: PLAIN_WORDS[m[1]], text)
        text = UK_CODE.sub(self._postcode, text)
        return ROAD.sub(lambda m: f"{m[1]}{m[2]} {self.spell(m[3])}", text)

    @staticmethod
    def _stop(found: re.Match[str]) -> str:
        """The full stop of a short form that ends the text too."""
        return "." if found[0][-1] == "." and re.match(r" *(?:\n|$)", found.string[found.end() :]) else ""

    def _number(self, found: re.Match[str]) -> str:
        """The number alone, away from the letter after it, or both sides of a ratio."""
        numbers = [group for group in found.groups() if group]
        return " to ".join(map(self.say, numbers)) if len(numbers) > 1 else f"{self.say(numbers[0])} "

    def _reference(self, found: re.Match[str]) -> str:
        letters = f"{found[2]} " if found[2] else ""
        name = re.sub(r"(?<= )no(?:\.|(?=[: ]))", "number", found[1])
        gap = "" if found[1][-1] in " #" else " "
        return f"{name}{gap}{letters}{self.spell(found[3])}"

    def _house(self, digits: str) -> str:
        """The number of a house: 1001 is "ten oh one"."""
        if len(digits) != 4 or digits.endswith("00"):
            return digits
        return self.halves(f"{digits[:2]}.{digits[2:]}")

    def _address(self, found: re.Match[str]) -> str:
        name = re.sub(r"^([NSEW])\.? (?=[A-Z\d])", lambda m: f"{SIDES[m[1]]} ", found[2])
        if not found["stop"] and found.string[found.end() : found.end() + 1] == ".":
            return found[0]
        # "3 Doctors Dr Smith" has no street.
        if (
            found[3] in {"Dr", "St"}
            and not found["stop"]
            and re.match(r" [A-Z][a-z]+(?!\w)(?!,)", found.string[found.end() :])
        ):
            return found[0] if found[3] == "Dr" else f"{found[1]}{name}Street"
        ends = found["stop"] and not found.string[found.end() :].strip()
        return f"{found[1]}{name}{STREET[found[3]]}" + "." * bool(ends)

    def _postcode(self, found: re.Match[str]) -> str:
        area = re.sub(r"\d+", lambda m: f" {self.say(m[0])} ", found[1]).strip()
        return f"{area}, {self.say(found[2])} {found[3]}"

    def _half(self, found: re.Match[str]) -> str:
        unit = HALVES[found["unit"]]
        if found["whole"]:
            return f"{self.say(found['whole'])} and {PARTS[found['part']]} {unit}s"
        if found["part"] == "1/2":
            return f"half {'an' if unit in {'hour', 'ounce', 'inch'} else 'a'} {unit}"
        part = PARTS[found["part"]].removeprefix("a ")
        article = "an" if unit in {"hour", "ounce", "inch"} else "a"
        return f"{'a ' if part in {'quarter', 'third'} else ''}{part} of {article} {unit}"

    # Days and dates.

    def _days(self, text: str) -> str:
        text = DAY_SPAN.sub(lambda m: f"{DAYS[m[1]]} to {DAYS[m[2]]}", text)
        text = re.sub(rf"(?<!\w)({MONTH}\.? \d{{1,2}}) ?[-–] ?(?={MONTH}\.? \d)", r"\1 to ", text)
        text = MONTH_ALONE.sub(lambda m: m[1] + MONTHS[m[2]], text)
        text = DAY_JOINED.sub(self._day_list, text)
        for what in DAY_PLACES:
            text = what.sub(lambda m: m[0][: m.start("day") - m.start()] + DAYS[m["day"]], text)
        return MONTH_PAIR.sub(self._months, text)

    @staticmethod
    def _day_list(found: re.Match[str]) -> str:
        days = re.findall(rf"(?<!\w){DAY}(?!\w)", found[1])
        if len(set(days)) < len(days):
            return found[0]
        if "/" not in found[1] and "+" not in found[1]:
            return re.sub(rf"(?<!\w){DAY}(?!\w)", lambda m: DAYS[m[0]], found[1])
        named = [DAYS[day] for day in days]
        return f"{', '.join(named[:-1])} and {named[-1]}"

    @staticmethod
    def _months(found: re.Match[str]) -> str:
        first, last = (MONTHS.get(name, name) for name in found.group(1, 3))
        # "May-June" are read as they stand, "Jan - Mar" are names perhaps.
        if first == last or (first == found[1] and last == found[3] and "/" in found[2]):
            return found[0]
        stop = "." if found[0][-1] == "." and not found.string[found.end() :].strip() else ""
        return f"{first}{' and ' if '/' in found[2] else ' to '}{last}{stop}"

    def _dates(self, text: str) -> str:
        # "22/7" can only have the day first, and so has every other date of the line.
        british = BRITISH.search(text) is not None or re.search(
            r"(?<![\w/.-])(?:1[3-9]|2\d|3[01])/(?:[1-9]|1[0-2])(?![\w/])", text
        )
        months = self.language.months

        def day(first: str, second: str) -> str:
            month, number = (int(second), int(first)) if british else (int(first), int(second))
            if month > 12:
                month, number = number, month
            if not (1 <= month <= 12 and 1 <= number <= 31):
                return ""
            return f"{number} {months[month - 1]}" if british else f"{months[month - 1]} {number}"

        def dated(m: re.Match[str]) -> str:
            low, high = int(m[2]), int(m[3])
            if (low, high) == (9, 11):
                return m[0]
            sure = re.match(
                (
                    r"(?i)on|due|back|rsvp|week|deadline|date|appt|appoint|born|starts?|ends|begins?|deliver|(?:mon"
                    r"|tue|wed|thu|fri|sat|sun)"
                ),
                m[1],
            )
            # "by 2/3", "from 1/2" and "of 3/4" may be parts of one, "24/7" is always.
            if (low, high) == (24, 7) or (not sure and low < high and high in {2, 3, 4, 5, 6, 8, 10, 12, 16}):
                return m[0]
            if re.match(r"(?i)not|was|of", m[1]) and not SLASH_DATE.search(m.string[: m.start()]):
                return m[0]
            said = day(m[2], m[3])
            return f"{m[1]}{said}" if said else m[0]

        def span(m: re.Match[str]) -> str:
            first, last = day(m[1], m[2]), day(m[3], m[4])
            fractions = (
                int(m[1]) < int(m[2]) and int(m[3]) < int(m[4]) and int(m[2]) <= 16 and int(m[4]) in {2, 3, 4, 8, 16}
            )
            return m[0] if not first or not last or fractions else f"{first} to {last}"

        text = EXPIRES.sub(lambda m: f"{m[1]} {months[int(m[2]) - 1]} 20{m[3]}", text)
        text = SLASH_SPAN.sub(span, text)
        # The second of "back 3/2, not 4/2" looks at the first, so it goes before.
        text = re.sub(
            r"(?<=\d/\d)(, not )(\d{1,2})/(\d{1,2})(?![\w/])", lambda m: f"{m[1]}{day(m[2], m[3]) or m[0]}", text
        )
        text = SLASH_DATE.sub(dated, text)
        return SLASH_START.sub(lambda m: day(m[1], m[2]) or m[0], text)

    # Times and prices.

    def _times(self, text: str) -> str:
        text = RAN.sub(self._ran, text)
        text = CLOCK_SPAN.sub(self._span, text)
        if not NOT_DAY.search(text):
            sure = OF_DAY.search(text) is not None

            def at(m: re.Match[str]) -> str:
                word, time, about = m[1], m[2], m.string.startswith("ish", m.end())
                # "after 1.25" is said so of the clock only where the line speaks of the day.
                if not (sure or about or word.startswith("at ")) or (
                    word == "the " and not re.match(r" to [A-Z]", m.string[m.end() :])
                ):
                    return m[0]
                return word + self._clock(time)

            text = CLOCK_WORD.sub(lambda m: m[1] + self._clock(m[2]), text)
            text = AFTER_CLOCK.sub(lambda m: self._clock(m[1]), AT.sub(at, text))
            for _ in range(2):
                text = THEN.sub(lambda m: m[1] + self._clock(m[2]), text)
        return re.sub(r"(?<=\d)ish(?!\w)", "-ish", text)

    @staticmethod
    def _clock(written: str) -> str:
        return written.replace(".", ":")

    def _span(self, found: re.Match[str]) -> str:
        first, last, before = found[1], found[3], ahead(found.string, found.start())
        opening = re.search(rf"(?:{DAY}|day|[Oo]pen|[Cc]lass|[Tt]raining):? $", before) and not found["half"]
        if "." not in first + last or re.search(
            r"(?i)(?:section|chapter|figure|table|version|v|sec\.|fig\.|ch\.|page) $", before
        ):
            return found[0]
        near = found["half"] or OF_DAY.search(found.string) or not before.strip()
        if not near or NOT_DAY.search(found.string) or not (found["half"] or "." in first or opening):
            return found[0]
        # "1.5-2.5" has one digit, "1.10-1.25" may be a price of many things.
        if not found["half"] and float(first) >= float(last) + 12:
            return found[0]
        return f"{self._clock(first)} to {self._clock(last)}{found['half'] or ''}"

    def _ran(self, found: re.Match[str]) -> str:
        parts = []
        for digits, noun in zip(found.group(2, 3, 4), ("hour", "minute", "second"), strict=True):
            if number := int(digits):
                parts.append(f"{self.say(number)} {noun}{'s' * (number > 1)}")
        return f"{found[1]} {' '.join(parts)}" if parts else found[0]

    def _prices(self, text: str) -> str:
        if NOT_DAY.search(text):
            return text
        if GOODS.search(text) or SOLD.search(text):
            text = PAID.sub(lambda m: m[1] + self.halves(m[2]), text)
            if GOODS.search(text) and len(LISTED.findall(text)):
                text = LISTED.sub(lambda m: self.halves(m[1]), text)
        return text

    # Other numbers.

    def _numbers(self, text: str) -> str:
        text = FEW.sub(r"\1 sets of ", text)
        text = TIMES.sub(lambda m: f"{self.say(m[1])} times " if m[1] != "1" else "one ", text)
        text = UNDER.sub(
            lambda m: f"{ {'U': 'under', 'u': 'under', 'O': 'over'}.get(m[1], m[1]) }{m[2] or '-'}{self.many(m[3])}",
            text,
        )
        text = MID.sub(lambda m: f"{m[1]}-{self.many(m[2])}", text)
        text = TIMBER.sub(lambda m: f"{self.say(m[1])} by {self.many(m[2])}", text)
        text = SHORT_YEAR.sub(self._short_year, text)
        text = WORD_YEAR.sub(lambda m: f"{m[1]} {self.language.say(self.language.year_table, int(m[2]))}", text)
        text = BOX.sub(lambda m: m[1] + self.spell(m[2]), text)
        text = PERSONAL_RUN.sub(self._run, text)
        text = BEST.sub(lambda m: f"{self.say(m[1])} K" if m[1] else self.halves(f"{m[2]}.{m[3]}"), text)
        if OVEN.search(text):
            text = HEAT.sub(lambda m: f"{m[1]}°{m[2]}" + ", " * bool(m[3]), text)
        return text

    def _run(self, found: re.Match[str]) -> str:
        if int(found[2]) not in {1, 3, 5, 8, 10, 12, 15, 20, 21, 25, 30, 42, 50}:
            return found[0]
        return f"{found[1]} {self.say(found[2])} K"

    def _short_year(self, found: re.Match[str]) -> str:
        """The year of "class of '98" and "December '01"; a quote that is closed later is none."""
        if re.search(r"\w['’](?!\w)", found["rest"]):
            return found[0]
        return ("oh " if found[1][0] == "0" else "") + self.say(found[1])
