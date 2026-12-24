"""Bengali of Bangladesh and West Bengal: numbers do not bend, but case endings grow on to them, as on to any word."""

import json
import re
from itertools import pairwise
from pathlib import Path
from typing import TYPE_CHECKING, ClassVar

from mimvox_normalizer.rules import ahead
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.steps import Said, Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
# Unicode has "কুড়ি" for 20, which Bangladesh hardly counts with, and rare spellings for the others.
OWN = {int(number): word for number, word in DATA["own_numbers"].items()}
ORDINALS = DATA["ordinals"].split()
# Models, games and networks have English numbers: "আইফোন থার্টিন", "ফোর জি".
ENGLISH_ORDINALS = DATA["english_ordinals"].split()
ENGLISH, ENGLISH_TENS = DATA["english"].split(), DATA["english_tens"].split()
UNITS, SHORTS, BRACKETED = DATA["units"], DATA["shorts"], DATA["bracketed"]
BIG, COINS, PER = DATA["big"], DATA["coins"], DATA["per"]


def either(words: Iterable[str]) -> str:
    return "(?:" + "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True)) + ")"


BENGALI = "\u0980-\u09e3\u09f0\u09f1"
LETTER = f"A-Za-z{BENGALI}"
END = f"(?![{LETTER}])"
# Nothing before that belongs to the number.
FREE = r"(?<!\d)(?<!\d[.,/:])(?<![A-Za-z])"
ALONE = rf"(?<![{LETTER}\d])(?<!\d[.,/:-])"
# "1,25,000", "125,000", "12.5". "10,11,12" are three numbers.
NUM = r"(?:\d{1,2}(?:,\d\d)*,\d{3}(?![\d]|,\d)(?:\.\d+)?|\d{1,3}(?:,\d{3})+(?![\d]|,\d)(?:\.\d+)?|\d+(?:\.\d+)?)"
DASH = r" ?[-–—~] ?"
UNIT = rf"(?:{either(UNITS)}(?=(?:র|তে|ে|ের|ই|ও)?{END})(?!\d))"
CASE = re.compile(rf"(?:[-–’']| ?-)?(এর|ের|র|এ|তে|য়|কে|ই|ও){END}| (এর|এ|তে)(?=[ ,।?!)]|$)")
PIECES = re.compile(rf" ?-?(?:টা|টি|টে(?![.ঃ]| চামচ)|টো|খানা|খানি)(?:য়|র|কে|তে|ই|ও|েই|ের|েরই|){END}")
ENDING = re.compile(rf"[\u0981-\u0983\u09bc-\u09cd\u09d7]|(?:র|তে|কে){END}")
MONTH = (
    "(?:জানুয়ার[িী]|ফেব্র[ুূ]?য়ার[িী]|মার্চ|এপ্রিল|মে|জুন|জুলাই|আগ[সষ]্ট|অগ[সষ]্ট|অগাস্ট|সেপ্টেম্ব[র]|সেপ্টেম্বার|অক্টোব[র]|অক্টোবার"
    "|নভেম্বর|নভেম্বার|ডিসেম্বর|ডিসেম্বার|বৈশাখ|জ্যৈষ্ঠ|আষাঢ়|শ্রাবণ|ভাদ্র|আশ্বিন|কার্তিক|অগ্রহায়ণ|পৌষ|মাঘ|ফাল্গুন|চৈত্র"
    "|মহররম|মুহাররম|সফর|রবিউল|রজব|শাবান|রমজান|রমযান|শাওয়াল|জিলকদ|জিলহজ্জ|জিলহজ)"
)
MONTH_END = rf"(?=(?:ে|ের|র|তে|েই|েও|ই|ও)?{END})(?! ?(?:টন|মাসে?{END}))"
ENGLISH_MONTH = (
    "(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?"
    "|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
)
MONTH_NUMBERS = {
    name: i
    for i, name in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)
}
YEAR = r"(?:1[1-9]|20)\d\d"
# Days that everybody says with the old ending: Language Day, 7 and 26 March, Victory Day.
KNOWN_DAYS = {(21, 2), (7, 3), (26, 3), (16, 12)}
PART = "(?:ভোর|সকাল|দুপুর|বিকেল|বিকাল|সন্ধ্যা|সন্ধে|সন্ধ্যে|রাত|মধ্যরাত|বেলা)(?:ে|য়)?"
PART_BEFORE = re.compile(rf"{PART}(?: \S+)?[ ,:-]*$")
COUNTED = (
    "(?:টা|টি|টে|টো|জন|দিন|ঘণ্টা|ঘন্টা|মিনিট|মাস|বছর|বার|সপ্তাহ|খানা|খানি|কেজি|লাখ|লক্ষ|হাজার|কোটি|গুণ|মিটার|ফুট|কিলোমিটার|কিমি|কাপ"
    "|চামচ|পিস|হাত|মাইল|রকম|ধরনের|সেকেন্ড|ব্যাগ|তলা|শ|শো|রান|গ্লাস|কোয়া|ফোঁটা|ইঞ্চি|গ্রাম|লিটার)"
)
COUNT_AFTER = re.compile(rf" ?-?(?:{COUNTED}{END}|টাকা|{UNIT})")
PORTION = re.compile(
    " ?(?:চা[- ]?চামচ|টেবিল[- ]?চামচ|টে[.ঃ]? ?চামচ|চামচ|কাপ|কেজি|লিটার|ইঞ্চি|ঘণ্টা|ঘন্টা|গ্লাস|চা|টেবিল|বাটি|পোয়া|প্যাকেট|tsp|tbsp|cup|kg)"
)
# What stands between "পিন" or "কল" and their number.
FILLER = r"[ :#.=-]*(?:(?:নম্বর|নাম্বার|নং|নম্বরঃ|হলো|হল|হচ্ছে|করুন|দিন|is|no|number|আপনার|এই)[ :#.=-]*){0,3}$"
CODE_BEFORE = re.compile(
    rf"(?i)(?<![{LETTER}])(?:(?:টিকিট|টিকেট|টোকেন|কার্ড|গ্রাহক|বুকিং|মিটার|চালান|ভাউচার|অভিযোগ|রেফারেন্স|ticket|card|booking) ?"
    r"(?:নম্বর|নাম্বার|নং|no\.?|number)|order|otp|ওটিপি|পিন|pin|কোড|code|পাসকোড|passcode|পাসওয়ার্ড|password|পিনকোড"
    r"|একাউন্ট|অ্যাকাউন্ট|হিসাব নম্বর|হিসাব নং"
    rf"|আইডি|id|এনআইডি|nid|রেজি\S*|রোল|সিরিয়াল|ট্র্যাকিং|pnr|পিএনআর|ভোটার|আধার|পাসপোর্ট|অর্ডার|ট্রানজেকশন|trx\S*|a/c)(?:টি|টা)?{FILLER}"
)
ONCE = re.compile("(?i)otp|ওটিপি|ভেরিফিকেশন কোড|verification code|one[- ]time")
CALL_BEFORE = re.compile(
    rf"(?i)(?<![{LETTER}])(?:কল|ফোন|হটলাইন|হেল্প ?লাইন|hotline|call|ডায়াল|জরুরি সেবা|জরুরি নম্বর"
    rf"|জরুরী সেবা|টোল ফ্রি|শর্ট ?কোড|মোবাইল){FILLER}"
)
CALL_AFTER = re.compile(
    "(?:[- ]?(?:এ|তে|নম্বরে|নাম্বারে|নম্বর|নাম্বার))? ?(?:কল|ফোন(?! নম্বর)|ডায়াল)|[- ]?(?:নম্বরে|নাম্বারে) (?:এসএমএস|মেসেজ|যোগাযোগ)"
    "| ?(?:হেল্প ?লাইন|হটলাইন)"
)
EMERGENCY = re.compile("(?:পুলিশ|অ্যাম্বুলেন্স|এম্বুলেন্স|দমকল|ফায়ার সার্ভিস|হেল্পডেস্ক)[ :-]{1,3}$")
TRAIN_BEFORE = re.compile(r"(?:ট্রেন|গাড়ি|এক্সপ্রেস) ?(?:নম্বর|নং|নাম্বার)?[ :.-]*$")
TRAIN_AFTER = re.compile(r" ?(?:নম্বর |নং )?(?:আপ|ডাউন|ধরছি|ধরব|ধরে|ধরবো|এক্সপ্রেস|মেল|লোকাল)")
SCORE_AFTER = re.compile("[- ]?(?:এ|তে)? ?(?:গোল|ব্যবধান|সেট|গেমে|হার|জিত|জয়|এগিয়ে|ড্র|সিরিজ|সমতা)")
SCORE_BEFORE = re.compile(
    r"(?:স্কোর|ফলাফল|ফল|রেজাল্ট|গোল|ম্যাচ|জিতেছে|হেরেছে|জিতল|হারল|হারিয়েছে|ড্র|টাইব্রেকার\S*)[^\d।!?\n]{0,15}$"
)
SPORT = re.compile("সেটে|টেনিস|গোলে|ব্যবধানে|টাইব্রেকার|ম্যাচ")
NOT_SCORED = re.compile(f" ?(?:{COUNTED}|{UNIT}|টাকা|তারিখ|নম্বর|নং|ম্যাচ|মৌসুম|{MONTH})")
CRICKET = re.compile(rf"রান{END}|উইকেট|ওভার|ইনিংস|ক্রিকেট|টি-?টোয়েন্টি|ওয়ানডে|টেস্টে?{END}|ব্যাট(?!ারি)|সেঞ্চুরি|দিন শেষে|বোলার")
ADDRESS = re.compile("(?:বাড়ি|বাসা|হাউজ|হাউস|হোল্ডিং|প্লট|ফ্ল্যাট|রোড|রাস্তা|ঠিকানা|লেন|গলি|দাগ|খতিয়ান|স্মারক|মামলা|নং|নম্বর|ধারা)[ :.#-]*$")
STREET_AFTER = re.compile(
    r"[ ,]*(?:\S+ ){0,2}\S*(?:রোড|লেন|স্ট্রিট|স্ট্রীট|সরণি|সড়ক|এভিনিউ|ব্লক|মিরপুর|ধানমন্ডি|মোহাম্মদপুর|উত্তরা|গুলশান|নগর|বাগ|পাড়া)"
    r"| ?(?:ধারা|নং|নম্বর|ইঞ্চি|ফুট)"
)
LAW_AFTER = re.compile(" ?(?:নং |নম্বর )?ধারা")
DATE_BEFORE = re.compile("(?:তারিখ|তাং|আজ|গত|আগামী|জন্ম|শুরু|শেষ|মেয়াদ|বার|থেকে|date|Date|DOB|ডেট)[ :,(-]*$")
DATE_AFTER = re.compile("(?: ?ইং| ?তারিখ| ?পর্যন্ত| ?থেকে|[- ]?এর মধ্যে)")
MARK_BEFORE = re.compile(
    r"(?:পেয়েছি|পেয়েছে|পেলাম|রেটিং|নম্বর|মার্কস?|স্কোর|অঙ্কে|গণিতে|ইংরেজিতে|বাংলায়|পরীক্ষায়)[^\d।!?\n]{0,12}$"
)
MARK_AFTER = re.compile(r"[^\d।!?\n]{0,12}(?:পেয়ে|পেলাম|পেল|দিলাম|দেব|দিব|রেটিং|নম্বর|দিয়েছি)")
HOUR_FROM = re.compile(r"\d-[0-5]\d ?টা ?(?:থেকে|হতে) $")
MEETING = re.compile("(?:বাস|ট্রেন|ফ্লাইট|লঞ্চ|মিটিং|ক্লাস|শো|সভা|বৈঠক|লোকাল) $")
OPEN = re.compile("ক্লাস|অফিস|খোলা|সময়|সভা|অনুষ্ঠান|চলবে|মিটিং")
QUARTER = r"[012]?\d\.(?:00|15|30|45)"
SCRIPTURE = re.compile(r"(?:সূরা|সুরা|আয়াত|কুরআন|কোরআন|বাইবেল|গীতা|হাদিস|হাদীস|আল-)[^।\n]{0,30}$")
# What is counted by the thousand: "এক হাজার দুইশো টাকা", but "বারোশো পাঁচ" for a post code or a year.
MANY = re.compile(
    rf" ?-?(?:টাকা|টা|টি|জন|{UNIT}|[{BENGALI}]*(?:ফুট|মিটার|গ্রাম|কেজি|লিটার|মেগাওয়াট|বর্গ|একর|কোটি|লাখ|ডলার|রুপি|রান{END}|শব্দ|পৃষ্ঠা"
    "|বছর|মানুষ|পরিবার|লোক|শিক্ষার্থী|আসন|ইউনিট|শ্রমিক|প্রাণ|পিস|কর্মী|ঘর|হেক্টর|টন|পয়েন্ট|মাইল|রোগী|সদস্য|শয্যা))"
)
LONG = "দৌড়|লম্বা|দৈর্ঘ্য|প্রস্থ|উচ্চতা|গভীর|দূর|সাঁতার|উঁচু|চওড়া|সড়ক|রাস্তা|ব্রিজ|সেতু|গলি|বাঁধ|কাপড়"
LASTS = r"লেট|দেরি|পর{END}|পরে|আগে|ধরে|অপেক্ষা|বিরতি|সময়|রান্না|সেদ্ধ|সিদ্ধ|হাঁট|ঘণ্টা|ঘন্টা|\dটা|নাড়|ভাজ|রেখে|রাখ".replace("{END}", END)
NAMED = re.compile(
    rf"(?<![{LETTER}])(?:iPhone|iphone|iPad|Galaxy|Note|Redmi|Realme|Windows|Android|iOS|Pixel|Pro|PS|Class|Phase|Type|Level|Form|OnePlus|Nokia|GPA|COVID"
    "|Covid|আইফোন|গ্যালাক্সি|উইন্ডোজ|অ্যান্ড্রয়েড|এন্ড্রয়েড|রেডমি|রিয়েলমি|জিপিএ|কোভিড|নোট|পিক্সেল|পিএস|টাইপ|আইওএস)$"
)
ENGLISH_THINGS = "ফ্লোর|ক্লাস|ইয়ার|সেমিস্টার|হ্যান্ড|ওনার|পার্ট|ডিভিশন|টার্ম"
CHAPTERS = (
    "(?:অধ্যায়|খণ্ড|ভাগ|অনুচ্ছেদ|পর্ব|অঙ্ক|ধাপ|তফসিল|শ্রেণি|শ্রেণী|গ্রেড|পর্যায়|পরিচ্ছেদ|টাইপ|গ্রুপ|ফেজ|ক্লাস|পার্ট"
    "|Class|Part|Phase|Type|Grade|Chapter|Unit)"
)
ROMAN = r"(?=[IVX])X{0,3}(?:IX|IV|V?I{0,3})(?![A-Za-z\d])"
SUMS = {"+": "যোগ", "-": "বিয়োগ", "−": "বিয়োগ", "–": "বিয়োগ", "÷": "ভাগ", "/": "ভাগ", "=": "সমান"}
BLOOD = re.compile("রক্ত|ব্লাড|blood|Blood|ডোনার|প্লাটিলেট")
QUARTERS = {"½": 2, "1/2": 2, "¼": 1, "1/4": 1, "¾": 3, "3/4": 3}

# The shapes of the steps that are too long for one line there.
PAGE = (
    r"(?<![\w.])@[A-Za-z_]\w{0,40}"
    r"|(?<![\w-])[A-Za-z][\w-]{0,60}(?:\.[\w-]{1,60}){0,5}\.(?:com|net|org|bd|in|info|io)(?:\.bd)?(?:/\S*)?(?!\w)"
)
PHONE = (
    rf"(?<![{LETTER}\d])(?:01\d{{3}}[- ]?\d{{3}}[- ]?\d{{3}}|01\d[- ]\d{{4}}[- ]\d{{4}}|01\d{{2}}[- ]\d{{3}}[- ]\d{{4}}"
    r"|01\d{3}[- ]\d{2}[- ]?\d{2}[- ]?\d{2}|\(0\d{1,4}\) ?\d{5,9}|0\d{1,4}[- ]\d{5,9}|0\d{2,3}[- ]\d{3,4}[- ]\d{4}"
    r"|[6-9]\d{4}[ -]?\d{5}|1800[- ]\d{3}[- ]\d{3,4}|880\d{10}|096\d\d[- ]?\d{6})(?!\d|[.,]\d)"
)
DATE = (
    r"(?<!\d)(?<!\d[.,/:-])(?P<d>\d\d?) ?(?P<s>[/.-]) ?(?P<mo>\d\d?) ?(?P=s) ?"
    rf"(?P<y>{YEAR}|\d\d)(?![\d/]|[.-]\d)"
)
ENGLISH_DATE = (
    rf"(?<![A-Za-z])(?:(?<![\d.,/:])(?P<d>\d\d?)(?:st|nd|rd|th)?[ -]?(?P<name>{ENGLISH_MONTH})\.?(?![A-Za-z])"
    rf"(?:,? ?-?(?P<y>(?:19|20)\d\d)(?!\d))?|(?P<name2>{ENGLISH_MONTH})\.? (?P<d2>\d\d?)(?:st|nd|rd|th)?(?![\d:])"
    rf"(?:,? (?P<y2>(?:19|20)\d\d)(?!\d))?|(?P<name3>{ENGLISH_MONTH})\.?,? ?(?P<y3>(?:19|20)\d\d)(?!\d))"
)
TIME = (
    r"(?<!\d)(?<!\d[.,/:])(?P<h>[01]?\d|2[0-4])(?P<sep>[:.])(?P<m>[0-5]\d)(?::(?P<sec>[0-5]\d))?(?![\d:]|\.\d)"
    rf"(?: ?(?P<mins>মিনিট(?P<of>ে|ের|){END}|মি[.ঃ:])| ?(?P<ta>টার দিকে|টায়|টার|টাতে|টাই|টা|টে|টো){END}"
    rf"| ?ঘটিকা(?P<office>য়|র|){END}| ?(?P<half>[AaPp])\.? ?[Mm]\.?(?![A-Za-z]))?"
)
DASHED_TIME = (
    r"(?<![\d.,/:-])(?P<h>1?\d)-(?P<m>[0-5]\d)"
    rf"(?: ?(?:(?P<mins>মিনিট)(?P<of>ে|ের|)|(?P<ta>টায়|টার|টা)){END})?"
)
BETWEEN_HOURS = (
    rf"(?<=টা){DASH}(?=(?:{PART} )?\d)|(?<=টায়){DASH}(?={PART} \d)|(?<=\d){DASH}(?={PART} \d)"
    rf"|(?:(?<=\d[AaPp][Mm])|(?<=\d [AaPp][Mm])|(?<=\d[kK])){DASH}(?=\d)|(?<=:\d\d){DASH}(?=\d\d?:\d\d)"
)
HEIGHT = (
    r"(?<![\w.,])(\d{1,2}) ?(?:'|’|′|ft|ফিট|ফুট) ?(\d{1,2}(?:\.\d)?) ?"
    r"(?:\"|”|″|''|’’|inch|in|ইঞ্চি)(?![A-Za-z])"
)
# "৳৫০০ টাকা" names its money twice.
AGAIN = rf"(?: ?(?:টাকা|ডলার|রুপি|ইউরো|পাউন্ড)(?=(?:র|য়|তে)?{END}))?"
MONEY = (
    r"(?<![A-Za-z])(?P<coin>US ?\$|[৳₹$€£¥]|Rs\.?|INR|BDT|USD|EUR|GBP|AED|SAR|T[kK]\.?|tk\.?|রু\.|রুঃ) ?"
    rf"(?:(?P<n0>{NUM}){DASH})?(?P<n>{NUM})(?: ?(?P<big>{either(BIG)}){END})?(?:/-|/=)?{AGAIN}"
)
MONEY_AFTER = (
    rf"{ALONE}(?:(?P<n0>{NUM}){DASH})?(?P<n>{NUM})(?: ?(?P<big>{either(BIG)}))? ?"
    rf"(?P<coin>৳|₹|\$|€|£|/-|/=|/–|টাঃ|(?:Tk|TK|tk|BDT|Rs|USD|EUR|AED|SAR|INR)(?![A-Za-z])\.?){AGAIN}"
)
PAIRS = (
    r"(?<![\w.,/:–-])(?:0|[1-9]\d{0,3})(?:[-–]\d{1,4})?"
    r"(?:, ?(?:0|[1-9]\d{0,3})(?:[-–]\d{1,4})?){1,12}(?![\d/:–-]|[.,]\d)"
)
# "6.24 x 1018" lost the raised form of its 18.
POWER = (
    rf"{ALONE}(?P<n>{NUM}) ?[xX×*] ?10(?:\^ ?(?P<up>[-−–]?\d+)|(?P<flat>[-−–]\d\d?|[1-9]\d?))"
    rf"(?![\d%]|[.,/:-]\d| ?[xX×*] ?\d)(?: ?(?P<unit>{UNIT}))?"
)
RANGE = (
    rf"(?<!\d)(?<!\d[.,/:-])(?<![A-Za-z]-)(?<![A-Za-z])(?P<a>{NUM})(?P<percent> ?%)?{DASH}"
    rf"(?P<b>{NUM})(?![\d/]|[.,:]\d)(?: ?(?P<unit>{UNIT}))?"
)
ORDINAL = (
    rf"{FREE}(?P<n>\d{{1,4}})(?! মে) ?-?(?P<w>তম|ম|য়|র্থ|ষ্ঠ|(?<=[মশ][-–]\d\d)শ"
    r"|শ(?= (?:শতক|শতাব্দী|শ্রেণি|শ্রেণী|সংশোধনী|অধ্যায়|খণ্ড|পারা)))"
    rf"(?=(?:টি|টা|টির|বার|ে|ের|এর|){END})"
)
MODEL = (
    r"(?<![A-Za-z\d.@/_])[A-Za-z]+-?\d+(?:-?[A-Za-z]+(?:-?\d+)?){0,6}"
    r"(?![\d.,:/]\d|\d)(?! ?(?:টাকা|টা|টি))"
)
CHAPTER = (
    rf"(?<![{LETTER}])(?P<w>{CHAPTERS})(?: নং| নম্বর)?[ -](?P<r>{ROMAN})"
    rf"(?:(?P<to>{DASH}| থেকে | ও | বা |, ?)(?P<r2>{ROMAN}))?"
)
WITH_UNIT = (
    rf"{FREE}(?P<sign>(?<![\d{LETTER}])[-−])?(?P<n>{NUM})(?P<plus>\+)?"
    rf"(?: ?(?P<big>হাজার|লাখ|লক্ষ|কোটি|মিলিয়ন))? ?-?(?P<unit>{UNIT})(?! ?-?ফাইনাল)"
)
# "২ টে. চামচ", "১ চা. চামচ" and "৩ টে চামচ" of a recipe.
SPOON = rf"(?<![{LETTER}])(?:(?:টে|(?P<tea>চা))[.ঃ]|(?<=\d )টে) ?(?:চামচ|চা\.)"
WITH_PIECES = (
    rf"{FREE}(?P<n>\d+)(?P<gap> ?-?)(?P<w>(?:টা|টি|টো|টে(?![.ঃ]))(?:য়|র|কে|তে|ই|ও|েই|ের|েরই|)|জন|খানা|খানি)"
    rf"(?=(?:ের|কে|ে|ই|ও|)?{END})"
)


def attach(word: str, case: str | None) -> str:
    """A said word with its ending: "একাত্তর" and "এর" are "একাত্তরের", "আশি" and "এ" are "আশিতে"."""
    last = word[-1]
    if word.endswith("ন্ন") and case in {"এর", "ের", "র"}:
        return f"{word}র"
    if word.endswith(("ন্ন", "শূন্য")) and case in {"এ", "তে"}:
        return f"{word}তে"
    if case in {"এর", "ের", "র"}:
        return word + ("র" if last in "োিাীে" else "য়ের" if last in "ইও" else "ের")
    if case in {"এ", "তে", "য়"}:
        return word + ("য়" if last == "া" else "তে" if last in "োিীে" else "য়ে" if last in "ইও" else "ে")
    return word if not case or (case == "ই" and last == "ই") else word + case


# Parts of the day, what stands between two ends, and what leaves at an hour.
PARTS_OF_DAY = "(?:ভোর|সকাল|দুপুর|বিকেল|বিকাল|সন্ধ্যা|রাত)[^\\s\\d]*"
TO_WORD, HOURLY = "থেকে", "বাস|ট্রেন|লোকাল|ফ্লাইট|লঞ্চ"
WEEKDAYS = "সোম|মঙ্গল|বুধ|বৃহ|বৃহস্পতি|শুক্র|শনি|রবি"
MONTH_SHORTS = {
    "জানু": "জানুয়ারি",
    "ফেব্রু": "ফেব্রুয়ারি",
    "ফেব": "ফেব্রুয়ারি",
    "এপ্রি": "এপ্রিল",
    "আগ": "আগস্ট",
    "সেপ্টে": "সেপ্টেম্বর",
    "সেপ": "সেপ্টেম্বর",
    "অক্টো": "অক্টোবর",
    "নভে": "নভেম্বর",
    "ডিসে": "ডিসেম্বর",
}


class Rules(Steps):
    signs: ClassVar[dict[int, str]] = {
        **{0x9E6 + digit: str(digit) for digit in range(10)},
        # Letters with a dot have two forms, and everything here is written in the longer one.
        0x9DF: "\u09af\u09bc",
        0x9DC: "\u09a1\u09bc",
        0x9DD: "\u09a2\u09bc",
    }

    def prepare(self, text: str) -> str:
        return self.known_forms(
            re.sub(r"(?<! ) {1,9}(অ্যান্ড|ও) {1,9}(?! )", lambda m: f" {m[1]} ", super().prepare(text))
        )

    def known_forms(self, text: str) -> str:
        """Forms that the steps do not know, written as others that they know."""
        forms = [
            # A day that starts with its year, as in "2013.7.11" and in time stamps
            (
                (
                    r"(?<![\w.,/=-])(?<![A-Za-z] )((?:19|20)\d\d)\.(0?[1-9]|1[0-2])\.(0?[1-9]|[12]\d|3[01])"
                    r"(?![\d/]|[.-]\d)"
                ),
                lambda m: f"{m[1]}-{int(m[2]):02}-{int(m[3]):02}",
            ),
            (r"(?<=:\d\d\.\d{3})Z(?=\d)", " "),
            (r"(?<=[+-]\d:\d\d)(?=\d{4}-\d\d-\d\dT)", " "),
            (r"(?<=\d{4}-\d\d-\d\d)T(\d\d:\d\d)(?::\d\d(?:\.\d+)?)?(?:Z|[+-]\d\d?:?\d\d)?(?![\d:])", r" \1"),
            # "$ 49,99" and "2,85, 416"
            (r"(?<=[$€£])( ?\d{1,3}),(\d\d)(?![\d,]|\.\d)", r"\1.\2"),
            (r"(?<![\d,.])(\d{1,2}(?:,\d\d)+), (\d{3})(?![\d,]|\.\d)", r"\1,\2"),
            # Sums with a word in them: "3 days x 2"
            (
                (
                    r"(?<![\w.,])(\d[\d.]* ?(?:(?:ফুট|ফিট|মি|সে|ইঞ্চি)[^\s\dxX×*]*|ft|feet|inch|cm|mm|m))"
                    r" ?[xX×*] ?(?=\d[\d.]* ?(?:ফুট|ফিট|মি|সে|ইঞ্চি|ft|feet|inch|cm|mm|m\b))"
                ),
                r"\1 বাই ",
            ),
            (
                (
                    r"((?:₹|\$|Rs\.?) ?\d[\d,.]*"
                    r"|(?<![\w.,])\d[\d,.]*(?:/-)? ?(?!ফুট|ফিট|মি|সে|ইঞ্চি|ft|feet|in|cm|mm|m\b)"
                    r"[A-Za-z\u0980-\u09ff]{2,}\.?(?: [\u0980-\u09ff]+)?)"
                    r"(?: |(?<![A-Za-z]))(?:[xX×] ?|\* |(?<! )\*)(?=(?:₹|\$|Rs\.?|(?:৳|টাকা)\.?)? ?\d)"
                ),
                r"\1 গুণ ",
            ),
            (r"(?<=[\d-]) ?= ?(?=₹|(?:৳|টাকা)\.? ?\d)|(?<=[\u0980-\u09ff]) ?= ?(?=(?:₹|(?:৳|টাকা)\.?)? ?\d)", " সমান "),
            (r"(?<![\w.,])(\d{1,3})['’′] ?([xX×]) ?(\d{1,3})['’′](?![\w'’′])", r"\1 \2 \3 ফুট"),
            (r"(?<![\w.,])([2-8])[xX×](?!\w| ?[\d(])", lambda m: f"{self.english(m[1])} এক্স"),
            (r"(?<![\w.,])(\d[\d.]*) ?[\x22”″] ?[xX×] ?(\d[\d.]*) ?[\x22”″]", r"\1x\2 ইঞ্চি"),
            (r"(?<![\w.,'’′″”\x22])(?<!\d )[x×]([2-8])(?![\w%]|[.,/:]\d)", lambda m: f"এক্স {self.english(m[1])}"),
            # A postcode at the end of a place
            (
                (
                    r"(?<=[\u0980-\u09ff]{3})(,? ?(?:[-–] ?)?)(?<![\u0980-\u09ff])(7[0-4]\d) ?(\d{3})(?<!000)"
                    r"(?=\s*(?:[,.;)।|\n]|$))(?![,.]\d)"
                ),
                lambda m: f"{',' * (',' in m[1])} {self.spell(m[2] + m[3])}",
            ),
            # English names
            (r"(?<![\w-])([Mm][Pp])([34])(?!\w)", lambda m: f"MP {self.english(m[2])}"),
            (r"(?<![\w-])H([1-7])N([1-8])(?!\w)", lambda m: f"H {self.english(m[1])} N {self.english(m[2])}"),
            # "2.45" before hours is two and three quarters
            (
                r"(?<![\w.,:/-])(\d{1,2})\.(15|30|45)(?= ?(?:ঘ[ণন]্টা))",
                lambda m: f"{int(m[1]) or ''}{'¼½¾'[int(m[2]) // 15 - 1]}",
            ),
            (rf"(?<![\w.,:/-])(\d{{1,2}}\.[1-9])0(?= ?(?:{TO_WORD}) [\d.]+ ?(?:লাখ|লক্ষ|কোটি))", r"\1"),
            # Days without a year
            (r"((?:তারিখ|তাং)[ :-]{0,3}(?:[012]?[1-9]|[123]0|31))\.(0?[1-9]|1[0-2])(?![\d%]|[.,/-]\d)", r"\1/\2"),
            (r"(?<![\w.,/:₹$-])(?<![₹$] )(1[3-9]|2\d|3[01]|0[1-9])\.(0[1-9]|1[0-2])(?= ?তারিখ)", r"\1/\2"),
            # Hours with a dot
            (
                (
                    rf"({PARTS_OF_DAY} \d{{1,2}})\.([0-5]\d)"
                    rf"(?= ?(?:{TO_WORD}|[-–]) ?\d{{1,2}}[.:][0-5]\d(?![\d%]))"
                ),
                r"\1:\2",
            ),
            (
                (
                    rf"({PARTS_OF_DAY} \d{{1,2}}(?::\d\d)?(?: ?(?:টা|টায়))?(?: ?[-–] ?| ?(?:{TO_WORD}) )\d{{1,2}})"
                    r"\.([0-5]\d)(?![\d%]|\.\d| ?(?:[%A-Za-z]|শতাংশ|কি|লাখ|কোটি|টাকা|ডিগ্রি|মি[.টল]|সে))"
                ),
                r"\1:\2",
            ),
            (rf"(?<![\w.,:/₹$-])(?<![₹$] )(1?\d|2[0-3])\.([0-5][05])(?=(?: ?(?:এর|র))? (?:{HOURLY}))", r"\1:\2"),
            # Short names of months and weekdays
            (
                rf"(?<![\u0980-\u09ff.])({'|'.join(MONTH_SHORTS)})\.(?= ?\d)|(?<=\d )({'|'.join(MONTH_SHORTS)})\.",
                lambda m: MONTH_SHORTS[m[1] or m[2]],
            ),
            (
                (
                    rf"(?<![\u0980-\u09ff])(?:{WEEKDAYS})\.(?:(?= ?\d{{1,2}}[:.][0-5]\d)"
                    rf"|(?:(?: ?[-–/,&] ?| ?(?:{TO_WORD}) )(?:{WEEKDAYS})(?:\.|(?![\u0980-\u09ff])))+)"
                ),
                lambda m: (
                    re.sub(rf"({WEEKDAYS})\.?", r"\1বার", m[0]) + "." * (m[0][-1] == "." and m.end() == len(m.string))
                ),
            ),
            # Cards and vehicles
            (
                (
                    r"(?<![\w.,/₹$-])(?!(?:(?:19|20)\d\d ?){3})(?:\d{4}(?: \d{4}){2,3}|1800 \d{3} \d{4})"
                    r"(?![\w%]| \d|[.,/:-]\d)"
                ),
                lambda m: ", ".join(self.spell(p) for p in m[0].split(" ")),
            ),
            (
                r"(?<![\w-])([A-Z]{2}[ -]?\d{1,2}[ -]?[A-Z]{1,3})[ -]?(\d{4})(?![\w]|[.,]\d)",
                lambda m: f"{m[1]} {self.spell(m[2])}",
            ),
            (r"(?<=[a-z], )([A-Z]{2}) (\d{5})(?![\w]|[.,]\d)", lambda m: f"{m[1]} {self.spell(m[2])}"),
            (r"(?<=[½¼¾]) ?kg(?!\w)", " কেজি"),
        ]
        for what, by in forms:
            text = re.sub(what, by, text)
        return text

    def steps(self) -> Iterable[Step]:
        num, bend = self.num, self.bend
        return [
            # Names of pages and hash tags stay.
            (PAGE, lambda m: m[0]),
            (rf"(?<!\w)#(?=[{LETTER}])[\w{BENGALI}]+", lambda m: m[0]),
            (rf"(?<=[{BENGALI}])[ -]?24(?=\.কম|\.com| ?ডট ?কম|\.নেট)", lambda _: " টোয়েন্টিফোর"),
            (rf"(?<=[{BENGALI}])24{END}(?![\d.,/:-]?\d| ?(?:টা|টি|জন|ঘ))", lambda _: " টোয়েন্টিফোর"),
            (rf"(?<=[{BENGALI}\d])\.(?=(?:কম|নেট|অর্গ|বিডি){END})", lambda _: " ডট "),
            # Telephone numbers and codes.
            (r"(?<![\w*#])[*#]{1,2}\d+(?:[*#]\d+){0,9}#(?!\w)", self.dialled),
            (r"\+ ?\(?\d[\d ()-]{8,18}\d(?!\d)", self.phone),
            (PHONE, self.phone),
            (rf"(?<=[{BENGALI}])['’](\d\d)(?![\d'’])", self.year_after_month),
            (r"(?<![\d.,/:-])\d{3,6}(?:[ -]\d{3,6}){1,5}(?![\d%]|[.,/:-]\d)", self.grouped),
            (r"(?<![\d.,/:-])\d{3,6}(?![\d%]|[.,/:-]\d)", self.short_call),
            (r"(?<![\d.,/:])\d{3,}(?!\d|[.,/:]\d)", self.code),
            # Dates.
            (
                r"(?<![\d.,/:-])(?P<y>(?:19|20)\d\d)(?P<s>[/.-])(?P<mo>\d\d?)(?P=s)(?P<d>\d\d?)(?![\d/]|[.-]\d)",
                self.date,
            ),
            (DATE, self.date),
            (
                rf"{FREE}(?:(?P<first>\d\d?)(?P<to>{DASH}| ?/ ?| ?, ?))?(?P<d>\d\d?)[ -]?(?={MONTH}{MONTH_END})",
                self.day_of_month,
            ),
            (rf"(?<![{LETTER}])(?P<name>{MONTH}) (?P<d>\d\d?), ?(?P<y>{YEAR})(?!\d)", self.month_first),
            (ENGLISH_DATE, self.english_date),
            (
                rf"{FREE}(?P<n>[1-9]|[12]\d|3[01]) ?-?(?:লা|রা|ঠা|ই|শে|এ(?= {MONTH})){END}",
                lambda m: self.old_day(int(m["n"])),
            ),
            (rf"(?<=\d)[ -]?ইং\.?{END}|(?<![{LETTER}])ইং\.?(?=[ :-]{{0,3}}\d)", lambda _: " ইংরেজি"),
            (rf"(?<![{LETTER}])তাং[.:ঃ]?(?=[ :-]{{0,3}}(?:\d|ইং))", lambda _: "তারিখ"),
            (r"(?<![\w.,/])\d+(?:\.\d+){2,12}(?!\w|[.,]\d)", self.dotted),
            # Hours.
            (r"(?<![\d.,/:-])(?P<h>\d\d)(?P<m>[0-5]\d) (?=ঘ[ণন]্টা ?[,|।]|ঘ[ণন]্টা$)", self.hundreds),
            (TIME, self.time),
            (r"(?<![\d.,/:])(?P<h>\d\d?) ?(?P<half>[AaPp])\.? ?[Mm]\.?(?![A-Za-z])", self.half_day),
            (DASHED_TIME, self.dashed_time),
            (BETWEEN_HOURS, lambda _: " থেকে "),
            (rf"(?<=\.\d\d){DASH}(?={QUARTER}(?!\d))", self.between_dotted),
            (r"(?<![\d.,:])(?P<a>\d{1,3}) ?: ?(?P<b>\d{1,3})(?::(?P<c>\d{1,2}))?(?![\d:]|[.,]\d)", self.ratio),
            # Heights, places on the map and sizes.
            (r"(?<![\d.,])(\d+)[°º] ?(\d+)[′'’] ?(?:(\d+(?:\.\d+)?) ?(?:″|\"|”|''))?", self.on_the_map),
            (HEIGHT, lambda m: bend(m, f"{num(m[1])} ফুট {num(m[2])} ইঞ্চি")),
            (r"(?<![\w.,])(\d{1,2})′", lambda m: bend(m, f"{num(m[1])} ফুট")),
            (POWER, self.power),
            (rf"{ALONE}{NUM}(?: ?[xX×*] ?{NUM}){{1,5}}(?!\d| ?=)(?: ?(?P<unit>{UNIT}))?", self.size),
            (r"(?<=\d) ?[\"”″]", self.inch),
            (r"(?<=[\"”″]) ?[xX×] ?(?=\d)", lambda _: " বাই "),
            # Money.
            (MONEY, self.money),
            (MONEY_AFTER, self.money),
            (rf"{ALONE}(?P<n>\d[\d,]*\.\d\d) ?(?P<coin>টাকা)(?=(?:র|য়|তে)?{END})", self.money),
            # Scores and ranges.
            (
                r"(?<![\w.,/-])\d+(?:-\d+){2,12}(?![\w/-])",
                lambda m: ", ".join(num(p) if len(p) < 3 else self.spell(p) for p in m[0].split("-")),
            ),
            (
                (
                    rf"(?<=ক্লাস)[ -](?P<n>1[0-2]|[1-9])(?:(?P<to>{DASH}| থেকে | ও | বা |, ?)(?P<n2>1[0-2]|[1-9]))?"
                    rf"(?!\d|[.,:/%-]\d| ?-?(?:{COUNTED}|টাকা|তারিখ|{MONTH}|ম|য়|র্থ|ষ্ঠ|তম))"
                ),
                self.school_class,
            ),
            (PAIRS, self.pairs),
            (RANGE, self.range),
            (r"(?<=[মষ্ঠয়র্থ])[-–](?=\d\d?(?:ম|ষ্ঠ|য়|র্থ|শ|তম))", lambda _: " থেকে "),
            # Parts, marks, addresses.
            (r"(?<![\d.,/])(\d{1,2})[ -](1/2|1/4|3/4)(?![\d/])", lambda m: self.quarters(int(m[1]), QUARTERS[m[2]])),
            (r"(\d+)? ?([½¼¾])", lambda m: self.quarters(int(m[1] or 0), QUARTERS[m[2]])),
            (r"(?<![\d.,/])(?P<a>\d{1,4}) ?/ ?(?P<b>\d{1,4})(?![\d/]|[.,]\d)", self.slashed),
            (
                r"(?<![\d.,/])\d{2,4}(?:/\d{2,4}){2,12}(?= ?(?:নং |নম্বর )?ধারা)",
                lambda m: ", ".join(map(num, m[0].split("/"))),
            ),
            (r"(?<![\d.,/])(\d{1,4})\.(\d{1,4})/(\d{1,5})(?![\d/]|[.,]\d)", self.memo),
            # Ordinals.
            (
                rf"(?<![\w.,])(?P<n>[1-9]|10)(?:st|nd|rd|th)(?= [A-Za-z]| (?:{ENGLISH_THINGS}))",
                lambda m: ENGLISH_ORDINALS[int(m["n"]) - 1],
            ),
            (ORDINAL, lambda m: self.ordinal(int(m["n"]), m["w"])),
            (r"(?<![\w.,])(?P<n>\d{1,3})(?:st|nd|rd|th)(?![A-Za-z])", lambda m: self.ordinal(int(m["n"]), "")),
            (rf"{FREE}([1-9]\d?) ?(?:শ|শো)(?=টাকা|র?{END})", lambda m: f"{self.word(int(m[1]))}শো"),
            # English names of things.
            (rf"(?<![\w.,/-])([1-9]|1\d|20)([A-CEFH]){END}(?!\d|[-+]| ?ভিউ)", lambda m: f"{self.english(m[1])} {m[2]}"),
            (r"(?<![\w.,/-])(\d{1,2})[xX](?![\w%])", lambda m: f"{self.english(m[1])} এক্স"),
            (
                rf"(?:(?<=বোয়িং )|(?<=Boeing )|(?<=RTX )|(?<=GTX ))(\d{{3,4}})(?!\d|[.,]\d| ?{COUNTED})",
                lambda m: bend(m, self.english(m[1])),
            ),
            (
                r"(?<![\d.,/:]) ?[-–]? ?(?<!\d)(?P<n>\d{1,2})(?![\d.,:/%]\d|\d|%| ?(?:টা|টি|জন|টাকা|হাজার))",
                lambda m: bend(m, f" {self.english(m['n'])}") if NAMED.search(ahead(m.string, m.start())) else None,
            ),
            (
                rf"(?<![{LETTER}\d.,-])([2-6]) ?(?:[Gg]{END}|জি{END})(?!\d| ?[মস]োনা)",
                lambda m: f"{self.english(m[1])} জি",
            ),
            (
                rf"(?<![{LETTER}\d.,])([248]) ?(?:[Kk]|কে)(?= (?:ভিডিও|টিভি|রেজ|ডিসপ্লে|আলট্রা|স্ক্রিন|মনিটর|UHD|HDR))",
                lambda m: f"{self.english(m[1])} কে",
            ),
            (r"(?<![\w.,])([234])[ -]?D(?![A-Za-z\d])", lambda m: f"{self.english(m[1])} ডি"),
            (
                rf"(?<![{LETTER}\d])(টি|T|জি|G)[- ]?(20|7|8|77)(?!\d|[.,/:-]\d)(?! ?(?:টা|টি|জন))",
                lambda m: bend(m, f"{m[1]} {self.english(m[2])}"),
            ),
            (rf"(?<![{LETTER}\d])(\d) ?BHK(?![A-Za-z])", lambda m: f"{self.english(m[1])} বিএইচকে"),
            (MODEL, self.model),
            (rf"(?<![\w.{BENGALI}])(AB|A|B|O|এবি|এ|বি|ও)(\+|-)(?:ve)?(?![\w{BENGALI}+-])", self.plus_or_minus),
            # Roman numbers.
            (CHAPTER, self.roman),
            (
                rf"(?<![{LETTER}])(?P<r>{ROMAN})(?= (?:নম্বর|নং|শ্রেণি|শ্রেণী|অধ্যায়|অনুচ্ছেদ|খণ্ড))",
                lambda m: self.word(from_roman(m["r"])),
            ),
            (
                r"(?<=[a-z] )(?=[IVX]{2})(X?(?:IX|IV|V?I{0,3}))(?![A-Za-z\d'’])",
                lambda m: self.english(str(from_roman(m[1]))),
            ),
            (
                rf"(?<![{LETTER}])(?P<r>{ROMAN})(?= (?:শতাব্দী|শতক))",
                lambda m: self.ordinal(from_roman(m["r"]), ""),
            ),
            # Sums.
            (r"(?<![\w.,])\d+(?:\.\d+)?(?: ?[-+−–x×*÷/=] ?\d+(?:\.\d+)?){1,20}(?![\d%])", self.sum),
            # Numbers with units.
            (rf"{FREE}(?P<n>\d+) ?(?P<unit>মি[.ঃ:])(?![{BENGALI}]*[.ঃ:])", self.metres_or_minutes),
            (WITH_UNIT, self.unit),
            (
                rf"{ALONE}(?P<n>{NUM}) ?(?P<w>lakhs?|Lakhs?|lac|Lac|crore|Crore|cr|Cr|million|billion){END}",
                lambda m: bend(m, f"{num(m['n'])} {BIG[m['w']]}"),
            ),
            (rf"{ALONE}(\d+) ?[kK]{END}", lambda m: bend(m, self.say(int(m[1]) * 1000))),
            (
                rf"{ALONE}(?P<n>{NUM}) ?(?P<w>[kKMB])(?= (?:ভিউ|ফলো|সাবস্ক্রাইব|লাইক|ডাউনলোড|শেয়ার)|{END}(?<=[kK]))",
                lambda m: f"{num(m['n'])} {BIG[m['w']]}",
            ),
            (SPOON, lambda m: f"{' ' * m.string[m.start() - 1].isdigit()}{'চা' if m['tea'] else 'টেবিল'} চামচ"),
            (WITH_PIECES, self.pieces),
            (rf"(?<=.)/ ?({either(PER)}){END}", self.per),
            (rf"(?<=\d) ?/ ?(?=(?:[A-Hক-হ]|এ|বি|সি|ডি|ই|এফ|জি|এইচ){END})", lambda _: " বাই "),
            # Signs beside numbers.
            (r" ?= ?(?=[৳₹$]?\d)", lambda _: " সমান "),
            (r"(?<=\d) ?\+ ?(?=[^\s\d])|(?<=[^\s\d]) ?\+ ?(?=\d)|(?<=[^\s+]) \+ (?=[^\s+])", lambda _: " প্লাস "),
            (r"(?<=\d)\+(?!\d)", lambda _: " প্লাস"),
            (rf"(?<=[\d{LETTER}]),(?=\d)", self.comma),
            (rf"(?<![{LETTER}\d])['’](?=\d\d(?![\d'’]))", lambda _: ""),
            (rf"(?<![{LETTER}\d])[-−](?=\d)", self.minus),
            (rf"(?<=[{BENGALI}])(?:[-–] ?| [-–])(?=\d)", self.dash),
            (r"(?<![\w#])# ?(?=\d)|(?<![A-Za-z])No[s.]*\.? ?(?=\d)", lambda _: "নম্বর "),
            (r"@ ?(?=\d)", lambda _: "অ্যাট "),
            (r"[~≈] ?(?=\d)", lambda _: "প্রায় "),
            (r"± ?(?=\d)", lambda _: "প্লাস মাইনাস "),
            (rf"(?<![<>=\-\w])(?P<sign>[<>≤≥])(?P<n>{NUM})(?: ?(?P<unit>{UNIT}|{COUNTED}{END}))?", self.more_or_less),
            (r"(?<=দশমিক )\d+", lambda m: bend(m, self.spell(m[0]))),
            (rf"(?<![{LETTER}\d.)])\.(\d+)(?![\d.])", lambda m: bend(m, self.num(f"0{m[0]}"))),
            (rf"(?<!\d)(?P<n>{NUM})", self.plain),
            (r"(?P<n>\d+)", self.plain),
            # Short forms.
            (r"\((" + either(BRACKETED) + r")[.:ঃ]?\)", lambda m: f"({BRACKETED[m[1]]})"),
            (r"(?<= )(সা|রহ|রাযি)[.ঃ:](?=[ ,।-])", lambda m: BRACKETED[m[1]]),
            (rf"(?<![{LETTER}.])({either(SHORTS)})(?:(?<=[.:ঃ])|{END})", lambda m: SHORTS[m[1]]),
            (rf"(?<![{LETTER}.\d])(?:মি\.|মিঃ|মি:)(?= ?[{BENGALI}])", lambda _: "মিস্টার"),
            (
                rf"(?<![{LETTER}.])({either(DATA['units_alone'])})(?=(?:র|তে|ে|ের|ই|ও)?{END})(?! ?-?ফাইনাল)",
                lambda m: bend(m, UNITS[m[1]]),
            ),
            (r"(?<=\()(kg|km|cm|mm|mg|ml|mL|GB|MB|TB|MW|kW|kWh|GHz|MHz|sq ?ft|cc|Mbps)(?=\))", lambda m: UNITS[m[1]]),
            (rf"(?<![{LETTER}])আ[.ঃ:] ?(?=লীগ)", lambda _: "আওয়ামী "),
            (r"[%٪]", lambda m: bend(m, "শতাংশ")),
        ]

    def is_ending(self, text: str, at: int, _said: str) -> bool:
        return bool(ENDING.match(text, at))

    def word(self, number: int) -> str:
        return OWN.get(number) or self.count(number)

    def say(self, number: int) -> str:
        """Past a hundred crore nobody uses the "আরব" and "খরব" of Unicode: 15,000,000,000 is "এক হাজার পাঁচশো কোটি"."""
        if number < 100:
            return self.word(number)
        for size, name in ((10**7, "কোটি"), (10**5, "লাখ"), (1000, "হাজার")):
            if number >= size:
                rest = number % size
                return f"{self.say(number // size)} {name}" + (f" {self.say(rest)}" if rest else "")
        return f"{self.word(number // 100)}শো" + (f" {self.word(number % 100)}" if number % 100 else "")

    def year(self, number: int) -> str:
        if number < 100:
            number += 2000 if number < 50 else 1900
        if not 1100 <= number <= 1999:
            return self.say(number)
        return f"{self.word(number // 100)}শো" + (f" {self.word(number % 100)}" if number % 100 else "")

    def spell(self, digits: str) -> str:
        return " ".join(self.word(int(digit)) for digit in digits)

    def num(self, text: str) -> str:
        whole, _, part = text.replace(",", "").partition(".")
        code = len(whole) > 15 or (len(whole) > 2 and whole[0] == "0")
        said = self.spell(whole) if code else self.say(int(whole))
        return f"{said} দশমিক {self.spell(part)}" if part else said

    def english(self, digits: str) -> str:
        if len(digits) > 2 or (len(digits) == 2 and digits[0] == "0"):
            return " ".join(ENGLISH[int(digit)] for digit in digits)
        number = int(digits)
        if number < 20:
            return ENGLISH[number]
        return ENGLISH_TENS[number // 10 - 2] + (f" {ENGLISH[number % 10]}" if number % 10 else "")

    def bend(self, m: re.Match[str], said: str) -> tuple[str, int]:
        """What is said with the ending or the word for pieces that follows: "১৯৭১-এর", "১০-১২ টি"."""
        if pieces := PIECES.match(m.string, m.end()):
            return said + pieces[0].lstrip(" -"), pieces.end()
        if case := CASE.match(m.string, m.end()):
            return attach(said, case[1] or case[2]), case.end()
        return said, m.end()

    def group(self, digits: str) -> str:
        """A telephone number written in one piece, with the pauses people make."""
        if len(digits) == 11 and digits[0] == "0":
            cuts = [0, 5, 8, 11]
        elif len(digits) == 10:
            cuts = [0, 5, 10]
        else:
            cuts = [*range(0, len(digits) - 1, 4), len(digits)]
        return ", ".join(self.spell(digits[a:b]) for a, b in pairwise(cuts))

    def dialled(self, m: re.Match[str]) -> Said:
        return " ".join({"*": "স্টার", "#": "হ্যাশ"}.get(sign) or self.word(int(sign)) for sign in m[0])

    def phone(self, m: re.Match[str]) -> Said:
        digits = re.sub(r"\D", "", m[0])
        if m[0][0] != "+":
            return ", ".join(self.group(p) if len(p) > 8 else self.spell(p) for p in re.findall(r"\d+", m[0]))
        land = next((land for land in ("880", "91", "1", "971", "966") if digits.startswith(land)), digits[:2])
        rest = digits[len(land) :]
        if land == "880" and len(rest) == 10:
            said = f"{self.spell(rest[:4])}, {self.spell(rest[4:7])}, {self.spell(rest[7:])}"
        else:
            said = self.group(rest)
        return f"প্লাস {self.spell(land)}, {said}"

    def short_call(self, m: re.Match[str]) -> Said:
        text, end = m.string, m.end()
        rescue = (
            len(m[0]) == 3
            and re.compile(" ?(?:[,;।)]|$)").match(text, end)
            and EMERGENCY.search(ahead(text, m.start()))
        )
        if CALL_AFTER.match(text, end) or rescue:
            return self.spell(m[0])
        if not CALL_BEFORE.search(ahead(text, m.start())) or re.fullmatch("(?:19|20)[0-3][0-9]", m[0]):
            return None
        return None if re.compile(rf" ?(?:{COUNTED}|টাকা|{UNIT})").match(text, end) else self.spell(m[0])

    def code(self, m: re.Match[str]) -> Said:
        digits, before = m[0], ahead(m.string, m.start())
        if len(digits) >= 9:
            return None if digits.endswith("00000") else self.group(digits)
        if len(digits) == 5 and (TRAIN_BEFORE.search(before) or TRAIN_AFTER.match(m.string, m.end())):
            return self.spell(digits)
        if COUNT_AFTER.match(m.string, m.end()):
            return self.spell(digits) if digits[0] == "0" else None
        near = before[-50:] + m.string[m.end() : m.end() + 35]
        if 4 <= len(digits) <= 8 and ONCE.search(near) and not re.fullmatch(rf"{YEAR}|\d+000", digits):
            return self.spell(digits)
        # The post codes of India have six digits.
        post = len(digits) == 6 and re.search(rf"(?:[{BENGALI}]-|কলকাতা[ –]*)$", before)
        if post or digits[0] == "0" or (len(digits) >= 4 and (CODE_BEFORE.search(before) or before[-1:] == "#")):
            return self.spell(digits)
        return None

    def grouped(self, m: re.Match[str]) -> Said:
        """An account, a card or a meeting: "৭২৩ ৪৫৬ ৮৮১০"."""
        if not CODE_BEFORE.search(ahead(m.string, m.start())) or COUNT_AFTER.match(m.string, m.end()):
            return None
        return ", ".join(self.spell(part) for part in re.findall(r"\d+", m[0]))

    def old_day(self, day: int) -> str:
        """১লা, ২রা ... ৩১শে."""
        if day < 5:
            return ("পহেলা", "দোসরা", "তেসরা", "চৌঠা")[day - 1]
        return self.word(day) + ("ই" if day < 19 else "ে")

    def day(self, day: int, month: int = 0) -> str:
        return self.old_day(day) if day == 1 or (day, month) in KNOWN_DAYS else self.word(day)

    def month_number(self, name: str) -> int:
        """Of a month in one of its spellings. 0 is a month of another calendar."""
        return next((n for n, month in enumerate(self.language.months, 1) if month[:3] == name[:3]), 0)

    def date(self, m: re.Match[str]) -> Said:
        day, month = int(m["d"]), int(m["mo"])
        if month > 12 >= day:
            day, month = month, day
        if not (1 <= day <= 31 and 1 <= month <= 12):
            return None
        return self.bend(m, f"{self.day(day, month)} {self.language.months[month - 1]} {self.year(int(m['y']))}")

    def day_of_month(self, m: re.Match[str]) -> Said:
        day, name = int(m["d"]), re.compile(MONTH).match(m.string, m.end())[0]
        if not 1 <= day <= 31:
            return None
        month = self.month_number(name)
        said = f"{self.old_day(day) if name == 'বৈশাখ' and day == 25 else self.day(day, month)} "
        if not m["first"]:
            return said
        sign = m["to"].strip()
        between = ", " if sign == "," else " " if sign == "/" else " থেকে "
        return self.day(int(m["first"]), month) + between + said if 1 <= int(m["first"]) <= 31 else None

    def month_first(self, m: re.Match[str]) -> Said:
        """The month may come first: "জুন ২৬, ২০১২"."""
        day = self.day(int(m["d"]), self.month_number(m["name"]))
        return self.bend(m, f"{day} {m['name']} {self.year(int(m['y']))}") if 1 <= int(m["d"]) <= 31 else None

    def year_after_month(self, m: re.Match[str]) -> Said:
        """The year is short in "জুন'২১"."""
        return f" {self.year(int(m[1]))}" if re.search(f"{MONTH}$", ahead(m.string, m.start())) else None

    def english_date(self, m: re.Match[str]) -> Said:
        month = MONTH_NUMBERS[(m["name"] or m["name2"] or m["name3"])[:3].lower()]
        year = m["y"] or m["y2"] or m["y3"]
        said = self.language.months[month - 1] + (f" {self.year(int(year))}" if year else "")
        if m["name3"]:
            return self.bend(m, said)
        day = int(m["d"] or m["d2"])
        return self.bend(m, f"{self.day(day, month)} {said}") if 1 <= day <= 31 else None

    def dotted(self, m: re.Match[str]) -> Said:
        """A version is "১৭.৪.১", "৪৫.০০.০০০০.১২৩" the number of a letter from an office."""
        parts = m[0].split(".")
        if any(len(part) > 1 and part[0] == "0" for part in parts):
            return ", ".join(self.spell(p) if len(p) > 2 or p[0] == "0" else self.num(p) for p in parts)
        return " পয়েন্ট ".join(map(self.num, parts))

    def hundreds(self, m: re.Match[str]) -> Said:
        """News sites of Bangladesh write the time as "১৩০১ ঘণ্টা"."""
        hour, minute = int(m["h"]), int(m["m"])
        if not 1 <= hour <= 23 or not re.search(r"সময়[ :ঃ-]*$", ahead(m.string, m.start())):
            return None
        return f"{self.word(hour)}শো {self.word(minute)} " if minute else f"{self.word(hour)}শো "

    def clock(self, hour: int, minute: int, *, literal: bool = False) -> str:
        """7:30 is "সাড়ে সাতটা", 7:15 "সোয়া সাতটা", 6:45 "পৌনে সাতটা"."""
        hour = 12 if hour in {0, 24} else hour
        if minute in {15, 30, 45} and hour <= 12 and not literal:
            return self.quarters(hour, minute // 15) + "টা"
        return f"{self.word(hour)}টা" + (f" {self.word(minute)} মিনিট" if minute else "")

    def quarters(self, whole: int, part: int) -> str:
        if part == 2:
            return {0: "আধা", 1: "দেড়", 2: "আড়াই"}.get(whole) or f"সাড়ে {self.say(whole)}"
        if part == 1:
            return f"সোয়া {self.say(whole)}" if whole else "সিকি"
        return f"পৌনে {self.say(whole % 12 + 1 if whole == 12 else whole + 1)}"

    def part_of_day(self, half: str | None, hour: int) -> str:
        if not half or hour > 12:
            return ""
        hour = hour % 12 + (12 if half in "Pp" else 0)
        parts = ((4, "রাত"), (6, "ভোর"), (12, "সকাল"), (15, "দুপুর"), (18, "বিকেল"), (20, "সন্ধ্যা"), (24, "রাত"))
        return next(name for end, name in parts if hour < end) + " "

    def time(self, m: re.Match[str]) -> Said:
        text, before = m.string, ahead(m.string, m.start())
        hour, minute, ta = int(m["h"]), int(m["m"]), m["ta"] or ""
        part = PART_BEFORE.search(before)
        plain = not (ta or m["half"] or m["mins"] or m["office"] is not None)
        if m["sep"] == "." and plain:
            ride = (
                re.compile(" ?-?(?:এর|এ) (?:বাস|ট্রেন|ফ্লাইট|লঞ্চ|শো|ক্লাস|লোকাল|মিটিং|শুরু|ছাড়|পৌঁছ)").match(text, m.end())
                or (MEETING.search(before) and re.compile(rf" ?-?(?:এ|এর|থেকে|হতে){END}").match(text, m.end()))
                or self.from_hour_to_hour(m)
            )
            counted = re.compile(rf" ?(?:{UNIT}|{COUNTED}|টাকা|শতাংশ|ডিগ্রি|পয়েন্ট|মিলিয়ন|বিলিয়ন)").match(text, m.end())
            if not (part or ride) or counted or len(m["h"]) + len(m["m"]) < 3:
                return None
        if m["sep"] == ":" and plain and not part and SCRIPTURE.search(before):
            return None
        night = "রাত " if hour in {0, 24} and not (part or m["half"]) else ""
        if not part:
            night += self.part_of_day(m["half"], hour)
        if m["office"] is not None:
            # "১০.৩০ ঘটিকায়" is "সাড়ে দশ ঘটিকায়".
            if minute in {0, 15, 30, 45}:
                said = self.quarters(hour, minute // 15) if minute else self.word(hour)
                return f"{night}{said} ঘটিকা{m['office']}"
            return night + attach(self.clock(hour, minute), {"য়": "এ"}.get(m["office"], m["office"]))
        if m["mins"]:
            said = self.clock(hour, minute, literal=True)
            of = m["of"] or ""
            return night + (said + of if minute else attach(said, {"ে": "এ"}.get(of, of)))
        if m["sec"]:
            seconds = f" {self.word(int(m['sec']))} সেকেন্ড" if int(m["sec"]) else ""
            return night + self.clock(hour, minute, literal=True) + seconds
        if ta:
            case = {"টায়": "এ", "টার": "র", "টাতে": "এ", "টাই": "ই", "টার দিকে": "র"}.get(ta)
            return night + attach(self.clock(hour, minute), case) + (" দিকে" if "দিকে" in ta else "")
        return self.bend(m, night + self.clock(hour, minute))

    def from_hour_to_hour(self, m: re.Match[str]) -> bool:
        """One end of "৯.৩০-১১.০০ টা" or of "৮.৩০ থেকে ৯.৩০ পর্যন্ত ক্লাস"."""
        text, before = m.string, ahead(m.string, m.start())
        to = rf"(?:{DASH}| (?:থেকে|হতে) )"
        first = re.compile(rf"{to}{QUARTER}(?P<till> ?টা| পর্যন্ত)").match(text, m.end())
        till = first or (
            re.search(f"(?<!\\d){QUARTER}{to}$", before) and re.compile("(?P<till> পর্যন্ত)").match(text, m.end())
        )
        if not till or not re.fullmatch(QUARTER, m[0].strip()):
            return False
        return "টা" in till["till"] or bool(OPEN.search(text, max(0, m.start() - 40), m.end() + 40))

    def half_day(self, m: re.Match[str]) -> Said:
        hour = int(m["h"])
        if not 1 <= hour <= 12:
            return None
        part = "" if PART_BEFORE.search(ahead(m.string, m.start())) else self.part_of_day(m["half"], hour)
        return self.bend(m, part + self.clock(hour, 0))

    def dashed_time(self, m: re.Match[str]) -> Said:
        """A time is "বিকেল ৪-৩০ মিনিটে", but "সকাল ৮-১০টা" is a range."""
        hour, minute = int(m["h"]), int(m["m"])
        before = ahead(m.string, m.start())
        part = re.search(rf"{PART} ?$", before) or (m["ta"] and (not minute or HOUR_FROM.search(before)))
        if hour > 12 or not part or (minute <= 12 and m["m"][0] != "0" and not m["mins"]):
            return None
        said = self.clock(hour, minute, literal=bool(m["mins"]))
        if m["mins"]:
            return said + m["of"] if minute else attach(said, {"ে": "এ"}.get(m["of"], m["of"]))
        return attach(said, {"টায়": "এ", "টার": "র"}.get(m["ta"])) if m["ta"] else self.bend(m, said)

    def between_dotted(self, m: re.Match[str]) -> Said:
        after = re.compile(rf"{QUARTER} ?টা").match(m.string, m.end())
        return " থেকে " if after or re.search(rf"{PART} {QUARTER}$", ahead(m.string, m.start())) else None

    def ratio(self, m: re.Match[str]) -> Said:
        a, b = self.num(m["a"]), self.num(m["b"])
        before = ahead(m.string, m.start())
        near = before[-30:] + m.string[m.end() : m.end() + 15]
        to = " ইসটু " if "অনুপাত" in near else " অনুপাত "
        if m["c"]:
            return a + to + b + to + self.num(m["c"])
        if SCRIPTURE.search(before):
            return f"{a}, {b}"
        if a == b or SCORE_BEFORE.search(before) or SCORE_AFTER.match(m.string, m.end()):
            return f"{a} {b}"
        return a + to + b if len(m["a"]) < 3 and len(m["b"]) < 3 else f"{a}, {b}"

    def power(self, m: re.Match[str]) -> Said:
        flat = m["flat"]
        if flat and "." not in m["n"] and not re.search(r"= ?$", ahead(m.string, m.start())):
            return None
        if flat and m["unit"] and re.search("ফুট|ইঞ্চি|সেন্টি|মিলি", UNITS[m["unit"]]):
            return None
        up = flat or m["up"]
        said = f"{self.num(m['n'])} গুণ দশের ঘাত {'' if up[0].isdigit() else 'মাইনাস '}{self.num(up.lstrip('-−–'))}"
        return self.bend(m, f"{said} {UNITS[m['unit']]}") if m["unit"] else said

    def size(self, m: re.Match[str]) -> Said:
        times = not m["unit"] and re.search(r"= ?$", ahead(m.string, m.start()))
        said = (" গুণ " if times else " বাই ").join(
            self.num(n) for n in re.findall(NUM, m[0][: m.start("unit") - m.start()] if m["unit"] else m[0])
        )
        return self.bend(m, f"{said} {UNITS[m['unit']]}") if m["unit"] else said

    def on_the_map(self, m: re.Match[str]) -> Said:
        said = f"{self.num(m[1])} ডিগ্রি {self.num(m[2])} মিনিট"
        return f"{said} {self.num(m[3])} সেকেন্ড" if m[3] else said

    def inch(self, m: re.Match[str]) -> Said:
        """A quote that closes one opened before is no inch."""
        before = ahead(m.string, m.start())
        opened = len(re.findall(r'(?<!\d)"', before)) % 2 or before.rfind("“") > before.rfind("”")
        return None if opened else " ইঞ্চি"

    def money(self, m: re.Match[str]) -> Said:
        coin, named = COINS.get(m["coin"]) or m["coin"], m.groupdict()
        if re.compile(r" ?\([^)\n]{1,80}\) ?টাকা").match(m.string, m.end()):
            # The word for the money comes after the words in the brackets.
            return self.num(m["n"])
        big = BIG.get(named.get("big") or "", "")
        first = f"{self.num(named['n0'])} থেকে " if named.get("n0") else ""
        whole, _, part = m["n"].replace(",", "").partition(".")
        if len(part) == 2 and not big:
            small = {"টাকা": "পয়সা", "পাউন্ড": "পেন্স"}.get(coin, "সেন্ট")
            said = f"{first}{self.say(int(whole))} {coin}" + (f" {self.say(int(part))} {small}" if int(part) else "")
        else:
            said = f"{first}{self.num(m['n'])} {big + ' ' if big else ''}{coin}"
        return self.bend(m, said)

    def pairs(self, m: re.Match[str]) -> Said:
        """Pages "১০১-২০০,২০১-৩০০" go up, the sets "৬-৪, ৩-৬" go up and down."""
        parts = [re.split("[-–]", part) for part in re.split(", ?", m[0])]
        two = [part for part in parts if len(part) > 1]
        if len(two) < 2:
            return None
        if any(re.fullmatch(YEAR, part[0]) for part in two):
            return None
        up = all(int(a) < int(b) for a, b in two)
        small = all(len(number) < 3 for part in parts for number in part)
        if small and (not up or SCORE_AFTER.match(m.string, m.end())):
            return ", ".join(" ".join(map(self.num, part)) for part in parts)
        if not up or not re.search(r",\d", m[0]):
            return None
        return ", ".join(" থেকে ".join(map(self.num, part)) for part in parts)

    def range(self, m: re.Match[str]) -> Said:
        a, b, text = m["a"], m["b"], m.string
        before, said = ahead(text, m.start()), f"{self.num(a)} {self.num(b)}"
        low, high = float(a.replace(",", "")), float(b.replace(",", ""))
        if m["unit"]:
            percent = " শতাংশ" if m["percent"] else ""
            between = " " if high == low + 1 <= 10 and not percent and m["unit"] != "%" else " থেকে "
            return self.bend(m, f"{self.num(a)}{percent}{between}{self.num(b)} {UNITS[m['unit']]}")
        played = len(a) == len(b) == 1 and SPORT.search(text, max(0, m.start() - 60), m.end() + 40)
        if (
            SCORE_AFTER.match(text, m.end())
            or (len(a) < 3 and len(b) < 3 and SCORE_BEFORE.search(before))
            or (played and not NOT_SCORED.match(text, m.end()))
        ):
            return self.bend(m, said) if re.compile("[- ]?তে").match(text, m.end()) else said
        if ADDRESS.search(before) or re.compile(r"[-–]\d").match(text, m.end()):
            return said
        if re.fullmatch(YEAR, a) and re.fullmatch(r"\d\d", b):
            return self.bend(
                m, f"{self.year(int(a))}{' ' if (int(a) + 1) % 100 == int(b) else ' থেকে '}{self.word(int(b))}"
            )
        if re.fullmatch(YEAR, a) and re.fullmatch(YEAR, b) and low < high and not MANY.match(text, m.end()):
            return self.bend(m, f"{self.year(int(a))} থেকে {self.year(int(b))}")
        hours = low > high and high <= 12 and re.compile(" ?(?:টা|টে)").match(text, m.end())
        if low >= high and not hours:
            return said
        if high == low + 1 <= 10 and re.compile(f" ?{COUNTED}").match(text, m.end()):
            return self.bend(m, said)
        return said if a == "0" and high < 10 else self.bend(m, f"{self.num(a)} থেকে {self.num(b)}")

    def slashed(self, m: re.Match[str]) -> Said:
        """A day may be "২৫/১২", a part "৩/৪", about so many "৪/৫ জন", a mark "৮৫/১০০", an address "১২/৫"."""
        a, b, text, end = int(m["a"]), int(m["b"]), m.string, m.end()
        before = ahead(text, m.start())
        by = f"{self.num(m['a'])} বাই {self.num(m['b'])}"
        if (a, b) == (24, 7):
            return "চব্বিশ ঘণ্টা সাত দিন"
        if (a, b) == (9, 11) and re.compile("(?:[- ]?এর)? ?(?:হামলা|সন্ত্রাস|ঘটনা|পরবর্তী)").match(text, end):
            return "নাইন ইলেভেন"
        if a > 99 < b and (LAW_AFTER.match(text, end) or re.search("ধারা ?$", before)):
            return self.bend(m, f"{self.num(m['a'])}, {self.num(m['b'])}")
        if ADDRESS.search(before):
            return by
        if b <= 10 < a and CRICKET.search(text, max(0, m.start() - 80), end + 80):
            return f"{self.word(b)} উইকেটে {self.say(a)}"
        if a <= 10 < b and re.search("বোলিং|বোলার|ওভার|ইনিংস", text[max(0, m.start() - 30) : end + 30]):
            return f"{self.say(b)} রানে {self.word(a)} উইকেট"
        if re.fullmatch(YEAR, m["a"]) and len(m["b"]) == 2:
            return f"{self.year(a)} {self.word(b)}"
        if (a, b) == (2, 1) and re.compile(f" ?{COUNTED}").match(text, end):
            return "দুই এক"
        portion = PORTION.match(text, end)
        if (
            a < b <= max(a + 5, 2 * a)
            and re.compile(f" ?{COUNTED}").match(text, end)
            and not (b <= 4 and portion and a != 2)
        ):
            return self.bend(m, f"{self.say(a)} {self.say(b)}")
        if a < b and portion:
            some = {(1, 2): "আধা", (1, 4): "সিকি", (3, 4): "পৌনে এক"}
            return some.get((a, b)) or f"{self.say(b)} ভাগের {self.say(a)} ভাগ"
        if a < b and re.compile(" ?(?:অংশ|ভাগ)").match(text, end):
            return f"{self.say(b)} ভাগের {self.say(a)}"
        marked = MARK_BEFORE.search(before) or MARK_AFTER.match(text, end)
        if a <= b and (b in {50, 100} or (marked and b in {5, 10, 20, 25, 30, 40})):
            return f"{attach(self.say(b), 'এ')} {self.say(a)}"
        if STREET_AFTER.match(text, end):
            return by
        dated = a > 12 or DATE_BEFORE.search(before) or DATE_AFTER.match(text, end) or "0" in {m["a"][0], m["b"][0]}
        if 1 <= a <= 31 and 1 <= b <= 12 and dated:
            return self.bend(m, f"{self.day(a, b)} {self.language.months[b - 1]}")
        return f"{self.word(b)} ভাগের {self.word(a)} ভাগ" if 0 < a < b <= 4 else by

    def memo(self, m: re.Match[str]) -> Said:
        if not re.search("(?:স্মারক|সূত্র|নথি|পত্র)[^।\\d]{0,12}$", ahead(m.string, m.start())):
            return None
        a, b, c = (self.spell(part) if part[0] == "0" else self.num(part) for part in m.groups())
        return f"{a} ডট {b} বাই {c}"

    def ordinal(self, number: int, ending: str) -> str:
        if 1 <= number <= (10 if ending == "তম" else 21):
            return ORDINALS[number - 1]
        return f"{self.say(number)}তম"

    def model(self, m: re.Match[str]) -> Said:
        """English numbers are in "A4" and "Win2K8", a year is in "Exam-2011"."""
        if m[0] in UNITS and re.search(r"\d ?$", ahead(m.string, m.start())):
            return None
        parts = re.findall(r"[A-Za-z]+|\d+", m[0])
        said = (
            p if p.isalpha() else self.year(int(p)) if re.fullmatch(r"(?:19|20)\d\d", p) else self.english(p)
            for p in parts
        )
        return self.bend(m, " ".join(said))

    def plus_or_minus(self, m: re.Match[str]) -> Said:
        """B+ of blood is "B পজিটিভ", A+ at school "A প্লাস"."""
        blood = BLOOD.search(m.string, max(0, m.start() - 80), m.end() + 80)
        if m[2] == "+":
            return f"{m[1]} {'পজিটিভ' if blood else 'প্লাস'}"
        return f"{m[1]} নেগেটিভ" if blood else None

    def school_class(self, m: re.Match[str]) -> Said:
        if not m["n2"]:
            return self.bend(m, f" {self.english(m['n'])}")
        between = " থেকে " if m["to"].strip() in "-–—~" else m["to"]
        return self.bend(m, f" {self.english(m['n'])}{between}{self.english(m['n2'])}")

    def roman(self, m: re.Match[str]) -> Said:
        def one(digits: str) -> str:
            number = from_roman(digits)
            return (
                self.english(str(number))
                if m["w"].isascii() or m["w"] in {"ক্লাস", "পার্ট", "ফেজ", "টাইপ"}
                else self.word(number)
            )

        said = f"{m['w']} {one(m['r'])}"
        if not m["r2"]:
            return self.bend(m, said)
        between = " থেকে " if m["to"].strip() in "-–—~" else m["to"]
        return self.bend(m, said + between + one(m["r2"]))

    def sum(self, m: re.Match[str]) -> Said:
        if not re.search(r"[+=÷*×]", m[0]):
            return None
        words = re.findall(r"\d+(?:\.\d+)?|[^\s\d]", m[0])
        return " ".join(self.num(w) if w[0].isdigit() else SUMS.get(w, "গুণ") for w in words)

    def metres_or_minutes(self, m: re.Match[str]) -> Said:
        after = re.split("[,;।]", m.string[m.end() : m.end() + 25])[0]
        near = re.split("[,;।]", ahead(m.string, m.start())[-25:])[-1] + m[0] + after
        minutes = m["unit"] != "মি." if not re.search(LASTS, near) else True
        if re.search(LONG, near) or int(m["n"]) > 90:
            minutes = False
        return self.bend(m, f"{self.num(m['n'])} {'মিনিট' if minutes else 'মিটার'}")

    def unit(self, m: re.Match[str]) -> Said:
        if m["unit"] == "মিলি" and re.compile(" ?-?(?:লিটার|মিটার|গ্রাম|সেকেন্ড)").match(m.string, m.end()):
            return None
        big = f" {m['big']}" if m["big"] else ""
        plus = " প্লাস" if m["plus"] else ""
        return self.bend(m, f"{'মাইনাস ' if m['sign'] else ''}{self.num(m['n'])}{plus}{big} {UNITS[m['unit']]}")

    def pieces(self, m: re.Match[str]) -> Said:
        number, word = int(m["n"]), m["w"]
        if number == 2 and word.startswith(("টি", "টো", "টে")):
            return "দু" + word.replace("টে", "টো", 1)
        # "ছয়জন", but "তিনশো ত্রিশ জন".
        gap = " " if word == "জন" and (number > 99 or m["gap"] == " ") else ""
        return self.num(m["n"]) + gap + word

    def per(self, m: re.Match[str]) -> Said:
        priced = re.search(
            rf"(?:\d|টাকা|tk|TK|Tk|৳|/-|{either(u for u in UNITS if len(u) > 1)}) ?$", ahead(m.string, m.start())
        )
        return f" প্রতি {PER[m[1]]}" if priced else None

    def comma(self, m: re.Match[str]) -> Said:
        """A list such as "১,২,৩", or a comma that lost its space. "১,২৫,০০০" is one number."""
        run = (
            re.search(r"[\d,]*$", ahead(m.string, m.start()))[0]
            + re.compile(r",[\d,]{0,60}\d").match(m.string, m.start())[0]
        )
        return None if re.fullmatch(NUM, run) else ", "

    def minus(self, m: re.Match[str]) -> Said:
        cold = re.search("তাপমাত্রা|ডিগ্রি|মাইনাস|পাওয়ার|°", m.string[max(0, m.start() - 60) : m.end() + 20])
        return "মাইনাস " if cold or m[0] == "−" else None

    def dash(self, m: re.Match[str]) -> Said:
        before = ahead(m.string, m.start())
        dates = re.search(f"{MONTH}$", before) and re.compile(rf"\d\d? ?{MONTH}").match(m.string, m.end())
        counted = dates or re.search(r"\d ?(?:টাকা|কেজি|লাখ|হাজার|কোটি|মিনিট|দিন|বছর|মাস|সাল|কিমি|ফুট|জন)$", before)
        return " থেকে " if counted else " "

    def more_or_less(self, m: re.Match[str]) -> Said:
        said = self.num(m["n"]) + (f" {UNITS.get(m['unit'], m['unit'])}" if m["unit"] else "")
        return f"{attach(said, 'এর')} {'বেশি' if m['sign'] in '>≥' else 'কম'}"

    def plain(self, m: re.Match[str]) -> Said:
        text = m["n"]
        if re.fullmatch(r"1[1-9]\d\d", text) and not MANY.match(m.string, m.end()):
            return self.bend(m, self.year(int(text)))
        return self.bend(m, self.num(text))
