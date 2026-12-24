"""Cantonese as in Hong Kong, spoken or formal: "蚊" or "元", "號" or "日" go by the words of the text around them."""

import json
import re
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer.rules import Found, ahead
from mimvox_normalizer.steps import Steps
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from collections.abc import Iterable

    from mimvox_normalizer.steps import Step

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
UNITS, EACH, MONEY, SHORTS = DATA["units"], DATA["each"], DATA["money"], DATA["shorts"]
DIGITS = "零一二三四五六七八九"
S = " ?"
HAN = "[\u4e00-\u9fff]"
# A number, a range, and what may not stand before a number.
N = r"(?:\d{1,3}(?:,\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?)"
YEAR = r"(?:19|20)\d\d"
TO = r" ?[-–—~～至到] ?"
A = r"(?<![A-Za-z0-9])(?<!\d[.,:/])"
BIG = (
    rf"(?:{S}(?:百萬|千萬|[百千萬億万亿]億?|[kKM](?![A-Za-z]))|{S}[mb]il(?:lion)?(?![A-Za-z])|{S}bn(?![A-Za-z])"
    r"|[幾餘][百千萬億]*|多(?:[百千萬億]+|(?=[元蚊])))"
)


def either(words: Iterable[str]) -> str:
    return "(?:" + "|".join(re.escape(word) for word in sorted(words, key=len, reverse=True)) + ")"


UNIT = either(UNITS) + r"(?:(?<=[\"”″])|(?![A-Za-z0-9²³]))"
PLAIN_UNIT = r"(?:km|KM|cm|CM|mm|kg|KG|ml|mL|mg|lbs?|oz|sqft|hrs?|mins?|sec|pcs)(?![A-Za-z0-9])"
COIN = either(MONEY)
COIN_WORD = "(?:日圓|日元|港元|港幣|港紙|美元|美金|人民幣|新?台幣|歐元|英鎊|[元蚊])"
PER = (
    r"(?:\d{1,3} ?)?(?:位|人|個月|個鐘|個|月|晚|日|天|年|小時|時|分鐘|秒|次|份|件|包|公斤|斤|磅|呎|平方呎|平方米"
    r"|平方公里|堂|支|枝|盒|樽|杯|張|隻|程|打|套|對|間|籠|碗|碟|條|罐|桶|箱|本|節|課|組|家庭|戶|房|車|枱|座位"
    r"|鍋|煲|客|粒|舊|片|串|kg|KG|hr|hour|h|min|sqft|m2|m²|m3|m³|km|L|ml|lb|100g|100ml|month|day|night|person|head"
    r"|year|pc|set|s|m)(?![A-Za-z0-9])"
)
WEEK = dict(zip(("mon", "tue", "wed", "thu", "fri", "sat", "sun"), "一二三四五六日", strict=True))
WEEKDAY = r"(?:Mon|Tues?|Wed|Thu(?:rs?)?|Fri|Sat|Sun|MON|TUE|WED|THU|FRI|SAT|SUN)"
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
MONTH = (
    r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?"
    r"|Nov(?:ember)?|Dec(?:ember)?|JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)"
)
HALF_DAY = r"(?: ?([aApP])\.?[mM]\.?(?![A-Za-z0-9]))"
# Words of spoken Cantonese; a text without them is formal Chinese.
SPOKEN = re.compile(
    r"[嘅喺咗唔啲佢冇嘢咁嗰哋乜嚟噉啱諗俾畀攞瞓揾搵嗌攰咩啦喎囉㗎吖呀喇蚊嘥孭]|係|呢[件個隻間張部條款排陣次枝支杯區]"
    r"|聽日|琴日|尋日|而家|今日先|幾多|邊度|今朝|今晚|有冇|好貴|好平"
)
# What is counted right after a number, so the number is no year, no code and no score.
COUNTED = re.compile(
    r" ?(?:[個人名位元蚊塊件間架部輛次條隻噸米呎吋斤克分秒平公厘毫里倍票場套戶張本篇多幾餘萬億支歲宗項點份枝樽粒度"
    r"家層頁字天棵款尺磅對杯碗升箱盒包小聲步段班席把座伙股單瓦卡種幅期幢棟匹隊个块间页层万亿条张岁欄]"
    r"|(?:星期|禮拜|週|周)(?![一二三四五六日])|日(?!韓|本|圓?券)|美[元金]|港[元幣紙]|英[鎊呎里磅吋寸]|歐元|[A-Za-z%°$€£])"
)
# Before these 2 is a name, before other words it is "兩".
NAMED_AFTER = re.compile(
    r" ?(?:月|號|号|樓|楼|期|級|年[級级班]|手|線|座|班|折|等|維|進制|胎|奶|區|字"
    r"|[至到或比同和與及的係是嘅都亦也就又再先仲而但]"
    r"|代|戰|審|段|度(?:空間|創作)|甲|乙|環|輪|路|組|單元|室|對\d|合[一1]"
    r"|人(?:餐|世界|房|套餐|份|同行|前|組|床|車|行)|元論|世紀|世(?!界)|加|減|乘|除|點\d|線城|流|送|仔(?!女)|百)"
)
NAMED_BEFORE = re.compile(r"(?:第|(?<!個)(?:星期|禮拜)|[週周初負升老於號型小中高大對》]|[A-Za-z\d][ -]?|[+=×÷-] ?)$")
CODE = re.compile(
    r"(?i)(?:驗證碼|密碼|編號|號碼|帳號|賬號|帳戶|賬戶|戶口|代碼|代號|股號|單號|尾號|尾數|尾|身份證|郵編|郵政編碼|車牌"
    r"|護照|會員|學號|內線|內綫|提取碼|取件碼|識別碼|序號|檔案|熱線|電話|(?:或|可|請|致)電|打俾|打|call|tel|ref|otp|pin|code"
    r"|password|pw|order|no\.?|id|a/c|account|轉數快|fps|whatsapp|wtsapp|聯絡|查詢|撥|傳真|fax|直線|防騙易|sms至?|信用卡|型號"
    r"|案件|備忘錄)(?:[^\d\n。！？!?,，]){0,8}$"
)
CALL = re.compile(r"(?i)(?:電話|致電|打|聯絡|查詢|whatsapp|call|tel)[^\d]{0,10}$")
ROUTE_BEFORE = re.compile(r"(?:(?:搭|坐|轉乘|轉)(?:巴士|小巴)?|巴士|小巴|Room|Rm\.?|Flat|room) ?$")
ROUTE_AFTER = re.compile(
    r" ?(?:室|號室|號房|號?[舖鋪]|號單位|房(?!間)|號?巴士|號(?:小巴|車|線|專線)|線|號機|航班|班機)"
)
SCORE = re.compile(
    r"(?:比數|比分|贏|輸|擊敗|打和|和|勝|負|敗|領先|落後|大勝|險勝|反勝|挫|全場|半場|賽果|淨勝|總比數|波膽|score|局|盤)"
    r"[^。！？!?\n]{0,14}$"
)
VERSUS = re.compile(r"[聯隊城賽球盃波][^。\n\d]{0,20}(?:對|vs\.?) ?[^\d\s，。、]{2,8} ?$")
SCORE_AFTER = re.compile(r" ?(?:贏|擊敗|勝|負|輸|不敵|領先|落後|大勝|險勝|打和|反勝|挫|力克|小勝|絕殺|淘汰)")
RATED = re.compile(r"(?:評分|得分|(?i:rating|rate)|評價|打分|畀|俾)[^\d]{0,4}$")
# Lists of messages write the day like this: "18-12-20 15:46".
CLOCK_NEXT = r"(?= [0-2]?\d:[0-5]\d)"
PART = re.compile(
    r" ?(?:[個杯匙磅斤碗條隻份茶湯人時塊包樽罐薪半呎吋成]|小匙|大匙|量匙|[嘅的]|以上|以下|左右|價|cup|tsp|tbsp|kg|lb"
    r"|反對|贊成|同意|支持|時間|票|議員|多數|業主|居民|市民|受訪|員工|學生|公司|香港|收入|人口|面積|未|已)(?!號)"
)
PART_BEFORE = re.compile(
    r"(?:得返|得|食少|少|剩返|剩|剩低|只有|佔|近|約|超過|少過|多過|食咗|用咗|減|減少|減少了|增加|增加了|飲咗|切|不足|不到|逾"
    r"|大約|大概|分之|即|每人|過咗|少咗|多咗|差唔多) ?$"
)
# "仲有1/3" is a third; "有12/25" is not.
SMALL_PART_BEFORE = re.compile(r"(?:有|完成|完成咗|做咗|做好|讀咗|睇咗|行咗|寫咗) ?$")
DATE_NEAR = re.compile(
    r"(?:日期|日子|截止|生日|由|於|date|Date|星期.|禮拜.|限期|今日|聽日|出發|入伙|開售)[ :：係是(（]*$"
)
DAY_NAMED = re.compile(r"(?:日期|日子|截止|生日|限期|出發|入伙|開售|星期.|禮拜.)[ :：係是(（]*$")
DAY_PART = re.compile(
    r"(?:上午|下午|晚上|夜晚|今晚|今朝|朝早|朝|早上|下晝|凌晨|中午|晏晝|傍晚|晚|早|夜|晏|正午|半夜) ?$"
)
PRICE = re.compile(
    r"(?:[賣要收價約近共畀俾使用洗得賺蝕加減付找超過多少跌升]|大概|大約|大概係|價錢|盛惠|埋單|原價|現價|特價|只需|僅"
    r"|至少|成|人工)[:：]? ?$"
)
BOOK = re.compile(
    r"(?:福音|[前後]書|詩篇|箴言|傳道書|創世記|出埃及記|申命記|啟示錄|使徒行傳|馬太|馬可|路加|約翰|羅馬書|以弗所書|腓立比書"
    r"|希伯來書|以賽亞書|耶利米書) ?$"
)
PAGES_NEAR = re.compile(r"(?:頁|課文|功課|書|作業|練習|參閱|參考|見|睇|教材)[^\d。！？\n]{0,8}$")
SHARES = re.compile(r"股|升|跌|收報|騰訊|滙|匯|港交所|阿里|友邦|上市")
GAMES = re.compile(r"遊戲|主機|電玩|PS\d|Xbox|任天堂")
STORMS = re.compile(r"颱風|熱帶(?:風暴|氣旋|低氣壓)|JTWC")
# Makers whose models have numbers: "波音737".
MAKER = re.compile(
    r"(?:波音|空中巴士|空巴|寶馬|平治|保時捷|凌志|富豪|標緻|法拉利|林寶堅尼|安橋|佳能|尼康|索尼|諾基亞) ?$"
)
TIME_BEFORE = re.compile(
    r"(?:時間 ?[:：]?|上午|下午|晚上|夜晚|今晚|聽晚|尋晚|琴晚|今朝|朝早|早上|下晝|凌晨|中午|晏晝|傍晚) ?$"
)
MEETING = re.compile(r" ?(?:開會|集合|見(?!頂|底|證|效)|出發|開門|開波|開場|放工|返工|起飛)")
QUOTED = re.compile(r"股|收報|恒指|恆指|指數")
MAINLAND = re.compile(r"人民幣|內地|深圳|淘寶|微信|大陸|支付寶|國內|拼多多|北京|上海|廣州|珠海|小紅書|京東")
SHORT = (
    rf"(?<![A-Za-z\d_.@/&'-]){either(SHORTS)}(?![A-Za-z0-9@&'/]|\.[A-Za-z]|-[A-Za-z])"
    r"|(?<![A-Za-z.])(?:Mr|Dr)\.(?=[A-Z])"
)
# "嘅" and others as typed without the sign: "o既", "0既".
MOUTH = {"既": "嘅", "地": "哋", "黎": "嚟", "野": "嘢", "係": "喺", "的": "啲", "者": "啫", "向": "喺", "徂": "咗"}
MOUTH |= {"個": "嗰", "依": "咦", "甘": "咁", "岩": "啱"}
SIGNS = {"+": "加", "＋": "加", "=": "等於", "×": "乘", "÷": "除", "-": "減", "x": "乘", "X": "乘", "*": "乘"}
# Hong Kong says these numbers in English after English words.
ENGLISH = [
    "zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
    "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen", "twenty",
]  # fmt: skip
FLOORS = {"G": "地下", "UG": "地下高層", "LG": "地下低層", "M": "閣樓", "R": "天台", "B": "地庫"}
PARTS = {"½": "二分之一", "⅓": "三分之一", "⅔": "三分之二", "¼": "四分之一", "¾": "四分之三"}
SITE = (
    r"(?<![\w/.-])(?a:[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*)\.(?:com|hk|org|net|gov|edu|io|co|tv|me|jp|cn|pdf|docx?|xlsx?|jpg"
    r"|png|mp[34]|zip)(?:\.[a-z]{2})?(?:/[^\s\u3000-\u9fff，。）)]*)?(?![A-Za-z0-9])|(?<![A-Za-z\d_])@[A-Za-z_][A-Za-z\d_.]+"
)
MAIL = re.compile(rf"(?:(?<=({HAN}))|(?<![\w.+-]))((?a:[\w.+-]+@[\w-]+(?:\.[\w-]+)+))(?=({HAN})?)")
Place = re.Match[str]


@lru_cache(maxsize=4)
def spoken_text(text: str) -> bool:
    return SPOKEN.search(text) is not None


def spoken(m: Place) -> bool:
    return spoken_text(m.string)


def before(m: Place) -> str:
    return ahead(m.string, m.start())


def after(m: Place) -> str:
    return m.string[m.end() : m.end() + 24]


def near(m: Place, what: re.Pattern[str]) -> bool:
    return what.search(m.string, max(0, m.start() - 200), m.end() + 200) is not None


def digits(text: str) -> str:
    return "".join(DIGITS[int(d)] for d in text if d.isdigit())


def is_day(day: str, month: str) -> bool:
    return 1 <= int(day) <= 31 and 1 <= int(month) <= 12


def day_first(one: str, two: str) -> tuple[int, int] | None:
    """The day and the month. Hong Kong writes the day first; "12/25" can only be the other way round."""
    if is_day(one, two):
        return int(one), int(two)
    return (int(two), int(one)) if is_day(two, one) else None


def year(text: str) -> str:
    if len(text) == 4:
        return digits(text)
    return digits(("20" if int(text) < 40 else "19") + text)


def day_word(m: Place) -> str:
    return "號" if spoken(m) else "日"


def half_day(hour: int, sign: str | None, m: Place) -> str:
    """The words for am and pm; none when the sentence already says the time of the day."""
    if not sign or DAY_PART.search(before(m)):
        return ""
    talk = spoken(m)
    if sign in "aA":
        return "凌晨" if hour == 12 or hour < 5 else "朝早" if talk else "上午"
    if hour == 12:
        return "中午"
    if hour == 6 and talk:
        return "傍晚"
    return ("夜晚" if talk else "晚上") if 7 <= hour <= 11 else "下晝" if talk else "下午"


class Rules(Steps):
    spaced = False
    signs = str.maketrans("０１２３４５６７８９％＄＋￥", "0123456789%$+¥")

    def prepare(self, text: str) -> str:
        """An address of mail gets spaces, or the characters beside it count as a part of it."""
        text = re.sub(r"(?<=\d)：(?=\d)", ":", super().prepare(text))
        text = re.sub(r"(?<=\d)[─―－−](?=\d)", "-", re.sub(r"(?<=\d)／(?=\d)", "/", text))
        text = re.sub(r"(?<=\d) : (?=[0-5]\d(?!\d))", ":", text)
        return MAIL.sub(lambda m: " " * bool(m[1]) + m[2] + " " * bool(m[3]), text) if "@" in text else text

    def fixed(self, text: str) -> list[Found]:
        """The places that change. "星期五11:00" needs a pause, or it is heard as fifty-one."""
        return [
            place._replace(said=f"，{place.said}")
            if text[place.start - 1 : place.start] in set(DIGITS[1:] + "十") and place.said[0] in DIGITS + "十兩"
            else place
            for place in super().fixed(text)
            if place.said.strip() != text[place.start : place.end]
        ]

    # Numbers.

    def whole(self, number: int) -> str:
        """Unicode's words, but "萬億" for its "兆", which is a million too."""
        if number >= 10**16:
            return digits(str(number))
        if number >= 10**12:
            high, rest = divmod(number, 10**8)
            return self.whole(high) + "億" + (("零" if rest < 10**7 else "") + self.whole(rest) if rest else "")
        return self.count(number, "%spellout-numbering")

    def neighbours(self, m: Place) -> str | None:
        """The words "兩三" for "2,3" before "個月"."""
        one, two = int(m[1]), int(m[2])
        first = "兩" if one == 2 else DIGITS[one]
        return f"{first}{'兩' if two == 2 else DIGITS[two]}" if two == one + 1 else None

    def number(self, text: str) -> str:
        whole, _, decimals = text.replace(",", "").partition(".")
        said = digits(whole) if len(whole) > 1 and whole[0] == "0" else self.whole(int(whole))
        return said + (f"點{digits(decimals)}" if decimals else "")

    def counted(self, text: str, behind: str = "", front: str = "") -> str:
        """A number before the thing it counts: "兩件", but "二樓"."""
        if text != "2" or not re.match(f" ?{HAN}", behind):
            return self.number(text)
        if re.search(r"[分供每共]$", front) and re.match(r"[期組隊班座段]", behind):
            return "兩"
        if not NAMED_AFTER.match(behind) and not NAMED_BEFORE.search(front):
            return "兩"
        return "二"

    def scaled(self, text: str, scale: str | None) -> str:
        """A number with a short scale: "20k", "1.5M", "680萬"."""
        scale = (scale or "").strip()
        if zeros := {"k": 3, "m": 6, "b": 9}.get(scale[:1].lower()):
            value = Decimal(text.replace(",", "")) * 10**zeros
            return self.whole(int(value)) if value == int(value) else self.number(str(value.normalize()))
        if text == "2" and scale and scale[0] != "百":
            return "兩" + scale
        return self.number(text) + scale

    def listed(self, text: str, sign: str, word: str) -> str:
        return word.join(self.number(part.strip()) for part in re.split(sign, text))

    def code_or_number(self, text: str) -> str:
        return digits(text) if len(text) > 2 else self.number(text)

    # Money.

    def cash(self, text: str, scale: str | None, coin: str, m: Place) -> str:
        kind, talk = MONEY[coin], spoken(m)
        if not scale and "." in text:
            text = re.sub(r"\.0+$|(?<=\.\d)0$", "", text)
        if kind == "¥":
            kind = "人" if near(m, MAINLAND) else "日圓"
        said = "兩" if text == "2" and not scale else self.scaled(text, scale)
        if kind not in {"$", "港", "人", "台"}:
            return said + ("美金" if kind == "美元" and talk else kind)
        if kind == "港" and not talk:
            return f"{said}港元"
        front = {"$": "", "港": "港幣", "人": "人民幣", "台": "新台幣"}[kind]
        if before(m).rstrip().endswith((front or "-", "港幣", "人民幣")):
            front = ""
        whole, _, cents = text.replace(",", "").partition(".")
        if not scale and len(cents) == 1 and kind in "$港":
            amount = "兩" if whole == "2" else self.number(whole)
            tenth = "兩" if cents == "2" and talk else DIGITS[int(cents)]
            if not talk:
                return said + "元" if near(m, QUOTED) or whole == "0" else f"{amount}元{tenth}角"
            if not int(whole):
                return f"{front}{tenth}毫"
            return f"{front}{amount}個{'半' if cents == '5' else DIGITS[int(cents)]}"
        return front + said + ("蚊" if talk else "元")

    def each(self, m: Place, said: str) -> str:
        """The amount for one thing goes after it: "每位三百蚊"."""
        front, one = before(m), m["per"].strip()
        if m[0].endswith("km/h") and m[0][0] == "0":
            return f"時速{said}"
        number, word = re.fullmatch(r"(\d*) ?(.+)", one).groups()
        word = EACH.get(one) or (self.counted(number, word) if number else "") + EACH.get(word, UNITS.get(word, word))
        return said if re.search(rf"(?:每|時速|每{re.escape(word)}) ?$", front) else f"每{word}{said}"

    def money(self, m: Place) -> str:
        coin, scale, second = m["coin"], m["scale"], m["second"]
        if len(m["word"] or "") > 1 and not second:
            return self.scaled(m["n"], scale) + m["word"]
        said = self.cash(m["n"], scale, coin, m)
        if second:
            if not scale and m["scale2"] and Decimal(m["n"].replace(",", "")) < 1000:
                scale = m["scale2"]
            front = "港幣" if MONEY[coin] == "港" and spoken(m) else ""
            said = front + self.scaled(m["n"], scale) + "至"
            said += self.cash(second, m["scale2"], coin, m).removeprefix("港幣")
        if m["minus"]:
            said = f"負{said}"
        return self.each(m, said) if m["per"] else said

    def money_after(self, m: Place) -> str:
        said = self.cash(m["n"], m["scale"], m["coin"], m)
        if m["first"]:
            front = "港幣" if said.startswith("港幣") else ""
            said = f"{front}{self.number(m['first'])}至{said.removeprefix('港幣')}"
        return self.each(m, said) if m["per"] else said

    def money_about(self, m: Place) -> str:
        return self.whole(int(m[2].replace(",", "")) * 10 ** len(m[3])) + "幾" + ("蚊" if spoken(m) else "元")

    def dialled(self, m: Place) -> str:
        return "".join({"*": "星號", "#": "井號"}.get(sign) or digits(sign) for sign in m[0])

    def rated(self, m: Place) -> str | tuple[str, int] | None:
        """The words "五分之四點七" for a mark: "評分：4.7/5"."""
        if m[2] not in {"5", "10", "100"} or Decimal(m[1]) > int(m[2]):
            return None
        if not RATED.search(before(m)) and not re.match(r" ?(?:分(?!鐘)|星|stars?)", after(m)):
            return None
        points = re.match(r" ?分(?!鐘)", after(m))
        return f"{self.number(m[2])}分之{self.number(m[1])}", m.end() + (points.end() if points else 0)

    def decade(self, m: Place) -> str | None:
        """The words "九十年代" for "90s", which may be seconds after "約" or "限時"."""
        return None if re.search(r"[約時需內用錄每] ?$", before(m)) else f"{self.number(m[1])}年代"

    def lawsuit(self, m: Place) -> str:
        """The number of a case at court: "FACV 1/2020" is the first one of 2020."""
        return f"{m[1]} {digits(m[3])}年第{self.number(m[2])}號"

    # Dates.

    def date(self, m: Place) -> str | None:
        """A day with its year in digits, in any order."""
        order = day_first(m["d"], m["m"])
        if not order or (len(m["y"]) == 4 and m.start("y") < m.start("d") and not is_day(m["d"], m["m"])):
            return None
        return f"{year(m['y'])}年{self.whole(order[1])}月{self.whole(order[0])}日"

    def day(self, order: tuple[int, int], m: Place) -> str:
        return f"{self.whole(order[1])}月{self.whole(order[0])}{day_word(m)}"

    def slash(self, m: Place) -> str | None:
        """A day and a month, or a part of something."""
        if m[2] == "100":
            return f"百分之{self.number(m[1])}"
        one, two = int(m[1]), int(m[2])
        behind, front = after(m), before(m)
        part = f"{self.whole(two)}分之{self.whole(one)}"
        if 0 < one < two and not re.match(r" ?[日月年]", behind):
            small = two <= 10 and SMALL_PART_BEFORE.search(front)
            if small or PART.match(behind) or PART_BEFORE.search(front):
                return part
        if re.match(r" ?分(?!之)", behind) or RATED.search(front):
            return part
        if re.search(r"(?:血壓|上下壓|BP|bp)[^\d]{0,10}$", front):
            return f"{self.whole(one)}，{self.whole(two)}"
        if re.search(r"(?:頁|步驟|part|Part|第) ?$", front):
            return f"{self.whole(one)}之{self.whole(two)}"
        if re.match(r"點(?!\d)", behind) and two == one + 1:
            return f"{'兩' if one == 2 else self.whole(one)}、{self.whole(two)}"
        if self.in_sum(m):
            return f"{self.whole(one)}除以{self.whole(two)}"
        if order := day_first(m[1], m[2]):
            return self.day(order, m)
        if re.search(r"(?i)size ?$", front):
            return f"{self.number(m[1])}，{self.number(m[2])}"
        return part if 0 < one < two else None

    def days(self, m: Place) -> str | None:
        """Two days; "5/1 - 7/31" has the month first in both."""
        if is_day(m[1], m[2]) and is_day(m[2], m[1]) and int(m[4]) > 12 and is_day(m[4], m[3]):
            one, two = (int(m[2]), int(m[1])), (int(m[4]), int(m[3]))
        else:
            one, two = day_first(m[1], m[2]), day_first(m[3], m[4])
        return f"{self.day(one, m)}至{self.day(two, m)}" if one and two else None

    def days_of_month(self, m: Place) -> str | None:
        if not (is_day(m[1], m[3]) and is_day(m[2], m[3]) and int(m[1]) < int(m[2])):
            return None
        return f"{self.day((int(m[1]), int(m[3])), m)}至{self.whole(int(m[2]))}{day_word(m)}"

    def month_name(self, m: Place) -> str | None:
        groups = m.groupdict()
        day, named = groups.get("d"), groups.get("y")
        said = (f"{year(named)}年" if named else "") + f"{self.whole(MONTHS.index(m['month'][:3].lower()) + 1)}月"
        if not day:
            return said
        return f"{said}{self.whole(int(day))}{'日' if named else day_word(m)}" if 1 <= int(day) <= 31 else None

    def years(self, m: Place) -> str | None:
        one, two = m[1], m[2]
        if len(two) == 2 and int(two) != (int(one) + 1) % 100 and not re.match(r"年|學年|財", after(m)):
            return None
        return f"{digits(one)}至{digits(two)}"

    # Times.

    def clock(self, hour: str, minute: str | None) -> str | None:
        if int(hour) > 24 or int(minute or 0) > 59:
            return None
        minutes = int(minute or 0)
        if int(hour) == 0:
            return "零時" + (f"{self.whole(minutes)}分" if minutes else "")
        said = ("兩" if int(hour) == 2 else self.whole(int(hour))) + "點"
        if minutes in {0, 30}:
            return said + "半" * (minutes == 30)
        return f"{said}{'零' if minutes < 10 else ''}{self.whole(minutes)}分"

    def time(self, m: Place) -> str | tuple[str, int] | None:
        hour, minute, half = m[1], m[2], m[3]
        front = before(m)
        if BOOK.search(front):
            return self.verse(m)
        if not half and SCORE.search(front):
            return f"{self.number(hour)}比{self.number(minute)}" if minute[0] != "0" else None
        if not half and int(hour) > 24:
            return f"{self.whole(int(hour))}分{self.whole(int(minute))}秒"
        said = self.clock(hour, minute)
        return said and half_day(int(hour), half, m) + said

    def dotted(self, m: Place) -> str | None:
        """The time in "朝早9.30" and "時間：7.30-9.00"."""
        meeting = MEETING.match(after(m))
        if not (meeting or TIME_BEFORE.search(before(m))) or COUNTED.match(after(m)):
            return None
        one, two = self.clock(m[1], m[2]), m[3] and self.clock(m[3], m[4])
        return f"{one}至{two}" if two else one

    def verse(self, m: Place) -> tuple[str, int]:
        said = f"{self.number(m[1])}章{self.whole(int(m[2]))}"
        last = re.match(r"[-–~](\d{1,3})(?![\d:])", after(m))
        return (f"{said}至{self.number(last[1])}節", m.end() + last.end()) if last else (f"{said}節", m.end())

    def times(self, m: Place) -> str | None:
        hour, minute, half, hour2, minute2, half2 = m.groups()
        if not (minute or half or half2):
            return None
        one, two = self.clock(hour, minute), self.clock(hour2, minute2)
        if not one or not two:
            return None
        if half2 and not half:
            half = half2 if int(hour) % 12 < int(hour2) % 12 else "a" if half2 in "pP" else None
        front, middle = half_day(int(hour), half, m), half_day(int(hour2), half2, m)
        if front == middle or (not front and half and half2 and half.lower() == half2.lower()):
            middle = ""
        return f"{front}{one}至{middle}{two}"

    def four_digits(self, m: Place) -> str | None:
        """Opening hours as "0900-1800"."""
        if not re.search(r"時間|營業|開放|返工|更|由|hrs|(?i:time|hours)", before(m) + after(m)) and m[1][0] != "0":
            return None
        one, two = self.clock(m[1], m[2]), self.clock(m[3], m[4])
        return one and two and f"{one}至{two}"

    # Telephones and codes.

    def phone(self, m: Place) -> str | None:
        groups = re.findall(r"\d+", m[0])
        if len(groups) == 2 and "-" in m[0] and [*map(len, groups)] == [4, 4]:
            years = all(re.match("19|20", group) for group in groups)
            if years or COUNTED.match(after(m)) or all(group.endswith("00") for group in groups):
                return None
        if len(groups) == 1 and (one := re.fullmatch(r"(85[23])(\d{4})(\d{4})|(86)(\d{3})(\d{4})(\d{4})", groups[0])):
            groups = [group for group in one.groups() if group]
        return "加" * (m[0][0] == "+") + "，".join(digits(group) for group in groups)

    def pages(self, m: Place) -> str | None:
        if m[2]:
            if int(m[1]) <= 6 and int(m[2]) <= 6 and not PAGES_NEAR.search(before(m)):
                return f"小{self.number(m[1])}至小{self.number(m[2])}"
            return f"第{self.number(m[1])}至{self.number(m[2])}頁"
        if int(m[1]) <= 6 and not PAGES_NEAR.search(before(m)):
            return None
        return f"第{self.number(m[1])}頁"

    def school(self, m: Place) -> str:
        return {"P": "小", "F": "中", "S": "中"}[m[1]] + self.number(m[2])

    def letters(self, m: Place) -> str:
        """Letters with a number: "A4", "CX888", "S020-022"."""
        word, text, second = m.groups()
        if "." in text:
            return word + self.number(text)
        said = word + (digits(text) if text[0] == "0" else self.code_or_number(text))
        return f"{said}{'至' if len(second) <= len(text) else '-'}{digits(second)}" if second else said

    # Numbers with something after them.

    def span(self, m: Place) -> str:
        """Two numbers with a dash: a range, a score, or a day and a month."""
        one, dash, two = m[1], m[2].strip(), m[3]
        front, behind = before(m), after(m)
        counted = COUNTED.match(behind)
        if MAKER.search(front) and len(one) == 3:
            return f"{digits(one)}，{digits(two)}"
        if dash in {"-", "–"} and one.isdigit() and two.isdigit() and len(one) < 4 and len(two) < 4 and not counted:
            score = f"{self.number(one)}比{self.number(two)}"
            if SCORE.search(front) or VERSUS.search(front) or SCORE_AFTER.match(behind):
                return score
            if re.search(r"(?:町|丁目)$", front):
                return f"{self.number(one)}之{self.number(two)}"
            office = int(one) > 7 and two in {"5", "6"} and (one, two) != ("8", "5") and not front.endswith("以")
            if office and (re.match(r" ?(?:返|更|放|工)", behind) or not DATE_NEAR.search(front)):
                return f"{self.number(one)}至{self.number(two)}"
            if DATE_NEAR.search(front) and is_day(one, two):
                return self.day((int(one), int(two)), m)
            if int(one) >= int(two) and not re.search(r"返|工|更|時間", front[-6:]):
                return score
        if re.fullmatch(r"\d{3,4}", one) and re.fullmatch(r"\d{2,4}", two) and re.match(r"室|號室|號?[房舖鋪]", behind):
            return f"{digits(one)}至{digits(two)}"
        if all(re.fullmatch(r"(?:19|20)\d\d", text) for text in (one, two)) and not counted:
            return f"{digits(one)}至{digits(two)}"
        word = dash if dash in {"至", "到"} else "至"
        return self.counted(one, behind, front) + word + self.counted(two, behind)

    def sets(self, m: Place) -> str | None:
        """The sets of a match: "21-19、15-21、21-17勝出"."""
        if not (SCORE.search(before(m)) or SCORE_AFTER.match(after(m)) or before(m).endswith("以")):
            return None
        return re.sub(r"(\d+)-(\d+)", lambda one: f"{self.number(one[1])}比{self.number(one[2])}", m[0])

    def halves(self, m: Place) -> str:
        """The words "三個半" for "3.5個" before "鐘"."""
        if m[1] == "0":
            return "半個"
        return f"{'兩' if m[1] == '2' else self.number(m[1])}個半"

    def measured(self, m: Place) -> str | None:
        first, text, scale, unit = m["first"], m["n"], m["scale"], m["unit"]
        front = before(m)
        if unit in {'"', "”"} and (front.count('"') % 2 if unit == '"' else front.rfind("“") > front.rfind("”")):
            return None
        if unit in {"in", "s", "h", "l", "w"} and re.search(r"[A-Za-z][ -]?$", front):
            return None
        if unit == "in" and re.match(r" [A-Za-z]", after(m)):
            return None
        said = f"{'兩' if first == '2' else self.number(first)}至" if first else ""
        said += ("兩" if text == "2" and not scale else self.scaled(text, scale)) + UNITS[unit]
        if m["minus"]:
            said = f"負{said}"
        if unit in {"mph", "bpm"}:
            return ("每小時" if unit == "mph" else "每分鐘") + said
        return self.each(m, said) if m["per"] else said

    def named_each(self, m: Place) -> str | None:
        """The words "每次兩粒" for "2粒/次"."""
        if re.search(r"[月日號]", m["word"]):
            return None
        amount = "兩" if m["n"] == "2" and not m["scale"] else self.scaled(m["n"], m["scale"])
        return self.each(m, amount + m["word"].strip())

    def degrees(self, m: Place) -> str:
        unit = m["unit"].upper()
        scale = "攝氏" if "C" in unit or unit == "℃" else "華氏" if "F" in unit or unit == "℉" else ""
        if re.search(r"[攝華]氏$", before(m)):
            scale = ""
        first = f"{self.number(m['first'])}至" if m["first"] else ""
        return f"{scale}{'零下' if m['minus'] else ''}{first}{self.number(m['n'])}度"

    def percent(self, m: Place) -> str:
        sign = {"-": "負", "–": "負", "+": "加"}.get(m["sign"] or "", "")
        first = f"{self.number(m['first'])}至" if m["first"] else ""
        return f"{sign}百分之{first}{self.number(m['n'])}"

    def size(self, m: Place) -> str:
        return self.listed(m[1], r"[xX×*]", "乘") + (UNITS[m["unit"]] if m["unit"] else "")

    def floor(self, m: Place) -> str:
        return FLOORS.get(m[1]) or f"{self.number(m[1])}樓"

    def more(self, m: Place) -> str:
        if COUNTED.match(after(m)):
            return self.number(m[1]) + ("幾" if spoken(m) else "多")
        return f"{self.number(m[1])}以上"

    def thousands(self, m: Place) -> str:
        """Usually "30k" is thirty thousand, but "4K電視", "18K金" and "跑10K" are names."""
        text, scale, behind = m[1], m[2], after(m)
        if scale == "M" and re.match(r" ?(?:views?|followers|subs|likes|人|觀看|點擊|用戶)", behind):
            return self.scaled(text, "M")
        name = r" ?(?:金|白金|玫瑰金|電視|TV|影片|畫質|mon|Mon|解像|解析|UHD|run|跑|片|拍攝)"
        run = re.search(r"(?:跑|run)[^\d]{0,3}$", before(m))
        if scale == "M" or re.match(name, behind) or run or (text in {"4", "8"} and scale == "K"):
            return self.number(text) + scale
        return self.scaled(text, scale)

    def bare(self, m: Place) -> str:
        """A number without a sign: a year, a code, a room or a count."""
        text, front, behind = m[0], before(m), after(m)
        if text.isdigit() and self._by_digits(text, front, behind):
            split = len(text) == 8 and text[0] in "2356789" and (CALL.search(front) or not CODE.search(front))
            return f"{digits(text[:4])}，{digits(text[4:])}" if split else digits(text)
        if re.fullmatch(r"[1-9]\.[1-9]", text) and behind[:1] == "折":
            return digits(text)
        if text == "2" and re.match(r" ?[日號号]", behind):
            behind = behind.lstrip()
            named = re.search(r"(?:月 ?|[(（於])$", front) or re.match(
                r"日(?:上午|下午|早|凌晨|晚|舉行|宣[布佈]|表示)", behind
            )
            return "二" if behind[0] != "日" or named else "兩"
        return self.counted(text, behind, front)

    def _by_digits(self, text: str, front: str, behind: str) -> bool:
        number, size, counted = int(text), len(text), COUNTED.match(behind)
        # "熱線1823、18111": the word before the first number is for all.
        front = re.sub(r"(?:\d[\d -]*(?:[、，,同和及或/ ]|或打){1,3})+$", "", front) if size > 2 else front
        if size >= 3 and MAKER.search(front) and (not counted or counted[0][-1].isascii()):
            return True
        # "安橋5008 AV Amp"
        if size == 4 and number % 100 and re.match(r" [A-Z]", behind) and re.search(r"[\u4e00-\u9fff]$", front):
            return re.search(r"[有共約近達逾過得賣收]$", front) is None
        if (size > 1 and text[0] == "0") or (size >= 9 and not (counted and text.endswith("000"))):
            return True
        if size == 7 and re.match("18[1-3]", text) and not counted:
            return True
        if size >= 7 and not counted and (size == 8 or not text.endswith("000")):
            return not text.endswith("0000")
        if size >= 3 and ROUTE_AFTER.match(behind):
            return True
        if size >= 3 and not counted and (ROUTE_BEFORE.search(front) or CODE.search(front)):
            return True
        # Xbox, a chain of shops, and the nicknames of two chief executives.
        if text in {"360", "689", "759", "777"} and not counted:
            return True
        if size == 3 and number % 100 and not counted and re.search(r"[A-Za-z] $", front) and re.match(HAN, behind):
            return True
        if size == 3 and re.match(r"事件|遊行|購物節|大遊行", behind):
            return True
        if size == 2 and number % 10 and re.match(r"折", behind):
            return True
        if re.match(r" ?年", behind):
            return self._is_year(number, size, front, behind.lstrip())
        return (
            size == 4
            and 1900 <= number <= 2040
            and number != 2000
            and (not counted or counted[0][-1].isascii())
            and not PRICE.search(front)
        )

    def _is_year(self, number: int, size: int, front: str, behind: str) -> bool:
        told = re.match(r"年(?:歷史|前|後|間|嚟|來|以|多|嘅歷史|的歷史|經驗|內|左右)", behind)
        if size > 2 and re.search(r"(?:公元前?|西元前?) ?$", front):
            return True
        if size == 4:
            return 1000 < number < 2100 and not (told and number % 100 == 0)
        if size != 2 or told:
            return False
        if re.match(r"年(?:\d{1,2}月|[頭尾中底初出生份])", behind) or re.search(r"[喺由於從]$", front):
            return number % 10 != 0 or behind[1:2].isdigit()
        return number >= 60 and behind[1:2] != "代" and not re.search(r"[約近咗了過共足有第]$", front)

    # Signs.

    def in_sum(self, m: Place) -> bool:
        """Whether "=" is near, with only numbers and signs up to it: "100-25=75"."""
        run = r"[\d.,%+=×÷()*x$ -]*"
        around = re.search(run + "$", before(m))[0] + re.match(run, after(m))[0]
        return "=" in around

    # fmt: off
    def steps(self) -> Iterable[Step]:
        n = self.number
        return [
            (SITE, lambda m: m[0]),
            (r"(?<![A-Za-z\d.])[oO](?=[既地黎野係的者徂個依甘岩])" + HAN, lambda m: MOUTH[m[0][1]]),
            (r"(?<![A-Za-z\d.])0[既野黎者向徂]", lambda m: MOUTH[m[0][1]]),
            # A sum of a file or a key: "a1131ef3cd33e2f01fc6".
            (r"(?<![A-Za-z\d])(?=[a-f]*\d)(?=\d*[a-f])[\da-f]{12,}(?![A-Za-z\d])",
             lambda m: re.sub(r"\d+", lambda run: f" {digits(run[0])} ", m[0]).strip()),
            (r"(?<![A-Za-z\d])(i[3579])-(\d{4,5})(?=[A-Z]{0,2}(?![A-Za-z\d]))",
             lambda m: f"i{digits(m[1][1])}，{digits(m[2])}"),
            (r"(?<![\d.,/-])(\d+(?:\.\d+)?)/(\d{1,3})(?![\d/.-])", self.rated),
            (r"(?<=[A-Za-z])()([2-9]0)s(?![A-Za-z\d])", lambda m: f" {n(m[2])}年代"),
            (r"(?<![\w.])([789]0)'?s(?![A-Za-z\d])", self.decade),
            (r"(?<![\w.])((?:19|20)\d0)'?s(?![A-Za-z\d])", lambda m: f"{digits(m[1])}年代"),
            (r"(?<![\w.])((?:19|20)\d)[xX](?= ?年)", lambda m: f"{digits(m[1])}幾"),
            (r"(?<![\w.])(\d{3,4})[pP](?![A-Za-z\d])",
             lambda m: f"{digits(m[1])}p" if m[1] in {"360", "480", "540", "720", "1080", "1440", "2160"} else None),
            # "404 Plant" is a name, "120 Members" a count.
            (r"(?:(?<=[）)、，])|(?m:^))[1-9]0[1-9](?= [A-Z][a-z]{2})", lambda m: digits(m[0])),
            # A wide comma between the thousands of one number.
            ((r"(?<![\d,，.])(?!(?:19|20)\d\d，)\d{1,4}(?:，000)+(?![\d，.]\d|\d)"
              r"|(?<![\d,，.])(?!(?:19|20)\d\d，)\d{1,4}(?:，\d{3})+"
              r"(?= ?(?:個|人|名|蚊|元|隻|件|萬|年前|年至|米|屬|種|公里|英里|呎|次|位|間))"),
             lambda m: n(m[0].replace("，", ""))),
            (r"(?<!\w)#(?=[^\W\d])", lambda _m: "hashtag "),
            (r"(?<![\d/])24[/x×]7(?![\d/])", lambda _m: "二十四七"),
            # A sob.
            (r"(?:(?<=[！!~～。啦呀])|^)5{2,}(?=[！!~～]|$)", lambda m: "嗚" * len(m[0])),
            (r"(?<![A-Za-z\d*#])[*#]{1,2}\d[\d*#]*#(?![A-Za-z\d])", self.dialled),
            (r"(?<=按)[*#](?![\d*#])", lambda m: ("星" if m[0] == "*" else "井") + "號" * (after(m)[:1] != "字")),
            (r"(?<![A-Za-z])([Oo]n ?)99(?!\d)", lambda m: f"{m[1]}九九"),
            (r"(?<![A-Za-z\d])(\d{1,2})D(\d{1,2})N(?![A-Za-z\d])",
             lambda m: f"{self.counted(m[1], '日')}日{self.counted(m[2], '晚')}夜"),
            (r"(?<![A-Za-z\d.])([0-4]\d)([WECS])(?![A-Za-z\d])",
             lambda m: n(m[1]) + m[2] if near(m, STORMS) else None),
            ((r"(?<![\d.,、第$€£¥])([1-8])[,、]([2-9])"
              r"(?= ?(?:[個日年次人位件隻間歲張本杯條倍成天晚百千萬蚊元]|分鐘|小時|星期))"),
             self.neighbours),
            (r"(?<![\d.])(\d)([xX]{1,2}) ?%", lambda m: f"百分之{self.whole(int(m[1]) * 10 ** len(m[2]))}幾"),
            (r"(?<![A-Za-z\d./-])\d{3} \d{3}(?! ?\d|[.,/-]\d)",
             lambda m: "，".join(map(digits, m[0].split())) if CODE.search(before(m)) else None),
            *self._english_steps(),
            (r"±(?=\d)", lambda _m: "正負"),
            (r"(?<![A-Za-z])([A-Z]{2,6}) (\d{1,5})/((?:19|20)\d\d)(?![\d/])", self.lawsuit),
            (r"(?<![\d/])50/50(?![\d/])", lambda _m: "五十五十"),
            (r"(?<![\d-])7-(?:11|[Ee]leven|ELEVEN)(?![\d-])(?!歲|個|月|號|日)", lambda _m: "Seven-Eleven"),
            (r"(?<![\d.*])([1-7])(\*{1,2})(?![\d*])", lambda m: n(m[1]) + "星" * len(m[2])),
            (r"(?<![\w.])(\d) ?in ?(\d)(?!\w)", lambda m: f"{n(m[1])}合{n(m[2])}"),
            (r"(?<![A-Za-z\d])(\d{1,2})W-(\d{2})(?!\d)", lambda m: f"{n(m[1])}W{n(m[2])}"),
            (r"(?m)^(\d{1,2})/(?!F(?![A-Za-z]))(?= |[^\W\d])", lambda m: f"{n(m[1])}、"),
            ((r"(?<![\d.])(\d{1,2})[.·](\d{1,2})(?=大?遊行|事件|集會|晚會|地震|慘案|恐襲|元朗|太子|襲擊|國慶|婦女節|假期"
              r"|黃金[周週]|勞動節)"),
             lambda m: (digits(m[1]) if len(m[1]) == 1 else n(m[1])) + (digits(m[2]) if m[1] != "10" else n(m[2]))),
            *self._date_steps(),
            *self._phone_steps(),
            *self._time_steps(),
            *self._amount_steps(),
            *self._name_steps(),
            *self._last_steps(),
        ]

    def _english_steps(self) -> Iterable[Step]:
        def said(m: Place) -> str | None:
            return f"{m[1].rstrip()} {ENGLISH[int(m[2])]}".lstrip() if int(m[2]) <= 20 else None

        return [
            (r"(?<![A-Za-z\d])(PS)([1-5])(?![A-Za-z\d])", said),
            (r"(?<![A-Za-z\d])((?:Top|TOP|top) ?)(\d{1,2})(?![A-Za-z\d.])", said),
            (r"(?<![A-Za-z\d])((?:Top|TOP|top) ?)([1-9]00)(?!\d)", lambda m: f"{m[1]}{self.number(m[2])}"),
            (r"(?<![A-Za-z\d])(K)([1-3])(?![A-Za-z\d.-]| ?(?:巴士|小巴|線|出口|[舖鋪號座室區]))", said),
            (r"(?<![A-Za-z\d])(E)(3)(?![A-Za-z\d.-]| ?(?:巴士|小巴|線|出口|[舖鋪號座室區]))",
             lambda m: said(m) if near(m, GAMES) else None),
            (r"(?<![A-Za-z\d])(Air ?)([1-9])(?![A-Za-z\d.])", said),
            (r"(?<![A-Za-z\d])(i[Pp]hone ?)([3-6]) ?(?=[sS](?![A-Za-z]))", lambda m: f"{said(m)} "),
            (r"(?<![A-Za-z\d])()(?:No|NO|no)\. ?(1)(?!\d|\.\d)", lambda _m: "number one"),
            # "Page 3 Girl", "《To Heart 2 迷宮旅人》"
            ((r"(?<=[A-Za-z] )()(\d{1,2})(?= [A-Za-z]{2})"
             r"(?! (?:am|pm|AM|PM|GB|MB|TB|kg|km|cm|mm|ml|mins?|hrs?|sec|pcs|sqft|inch|x|to)(?![A-Za-z]))"), said),
            (r"(?<=[A-Za-z] )()(\d{1,2})(?=[^\d《》\n]{0,20}》)",
             lambda m: said(m) if re.search(r"《[A-Za-z][A-Za-z':. -]* $", before(m)) else None),
        ]

    def _date_steps(self) -> Iterable[Step]:
        full = r"(?P<d>\d{1,2})"
        return [
            (r"(?:(?<![\d/.-])|(?<=-\d\d))(?P<y>(?:19|20)\d\d)-(?P<m>\d\d)-(?P<d>\d\d)(?=(?:19|20)\d\d-|(?![\d/-]))",
             self.date),
            (r"(?<![\d/.-])(?P<y>(?:19|20)\d\d)([-/.])(?P<m>\d{1,2})\2(?P<d>\d{1,2})(?![\d/-])", self.date),
            (r"(?<![\d/.-])(?P<d>\d{1,2})([-/.])(?P<m>\d{1,2})\2(?P<y>(?:19|20)\d\d)(?![\d/-])", self.date),
            (r"(?<![\d/.-])(?P<d>\d{1,2})/(?P<m>\d{1,2})/(?P<y>\d\d)(?![\d/-])", self.date),
            (rf"(?<![\d/.-])(?P<y>[0-3]\d)-(?P<m>\d{{1,2}})-(?P<d>\d{{1,2}}){CLOCK_NEXT}", self.date),
            (r"(?<![\d/.-])(?P<d>[0-3]?\d)([-.])(?P<m>[01]?\d)\2(?P<y>[0-3]\d)(?![\d/-]|\.\d)",
             lambda m: self.date(m) if DATE_NEAR.search(before(m)) else None),
            (r"(?<![\d/.-])([6-9]\d)[-–~～至]([6-9]\d)(?=年(?![級代]))",
             lambda m: f"{digits(m[1])}至{digits(m[2])}" if m[1] < m[2] else None),
            (r"(?<![\d.,])(\d{1,2})\.(\d{1,2})(?![\d.%])",
             lambda m: self.day((int(m[1]), int(m[2])), m)
             if DAY_NAMED.search(before(m)) and is_day(m[1], m[2]) and not COUNTED.match(after(m)) else None),
            (r"(?<![\d.])12\.2([456])(?= ?(?:聖誕|平安夜|節禮日|拆禮物))", lambda m: self.day((20 + int(m[1]), 12), m)),
            (rf"(?<![\d/.-])(?P<d>\d{{1,2}}) / (?P<m>\d{{1,2}}) / (?P<y>{YEAR})(?!\d| ?/)", self.date),
            (rf"(?<![\d/.-])(?P<y>{YEAR}) / (?P<m>\d{{1,2}}) / (?P<d>\d{{1,2}})(?!\d| ?/)", self.date),
            (r"(?<![\d/.-])(?<!/ )(\d{1,2}) / (\d{1,2})(?!\d| ?/)",
             lambda m: self.day(day_first(m[1], m[2]), m)
             if DATE_NEAR.search(before(m)) and day_first(m[1], m[2]) else None),
            (
                r"(?<![\d/.-])((?:19|20)\d\d)[/-](0?[1-9]|1[0-2])(?![\d/.-])(?!年|學年|年度|財)",
                lambda m: (
                    None
                    if len(m[2]) == 2 and int(m[2]) == int(m[1][2:]) + 1
                    else f"{digits(m[1])}年{self.whole(int(m[2]))}月"
                ),
            ),
            (rf"(?<![\d/.-])(0?[1-9]|1[0-2])/({YEAR})(?![\d/.-])",
             lambda m: f"{digits(m[2])}年{self.whole(int(m[1]))}月"),
            (r"(?<![\d/.-])((?:19|20)\d\d)[-–—/~～至]((?:19|20)?\d\d)(?![\d/.-])(?!人|個|蚊|元)", self.years),
            (r"(?<![\d/.])(\d{1,2})/(\d{1,2}) ?[-–~～至到] ?(\d{1,2})/(\d{1,2})(?![\d/])", self.days),
            (r"(?<![\d-])(?<!\d[/.:])(\d{1,2})[-–~～](\d{1,2})/(\d{1,2})(?![\d/])", self.days_of_month),
            (rf"(?:(?<![A-Za-z])|(?<=[a-z]))(?P<month>{MONTH})\.? {full}(?:st|nd|rd|th)?, ?(?P<y>{YEAR})(?!\d)",
             self.month_name),
            ((rf"(?<![A-Za-z\d.:]){full}(?:st|nd|rd|th)?[ -]?(?P<month>{MONTH})\.?(?:,? ?(?P<y>(?:19|20)\d\d))?"
              r"(?![A-Za-z\d])"),
             self.month_name),
            (rf"(?<![A-Za-z])(?P<month>{MONTH})\.?,? (?P<y>{YEAR})(?![\d.,:/-]\d|\d)", self.month_name),
            (rf"(?<![A-Za-z])(?P<month>{MONTH})\.? {full}(?:st|nd|rd|th)?(?![A-Za-z\d:.,/-]| ?(?:個|年|蚊))",
             self.month_name),
            (r"(?<=[日號\d]) ?[(（]([一二三四五六日])[)）]", lambda m: f"（星期{m[1]}）"),
            (rf"(?<![A-Za-z])({WEEKDAY})\.? ?(?:-|–|~|to|至|到) ?({WEEKDAY})(?![A-Za-z])",
             lambda m: f"星期{WEEK[m[1][:3].lower()]}至{WEEK[m[2][:3].lower()]}"),
            # A monitor.
            (r"(?<![上下今]個)(?<=[個部隻塊吋寸台張買換熄關閉開睇])Mon(?![A-Za-z])", lambda m: m[0]),
            (rf"(?<![A-Za-z] )(?<![A-Za-z'’-])({WEEKDAY})\.?(?![A-Za-z'’]| [A-Za-z])",
             lambda m: f"星期{WEEK[m[1][:3].lower()]}"),
        ]

    def _phone_steps(self) -> Iterable[Step]:
        return [
            (r"(?<![\d+.,$/-])\d{4}(?:[ -]\d{4}){2,3}(?![\d-])", self.phone),
            (r"(?<![\d+.,$/-])(?!85[23])[1-9]\d{2}[ -]\d{4}[ -]\d{4}(?![ -]?\d)", self.phone),
            (r"(?<![\d+.,$/-])\d{2,6}(?:-\d{1,9}){2,}(?![\d-])",
             lambda m: "，".join(map(digits, m[0].split("-")))
             if len(m[0]) > 9 and (CODE.search(before(m)) or re.search(r"\d{5}", m[0])) else None),
            (r"(?<![\d+])\+\d{1,3}[ -]?\(?\d{2,4}\)?(?:[ -]?\d{2,4}){1,3}(?!\d)", self.phone),
            ((r"(?<![\d+.,$-])(?:(?<!/)|(?<=\d{4}/))(?:\(?852\)?[ -]?)?[2-9]\d{3}[ -]\d{4}"
              r"(?![\d-]|[.,]\d|/\d(?!\d{3}))(?!年|元|蚊)"),
             self.phone),
            (r"(?<![\d+.,$/-])\d{2,4}[ -]\d{3,4}[ -]\d{3,6}(?:[ -]\d{1,4})?(?![\d-])", self.phone),
            (r"(?<![\d+.,$/-])0\d{2,3}[ -]\d{7,8}(?!\d)", self.phone),
            (r"(?<=[ -]\d{4}) ?/ ?(?=\d{4})|(?<=\d[A-Za-z]) / (?=\d)", lambda _m: "，"),
            (r"(?<![A-Za-z])([A-Z]{1,2})(\d{6})[(（]([\dA])[)）]",
             lambda m: f"{m[1]}{digits(m[2])}，{digits(m[3]) or m[3]}"),
            (r"(?<![\d.])[（(](\d{3,5})(?:\.HK)?[)）]",
             lambda m: f"{m[0][0]}{digits(m[1])}{m[0][-1]}" if near(m, SHARES) else None),
        ]

    def _time_steps(self) -> Iterable[Step]:
        return [
            (
                r"(?<!\d)(?<!\d:)(\d{1,2}):([0-5]\d):([0-5]\d)(?![\d:])",
                lambda m: "".join(
                    self.whole(int(part)) + word
                    for part, word in zip(m.groups(), ("點" if len(m[1]) > 1 else "小時", "分", "秒"), strict=True)
                ),
            ),
            ((rf"(?<![\d$-])(?<!\d[:./])(\d{{1,2}})(?:[:.]([0-5]\d))?{HALF_DAY}?{TO}"
              rf"(\d{{1,2}})(?:[:.]([0-5]\d))?{HALF_DAY}(?![\d:])"),
             self.times),
            (rf"(?<![\d$-])(?<!\d[:./])(\d{{1,2}})(?::([0-5]\d))?{HALF_DAY}?{TO}(\d{{1,2}}):([0-5]\d)(?![\d:])()",
             self.times),
            (r"(?<![\d$-])(?<!\d[:./])([01]\d|2[0-4])([0-5]\d)[-–~至]([01]\d|2[0-4])([0-5]\d)(?![\d:])(?!年)",
             self.four_digits),
            (rf"(?<![\d$A-Za-z-])(?<!\d[:./])([01]?\d|2[0-3])\.([0-5]\d)(?:{TO}([01]?\d|2[0-3])\.([0-5]\d))?(?![\d.:%-])",
             self.dotted),
            (rf"(?<!\d)(?<!\d[:./])(\d{{1,3}}):([0-5]\d){HALF_DAY}?(?![\d:])", self.time),
            (rf"(?<![\d$A-Za-z])(?<!\d[:./])(1[0-2]|[1-9])(|\.[0-5]\d){HALF_DAY}",
             lambda m: half_day(int(m[1]), m[3], m) + self.clock(m[1], m[2].strip("."))),
            (
                r"(?<![\d:.])(\d{1,2})(點|時)([0-5]\d)(分?)(?!\d|鐘)",
                lambda m: (
                    ("兩" if m[1] == "2" and m[2] == "點" else self.number(m[1]))
                    + f"{m[2]}{'零' if int(m[3]) < 10 else ''}{self.whole(int(m[3]))}分"
                ),
            ),
            (r"(?<![\d:.第A-Za-z])2(?=點(?!\d))", lambda _m: "兩"),
            (r"(?<![\d:.])(\d{1,3}(?:\.\d+)?):(\d{1,3}(?:\.\d+)?)(?![\d:]|\.\d)",
             lambda m: f"{self.number(m[1])}比{self.number(m[2])}" if "." in m[0] else None),
            (r"(?<!\d)(?<!\d[:.])(\d{1,3}):(\d{1,3})(?![\d:])",
             lambda m: self.verse(m) if BOOK.search(before(m)) else f"{self.number(m[1])}比{self.number(m[2])}"),
        ]

    def _amount_steps(self) -> Iterable[Step]:
        first = rf"(?:(?P<first>{N}){TO})?"
        return [
            (rf"(?:約 ?|(?<=[係要價得（(:：\s])|^)~ ?(?=(?:{COIN} ?)?\d)", lambda _m: "大約"),
            (r"(?<=[\d%)）]) ?[-−–] ?(?=[\d(（])", lambda m: "減" if self.in_sum(m) else None),
            (rf"({COIN}) ?(\d[\d,]*)([xX]{{1,3}})(?![A-Za-z\d])", self.money_about),
            ((rf"(?P<minus>(?<!\w)-)?(?<![A-Za-z])(?P<coin>{COIN}) ?(?P<n>{N})(?P<scale>{BIG})?"
              rf"(?:{TO}{COIN}? ?(?P<second>{N})(?P<scale2>{BIG})?(?! ?(?:[件個]|\d|%)))?"
              rf"(?: ?(?P<word>{COIN_WORD}))?(?: ?/ ?(?P<per>{PER}))?"),
             self.money),
            (rf"{A}{first}(?P<n>{N})(?P<scale>{BIG})? ?(?P<coin>{COIN})(?![A-Za-z\d])(?: ?/ ?(?P<per>{PER}))?",
             self.money_after),
            (rf"(?P<sign>(?<![\w%])[-–+])?{A}(?:(?P<first>{N}) ?%?{TO})?(?P<n>{N}) ?%", self.percent),
            (rf"{A}({N}) ?%", lambda m: f"百分之{self.number(m[1])}"),
            (r"([幾十廿百兩半]+|[一二三四五六七八九])%", lambda m: f"百分之{m[1]}"),
            ((rf"(?P<minus>(?<!\w)[-–−]|(?<=[至跌到係是低達])-)?(?<![A-Za-z\d])(?<!\d[.,:/])"
              rf"(?:(?P<first>{N}) ?(?:°C?|℃|度)?{TO})?(?P<n>{N}) ?"
              r"(?P<unit>° ?[CFcf]?(?![A-Za-z])|℃|℉|º ?[CF]?|度C(?![A-Za-z]))"),
             self.degrees),
            (r"(?<![\d.])(\d)['’′呎](\d{1,2})(?:[\"”″吋]|'')?(?![\d.])",
             lambda m: f"{'兩' if m[1] == '2' else self.number(m[1])}呎{self.number(m[2])}吋"),
            (rf"(?<![A-Za-z\d])(?<!\d[.,/])((?:{N} ?[xX×*] ?)+{N})(?: ?(?P<unit>{UNIT}))?(?![A-Za-z\d])", self.size),
            (r"(?<![A-Za-z\d.,-])(\d+)[-–~](\d+)\.5 ?([年歲天日])",
             lambda m: "至".join("兩" if one == "2" else self.number(one) for one in m.group(1, 2)) + m[3] + "半"),
            (r"(?<![A-Za-z\d.])(\d{1,2}) ?hrs? ?(\d{1,2}) ?mins?(?![A-Za-z])",
             lambda m: f"{'兩' if m[1] == '2' else self.number(m[1])}小時{self.number(m[2])}分鐘"),
            (rf"{A}(\d+)\.5 ?([年歲天日])", lambda m: f"{'兩' if m[1] == '2' else self.number(m[1])}{m[2]}半"),
            (rf"{A}(\d+)\.5 ?個(?=鐘|小時|月|星期|禮拜)", self.halves),
            (rf"{A}(\d+)\.5 ?(?:小時|hrs?(?![A-Za-z]))", lambda m: f"{self.halves(m)}小時"),
            ((rf"(?P<minus>(?<!\w)-)?{A}{first}(?P<n>{N})(?P<scale> ?[萬億千百]+)? ?(?P<unit>{UNIT})"
              rf"(?: ?/ ?(?P<per>{PER}))?"),
             self.measured),
            (rf"{A}(?P<n>{N})(?P<scale> ?[萬億千百])?(?P<word> ?{HAN}{{1,3}}?)/ ?(?P<per>{PER})", self.named_each),
            (rf"(?<=[幾每兩三四五六七八九十百千萬半多])({PLAIN_UNIT})", lambda m: UNITS[m[1]]),
            (r"(?<=[幾廿十])[kK](?![A-Za-z\d])", lambda _m: "千"),
        ]

    def _name_steps(self) -> Iterable[Step]:
        n = self.number
        return [
            (r"(?<![A-Za-z\d/])(\d{1,3}|UG|LG|[GMRB])/F(?![A-Za-z\d])", self.floor),
            (r"(?<![A-Za-z\d./-])(\d{1,2})F(?![A-Za-z\d])", self.floor),
            (r"(?<![\d/.])(\d{1,2}) (\d)/(\d{1,2})(?![\d/])",
             lambda m: f"{n(m[1])}又{n(m[3])}分之{n(m[2])}" if 0 < int(m[2]) < int(m[3]) else None),
            (r"(?:(\d+) ?)?([½⅓⅔¼¾])", lambda m: (f"{n(m[1])}又" if m[1] else "") + PARTS[m[2]]),
            (r"(?<![\d/.A-Za-z])(\d{1,3})/(\d{1,3})(?![\d/A-Za-z])", self.slash),
            (rf"(?<![A-Za-z])[Pp]{{1,2}}\. ?(\d{{1,4}})(?:{TO}(?:[Pp]\.? ?)?(\d{{1,4}}))?(?![\d.])", self.pages),
            (r"(?<![A-Za-z])([PFS])\. ?([1-6])(?!\d|\.\d)", self.school),
            (r"(?<![A-Za-z\d])([PFS])([1-6])(?=學生|生|仔|女|升|班|家長|開始|同學)", self.school),
            (r"(?<![A-Za-z\d])Q([1-4])(?![A-Za-z\d])", lambda m: f"第{n(m[1])}季"),
            (r"(?<![A-Za-z])(?:No|NO|no)\. ?(\d+)(?!\d)", lambda m: f"第{n(m[1])}" if len(m[1]) < 3 else digits(m[1])),
            (r"(?<![A-Za-z])(?:EP|Ep|ep)\.? ?(\d+)(?!\d)", lambda m: f"第{n(m[1])}集"),
            (r"(?<![A-Za-z\d])(\d{4,5})\.HK(?![A-Za-z])", lambda m: f"{digits(m[1])} HK"),
            (r"(?<!\w)#(\d+)", lambda m: self.code_or_number(m[1]) + "號" * (len(m[1]) < 4)),
            (r"(?<![A-Za-z\d])(\d+)(?:st|nd|rd|th)(?![A-Za-z])", lambda m: f"第{n(m[1])}"),
            ((rf"(?:(?<=[A-Za-z] )(?:IV|VI)|(?:(?<=[A-Za-z] )|(?<={HAN}))(?:III?|VIII?|IX|XI{{1,3}}|XIV"
              r"|XVI{0,3}))(?![A-Za-z\d'-])|(?<=第)[IVX](?![A-Za-z])"),
             lambda m: self.whole(from_roman(m[0]))),
            (r"(?<![A-Za-z\d])(COVID|Covid|covid)[- ]?19(?!\d)", lambda m: f"{m[1]}十九"),
            (r"(?<![\d.])(\d)([xX]{1,3})(?= ?(?:歲|蚊|元|人|個|分|度|萬|年|號|日|呎|間))",
             lambda m: f"{self.whole(int(m[1]) * 10 ** len(m[2]))}幾"),
            (r"(?<![A-Za-z\d.,/-])(\d{1,3})([A-Za-z])(?= ?(?:巴士|小巴|線|號|座|室|專線))",
             lambda m: self.code_or_number(m[1]) + m[2].upper()),
            (r"(?<![A-Za-z\d.,/-])(\d{3})([A-Z])(?![A-Za-z\d])", lambda m: digits(m[1]) + m[2]),
            (rf"(?<![A-Za-z\d])(?<!\d[.,])({N}) ?([kKM])(?![A-Za-z\d])", self.thousands),
            (r"(?<![\d.])(\d+(?:\.\d+){2,})(?!\d)", lambda m: self.listed(m[1], r"\.", "點")),
            (r"(?<=[A-Za-z]\d)\+(?![\w+])|(?<=[A-Za-z]\d\d)\+(?![\w+])|(?<=[A-Za-z]{3})\+(?![\w+])",
             lambda _m: " plus"),
            (r"(?<![A-Za-z\d])(?!x\d{1,2}(?![\d.]))([A-Za-z]+)-?(\d+(?:\.\d+)?)(?:-(\d{2,6})(?![\d-]))?(?!\d|,\d{3})",
             self.letters),
            (r"(?<![A-Za-z\d-])([A-Z]{2,5}) (\d{3,4})(?![\d.,:/%-])(?!個|蚊|人|元|年)",
             lambda m: f"{m[1]} {digits(m[2])}" if m[2][-2:] != "00" and not re.match("19|20", m[2]) else None),
        ]

    def _last_steps(self) -> Iterable[Step]:
        measure = r"[月日號時點半年度分萬千元蚊歲樓室週周%MKk]"
        return [
            (r"(?<![\d.-])\d-\d-\d(?:-\d)?(?![\d.-])", lambda m: digits(m[0])),
            (r"(?<![\d.,/-])\d{1,2}-\d{1,2}(?:[、,，/ ]{1,2}\d{1,2}-\d{1,2}){1,4}(?![\d-])", self.sets),
            (rf"{A}(?<!-)({N})({TO})({N})(?!\d|-\d)", self.span),
            (rf"{A}({N})\+(?![\d A-Za-z])", self.more),
            (r"(?<=[\d萬億千kKM])\+(?![\w+])", lambda _m: "以上"),
            (rf"(?<![\w)）-])[-−]({N})(?![\d-])", lambda m: f"負{self.number(m[1])}"),
            ((r"(?<=[\d)）%]) ?[+=×÷] ?(?=[\d(（?？$xX])|(?<=\d) ?=|(?<=\d) - (?=\d)|(?<=[A-Za-z]) ?= ?(?=[\d$])"
              r"|(?<=[\u4e00-\u9fff）)]) ?[+=] ?(?=[\w$(（])|(?<![\w+])\+(?=[\d$])|(?<=[A-Za-z]) \+ (?=\w)"
              r"|(?<=[A-Za-z])\+(?=[\u4e00-\u9fff\d])|(?<=[A-Za-z]{2})\+(?=[A-Za-z])"),
             lambda m: SIGNS[m[0].strip()]),
            (r"(?<![A-Za-z])(?!x(?:86|64))[xX×](?=\d{1,2}(?!\d))|(?<=\w) [xX×] (?=\d)", lambda _m: "乘"),
            (N, self.bare),
            (r"(?<=[站區月日號])[~～](?=[\u4e00-\u9fff]{2})(?=[^\n]{0,6}(?:站|區|月|日|號))", lambda _m: "至"),
            ((rf"(?:(?<={measure})|(?<=/F)|(?<=\d{HAN})|(?<=\d[個星]{HAN})|(?<=\d[A-Za-z])|(?<=\d[A-Za-z]{{2}}))"
              r" ?[-–~～] ?(?=[$\d]|[A-Z]+/F)"
              r"|(?<=\d)[~～](?=\d)"),
             lambda _m: "至"),
            (rf"(?<![A-Za-z\d_@.])@ ?(?={HAN})", lambda m: "喺" if spoken(m) else "在"),
            (rf"(?<![A-Za-z\d_@.])@ ?(?={COIN} ?\d)", lambda _m: "每件"),
            (r"(?<![A-Za-z\d_@.])@ ?(?=\d)", lambda _m: "，"),
            (r"(?<=\d)/(?=[$€£¥]\d)", lambda _m: "、"),
            (SHORT, lambda m: SHORTS[m[0]] + " " * after(m)[:1].isalpha() * after(m)[:1].isascii()),
        ]
