"""Vietnamese: nothing bends, so the words around a number tell how it is said, and this file reads everything."""

import json
import re
import unicodedata
from pathlib import Path
from typing import TYPE_CHECKING

from mimvox_normalizer import rules
from mimvox_normalizer.rules import Found, ahead
from mimvox_normalizer.text import GIANT
from mimvox_normalizer.written import from_roman

if TYPE_CHECKING:
    from collections.abc import Callable

DATA = json.loads((Path(__file__).parent / "additions.json").read_text("utf-8"))["said"]
# How units and short forms are said, and the short forms that need a number after them.
UNITS, SHORTS, BEFORE = DATA["units"], DATA["shorts"], DATA["before_number"]
DIGITS = ["không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín"]
S = r"[ \u00a0]?"
# A number: "1.200.000", "1,200,000", "1 200 000", "12", "7,5", "7.5".
NUM = (
    r"(?:\d{1,3}(?:\.\d{3})+(?!\d)(?:,\d+)?|\d{1,3}(?:,\d{3}){2,}(?!\d)"
    r"|\d{1,3}(?:[ \u00a0]\d{3})+(?!\d|[ \u00a0]?(?:GB|gb|Gb|TB|tb|G|g|gr|ml|W|Hz|inch|k|K|tr|triệu)(?!\w))"
    r"|\d+(?:[.,]\d+)?)"
)
START = r"(?<![\w.,/:-])(?<!\d[ \u00a0])"
FREE = r"(?<![\w.,])"
UNIT = "(?:%|(?:" + "|".join(re.escape(u) for u in sorted(UNITS, key=len, reverse=True)) + r")(?![^\W\d_]|\d))"
# "x" between sizes is no unit.
SIZE_UNIT = f"(?![xX]){UNIT}"
MONEY_BEFORE = {"$": "đô la", "US$": "đô la Mỹ", "€": "ơ rô", "£": "bảng Anh", "¥": "yên", "USD": "đô la Mỹ"}
BIG = r"(?:nghìn|ngàn|triệu|tỷ|tỉ|trăm|tr|k|K|Tr|vạn|chục)"
BIG_SAID = {"tr": "triệu", "Tr": "triệu", "k": "nghìn", "K": "nghìn"}
MONEY = r"(?:đồng|đô la|đô|đ|Đ|₫|VND|VNĐ|vnđ|vnd|USD|usd|\$|€|EUR)(?![^\W\d_])"
SHORT = re.compile(
    r"(?<![\w.@/&'’*-])(?:"
    + "|".join(re.escape(s).replace("\\ ", "[ \u00a0]") for s in sorted(SHORTS, key=len, reverse=True))
    + r")(?![\w@&'’*]|[.-]\w|/\w)"
)
# Names of offices: "Sở KH&ĐT", "Bộ TN & MT".
OFFICE = re.compile(
    r"(?<![\w&-])(?:"
    + "|".join(re.escape(s).replace("\\&", " ?và ?") for s in sorted(DATA["offices"], key=len, reverse=True))
    + r")(?![\w&-])"
)
# A word in plain letters that no Vietnamese syllable looks like: "coffee", "is", "result".
SYLLABLE = re.compile(
    r"(?i)(?:ngh?|[cgknpt]h|gi|qu|tr|[bcdghklmnpqrstvx])?[aeiouy]{1,3}(?:ch|ng|nh|[cmnpt])?|[bcdghklmnpqrstvxyz]"
)
# "e" is a word of its own in "e ngại", and "a" ends a sentence in translated novels.
WORD_E = re.compile(r" (?:ngại|rằng|dè|lệ|ấp|thẹn|thẹ)(?!\w)")
COINS = re.compile(
    r"(?i)bitcoin|(?<!\w)(?:coin|crypto|blockchain|ETH|USDT|ví điện tử|tiền (?:điện tử|ảo|mã hóa))(?!\w)"
)
TEAM = re.compile(r" (?:nữ |nam |U\.?\d|quốc gia|bóng đá|[A-ZĐ][^\W\d_]*[a-zà-ỹ])")
LUNAR = re.compile(
    r" ?(?:Giáp|Ất|Bính|Đinh|Mậu|Kỷ|Canh|Tân|Nhâm|Quý) (?:Tý|Tí|Sửu|Dần|Mão|Mẹo|Thìn|Tỵ|Tị|Ngọ|Mùi|Thân|Dậu|Tuất|Hợi)"
)
# Books of the Bible: "Mát-thêu 9:30" is no time.
VERSE = (
    "(?:"
    + "|".join(
        f"(?<={book} )"
        for book in (
            "Mát-thêu",
            "Matthêô",
            "Mác",
            "Lu-ca",
            "Luca",
            "Giăng",
            "Gioan",
            "Thi thiên",
            "Thi Thiên",
            "Rô-ma",
            "Rô-Ma",
            "Thánh Vịnh",
            "Khải Huyền",
            "Khải huyền",
            "Sáng thế ký",
            "Sáng Thế Ký",
            "Ê-sai",
            "Giê-rê-mi",
            "Châm Ngôn",
            "Châm ngôn",
            "Cô-rinh-tô",
            "Ê-phê-sô",
            "Hê-bơ-rơ",
        )
    )
    + ")"
)
# Before a name: "Q. Đống Đa", "P. Bến Nghé", "H. Củ Chi".
PLACE = re.compile(r"(?<![\w.])(Q|P|H|X|TX|TT|Đ)\. ?(?=[A-ZĐ][^\W\d_A-Z]|[ÁÀÂĂÊÔƠƯÍÝÓỨỦ][^\W\d_])")
ADDRESS_AFTER = re.compile(r"(?<!\w)(?:Q|P|H|T|TP|Tp|TX)\. ?[A-ZĐ\d]|(?i:quận|huyện|tỉnh|thành phố|hà nội|tp ?hcm)")
PLACES = {"Q": "quận", "P": "phường", "H": "huyện", "X": "xã", "TX": "thị xã", "TT": "thị trấn", "Đ": "đường"}
# After these words a letter is a name: "câu a", "vitamin c".
LETTER_NAMED = re.compile(
    r"(?i)(?:câu|điểm|mục|ý|phần|hình|cạnh|số|lớp|chữ|bảng|vitamin|nhóm|khối|đáp án|loại|và|hoặc|biến|độ|cột|hàng"
    r"|dãy|khu|lô|tòa|nhà|bên|ông|bà|anh|chị|[+=]) $"
)
# Short forms that need a number, or a Roman one, after them.
NUMBER_AFTER = re.compile(
    r"(?<![\w/])(?<![A-Z] và )(?:"
    + "|".join(re.escape(s) for s in sorted(BEFORE, key=len, reverse=True))
    + rf"){S}(?=\d)"
)
# "Q. 1" as "Q.1", or its space would end a sentence.
DOTTED = re.compile(r"(?<![\w.])([QPqp]|[Tt]r|Đ|KP)\. (?=\d)")
SCORE = re.compile(
    r"(?i)(?<!\w)(?:tỷ số|tỉ số|thắng|thua|hòa|hoà|dẫn|gỡ|kết quả|chung cuộc|đánh bại|vượt qua|luân lưu|penalty"
    r"|tie-?break|set"
    r"|hiệp|chiến thắng|thất bại|đè bẹp|set \d)(?!\w)[^.!?\n]{0,45}$"
)
PHONE_WORD = re.compile(
    r"(?i)(?<!\w)(?:alo|cảnh sát|cấp cứu|cứu hỏa|cứu thương|gọi(?! là )|hotline|đường dây nóng|tổng đài|số máy|bấm"
    r"|quay)[^.!?\d\n]{0,25}$"
)
CODE_WORD = re.compile(
    r"(?i)(?<!\w)(?:mã|otp|mật khẩu|mật mã|pass(?:word|wifi)?|mk|pin|code|stk|tài khoản|cccd|cmnd|căn cước|mst|biển"
    r"|số hiệu"
    r"|vận đơn|đơn hàng|số thẻ|thẻ|chuyến|hợp đồng|serial|imei|zip|id|phòng|đuôi)(?:[^\w\n]|\s\w+){0,4}$"
)
LONG_CODE_WORD = re.compile(
    r"(?i)(?<!\w)(?:mã|otp|mật khẩu|mật mã|pass\w*|mk|pin|code|stk|tài khoản|cccd|cmnd|căn cước|mst|vận đơn|đơn hàng"
    r"|số thẻ|hồ sơ|serial|bưu chính|zip|id|giải đặc biệt|số cuối)(?!\w)(?:(?!đồng|tiền|giá|giảm|còn"
    r"|người)[^.!?\d\n]){0,40}$"
)
RATED = re.compile(
    r"(?i)(?<!\w)(?:điểm|đánh giá|hay|chất lượng|dịch vụ|phục vụ|chấm|được|đạt|huyết áp|ha|đúng|review|tỷ lệ|tỉ lệ"
    r"|xếp hạng|hạng|thứ|tầm nhìn|thị lực|mắt"
    r"|pin)(?!\w)[^.!?\n]{0,25}$"
)
ADDRESS = re.compile(
    r"(?i)(?<!\w)(?:số|số nhà|nhà|hẻm|ngõ|ngách|kiệt|địa chỉ|đ/c|sn|tổ|căn|lô|ấp|thửa|ở|tại|đến|về|qua|giao"
    r"|ship)[ :]*$"
)
STREET = re.compile(r",? ?(?:(?:đường|phố) (?=[A-ZĐ\d])|(?:hẻm|ngõ) |Đường|Phố|Đ\.|[A-ZĐ][^\W\d_]+ [A-ZĐ][^\W\d_]+)")
PART = re.compile(
    r"(?i) ?(?:thìa|muỗng|quả|trái|cốc|chén|kg|cup|lít|củ|cái|ly|bát|tổng|gói|ổ|số|diện tích|dân số|công việc|chặng"
    r"|quãng|hộp|bó|con|thời gian|lượng|của|nhân viên|lương|gia vị|tsp|tbsp|miếng|cây|bánh|đường (?:đi|đua)|khối"
    r"|thể tích"
    r"|thành viên|hộ|tỉnh|ứng viên|cổ đông|bệnh nhân|số tiền|đoạn|lớp|năm|tháng lương|trận|nội dung|bệnh|mẫu|viên"
    r"|học sinh|người|nước|sữa|bột)(?!\w)"
)
PART_BEFORE = re.compile(
    r"(?i)(?<!\w)(?:trong đó|trong đó có|khoảng|gần|hơn|chiếm|giảm|còn|bằng|mới|được|cắt|lấy|cho|thêm|đổ|dùng|chỉ"
    r"|phân số|cộng|trừ|uống|ăn|tức|gấp|là khoảng)"
    r"(?: đi| lại| khoảng| lên)? $"
)
DAY_BEFORE = re.compile(r"(?i)(?<!\w)(?:ngày|mùng|mồng|ngày:)[ \u00a0]$")
DAY_NEAR = re.compile(
    r"(?i)(?<!\w)(?:ngày|mùng|mồng|ngày:|hôm|sáng|trưa|chiều|tối|đêm|chủ nhật|cn|thứ \w+),?[ \u00a0(]+$"
)
# Sites for bets are named with numbers that go digit by digit: "789Bet", "Vn168", "nohu90".
BETS = re.compile(
    r"(?i)(?<!\w)(?:nhà cái|cá cược|casino|game bài|nổ hũ|lô đề|đánh bài|cổng game|tài xỉu|slot|nhacai|đăng nhập"
    r"|rút tiền|khuyến mãi|tín không)(?!\w)"
    r"|(?<=[a-z\d])(?:bet|win|club|casino|nohu|vip)(?!\w)|(?<!\w)(?:nohu|bet|casino)"
)
HOLIDAYS = {(30, 4), (1, 5), (2, 9), (8, 3), (20, 10), (20, 11), (14, 2), (1, 6), (19, 8), (27, 7), (22, 12), (10, 3)}
LENGTH = re.compile(
    r"(?i)(?<!\w)(?:dài|thời lượng|video|clip|đoạn|phút thứ|hết|kỷ lục|thành tích|trong|pace|chạy)[^.!?\n\d]{0,20}$"
)
EACH = re.compile(
    r"(?<=[^\W_])"
    + S
    + "/"
    + S
    + r"(?=(?:1 )?(?:ngày|lần|tháng|năm|giờ|phút|giây|người|kg|đêm|tuần|buổi|hộp|cái|chiếc|chuyến|suất"
    r"|khách|lớp|tiết|bé|ly|cốc|phần|lượt|vé|đơn|chỉ|lượng|căn|phòng|bàn|trận|gói|chai|con|cây|sào|ha|quý|mùa|khóa"
    r"|set|bộ"
    r"|viên|đầu người|cặp|bạn|em|học sinh|m2|m²|lít|km|đôi|thùng|bao|bịch|túi|lon|tờ|bài|trang)(?!\w))"
)
PER = r"(?:/" + S + r"(?P<per>(?![A-ZĐ]{2,}(?!\w))[^\W\d_]+\d?[²³]?(?: [^\W\d_]+(?=[ ]*[,.;)\n]|$))?))"
ROMAN = r"(?=[IVXLCDM])(?:X{0,3})(?:IX|IV|V?I{0,3})"
LOADS = re.compile(r"(?i)(?<!\w)(?:xe|tải|hàng|nặng|cẩu|thép|gạo|lúa|cá|xi măng|container|cont)(?!\w)[^.!?\n]{0,25}$")
KINGS = re.compile(
    r"(?:Elizabeth|Louis|Henry|George|Edward|William|Charles|James|Philip|Paul|Phaolô|Napoleon|Nicholas|Rama|Ramses"
    r"|Benedict|Biển Đức|John|Gioan|Peter|Pius|Catherine|Ekaterina|Pyotr|Pi-e|Felipe|Mary|Leopold|Wilhelm"
    r"|Friedrich) $"
)
HAN = ["", "nhất", "nhị", "tam", "tứ", "ngũ", "lục", "thất", "bát", "cửu", "thập"]
ROMAN_WORD = re.compile(
    r"(?i)(?:thế kỷ|thế kỉ|tk|chương|đại hội|quý|khóa|khoá|lần thứ|thứ|hồi|phần|thế chiến|tập|bậc|độ|loại|hạng|cấp"
    r"|kỳ|kì|vùng"
    r"|mục|quyển|bài|điều|giai đoạn|nhóm|type|tuýp|đầu|giữa|cuối|từ|đến|và|sang|học kỳ|hk|khu|kỳ họp thứ|đệ|world war"
    r"|huân chương|quân khu|part|ii|iv|vi|xi{0,3}|xix|xv|xx)[ ,–-]*$"
)
NOT_ROMAN = {
    "I",
    "V",
    "X",
    "L",
    "C",
    "D",
    "M",
    "CV",
    "DI",
    "MI",
    "CD",
    "DC",
    "LI",
    "MC",
    "XL",
    "MM",
    "CC",
    "DM",
    "MD",
    "LL",
}
SAME_SIGNS = {
    "+": "cộng", "-": "trừ", "−": "trừ", "–": "trừ", "x": "nhân", "×": "nhân", "*": "nhân", ":": "chia", "÷": "chia",
    "/": "chia", "=": "bằng", "X": "nhân", ">": "lớn hơn", "<": "nhỏ hơn", "≥": "lớn hơn hoặc bằng",
    "≤": "nhỏ hơn hoặc bằng",
}  # fmt: skip


def small(number: int, *, padded: bool) -> str:
    """A number up to 999; `padded` when something stands before it: "không trăm linh năm"."""
    hundreds, rest = divmod(number, 100)
    tens, ones = divmod(rest, 10)
    out = [f"{DIGITS[hundreds]} trăm"] if hundreds or padded else []
    if tens > 1:
        out.append(f"{DIGITS[tens]} mươi")
        if ones:
            out.append({1: "mốt", 4: "tư", 5: "lăm"}.get(ones, DIGITS[ones]))
    elif tens:
        out.append("mười")
        if ones:
            out.append("lăm" if ones == 5 else DIGITS[ones])
    elif ones:
        out.append(("linh " if out else "") + DIGITS[ones])
    return " ".join(out)


def say(number: int) -> str:
    if not number:
        return DIGITS[0]
    out: list[str] = []
    high, low = divmod(number, 10**9)
    if high:
        out.append(f"{say(high)} tỷ")
    for size, name in ((10**6, " triệu"), (10**3, " nghìn"), (1, "")):
        part, low = divmod(low, size)
        if part:
            out.append(small(part, padded=bool(out)) + name)
    return " ".join(out)


def spell(digits: str) -> str:
    return " ".join(DIGITS[int(d)] for d in digits if d.isdigit())


def month(number: int) -> str:
    return f"tháng {'tư' if number == 4 else say(number)}"


def value(text: str, *, unit: str = "") -> str:
    """The words for a number as people write it."""
    text = re.sub(r"[ \u00a0]", "", text)
    whole, decimals, dot = text, "", ""
    if re.fullmatch(r"\d{1,3}(?:\.\d{3})+(?:,\d+)?", text):
        whole, _, decimals = text.replace(".", "").partition(",")
        dot = ","
    elif re.fullmatch(r"\d{1,3}(?:,\d{3}){2,}", text):
        whole = text.replace(",", "")
    elif found := re.fullmatch(r"([1-9]\d{0,2}),(\d{3})", text):
        if unit in {"%", "kg", "m", "km", "l", "L"}:
            whole, decimals, dot = found[1], found[2], ","
        else:
            whole = found[1] + found[2]
    elif found := re.fullmatch(r"(\d+)([.,])(\d+)", text):
        whole, dot, decimals = found.groups()
    said = say(int(whole))
    if decimals:
        short = len(decimals) == 1 or (len(decimals) == 2 and decimals[0] != "0")
        said += f" {'phẩy' if dot == ',' or unit else 'chấm'} {say(int(decimals)) if short else spell(decimals)}"
    return said


class Rules(rules.Rules):
    alone = True

    def __init__(self, language: rules.Language) -> None:
        super().__init__(language)
        self.steps: list[tuple[re.Pattern[str], Callable[[re.Match[str]], str | None]]] = [
            (re.compile(what), by)
            for what, by in (
                (r"(?<!\w)(TCVN|QCVN|ISO|ASTM)( ?)(\d{1,5}):((?:19|20)\d\d)(?![\w/])",
                 lambda m: f"{m[1]} {self._groups(m[3]) if len(m[3]) > 2 else say(int(m[3]))} năm {say(int(m[4]))}"),
                (rf"{VERSE}(\d{{1,3}}):(\d{{1,3}})(?:-(\d{{1,3}}))?(?!\w)",
                 lambda m: f"{say(int(m[1]))} câu {say(int(m[2]))}" + (f" đến {say(int(m[3]))}" if m[3] else "")),
                (r"(?:(?<=[Đđ]iều )|(?<=[Kk]hoản ))\d{1,3}(?:, ?\d{1,3})+(?!\w|[.,/]\d)",
                 lambda m: ", ".join(say(int(n)) for n in m[0].split(","))),
                # A sum of a file or a key: "a1131ef3cd33e2f01fc6".
                (r"(?<!\w)(?=[a-f]*\d)(?=\d*[a-f])[\da-f]{12,}(?!\w)",
                 lambda m: re.sub(r"\d+", lambda run: f" {spell(run[0])} ", m[0]).strip()),
                (r"(?<!\w)1-0-2(?![\w/-])", lambda _m: "một không hai"),
                (r"(?<![\w@./-])([^\W\d_]+)(88|888|8888)(?![\w@]|[./]\w)", lambda m: f"{m[1]} {spell(m[2])}"),
                (r"(?<![\w@./-])((?!(?i:top|covid|sars)\d)[A-Za-z]{2,})(\d{2,3})(?![\w@]|[./]\w)", self._bet),
                (r"(?<![\w@.,/-])()(\d{2,4})(?=(?i:bet|win|club|vip|vin|casino|nohu|king|sun|loto|game)(?!\w))",
                 self._bet),
                (r"(?<![\w.,/-])\d+[.,]\d+(?:\*[\d.,:/-]*\d){1,2}(?![\w*])", self._odds),
                (r"(?<![\w.,/:-])0 ?: ?(\d)/([24])(?![\w/])",
                 lambda m: f"không, {say(int(m[1]))} phần {'tư' if m[2] == '4' else say(int(m[2]))}"),
                (r"(?<![\w.,/*])([1-5])\*(?![\w*]| ?\d)", lambda m: f"{say(int(m[1]))} sao"),
                (rf"(?<=[^\W\d_])/({NUM}){S}({SIZE_UNIT})", self._choice),
                (r"(?<![\w.,/-])(\d{1,3})/(\d{1,3})" + S + r"(Hz|GB|TB|MB|ml|kg|Kg|KG|cm|mm|W|V|mg)(?!\w|/)",
                 lambda m: f"{say(int(m[1]))}, {say(int(m[2]))} {UNITS[m[3]]}"),
                ((r"(?i)(?:(?<=mùa giải )|(?<=mùa bóng )|(?<=mùa )|(?<=niên khóa )|(?<=năm học ))"
                 r"((?:20)?\d\d)/(\d\d)(?![\w/])"),
                 lambda m: f"{say(int(m[1]))}, {say(int(m[2]))}" if (int(m[1]) + 1) % 100 == int(m[2]) else None),
                (r"(?<![\w.,:/-])(\d{1,2})\.([0-5]\d)" + S + r"(?P<half>AM|PM|am|pm)(?!\w)",
                 lambda m: self._time(m) if int(m[1]) < 13 else None),
                (r"^\d{1,2}/(?= )", lambda m: f"{say(int(m[0][:-1]))}."),
                (r"(?<!\w)([Tt])háng (1[0-2]|0?[1-9])\.((?:19|20)\d\d)(?!\w|\.\d)",
                 lambda m: f"{m[1]}{month(int(m[2]))[1:]} năm {say(int(m[3]))}"),
                (r"(?<!\w)KM(?=\d(?!\w))", lambda _m: "KM "),
                (r"(?<![\w.,/-])(\d{1,2})/(\d{1,2})/(?=" + LUNAR.pattern[2:] + ")",
                 lambda m: f"{self._day(m, int(m[1]))} {month(int(m[2]))} năm " if 0 < int(m[2]) < 13 else None),
                (r"\*#?\d{2,}#", lambda m: "sao " + ("thăng " if "*#" in m[0] else "") + spell(m[0]) + " thăng"),
                (r"(?<![\w.+-])(?:\(\+84\)|(?:\+|00)84)[ .-]?\(?0?\)?\d{1,3}(?:[ .-]?\d{2,4}){2,3}(?!\d)",
                 self._phone),
                (r"(?<![\w.+,-])\(?0\d{2,3}\)?(?:[ .-]?\d{2,4}){2,3}(?![\d]|[.,-]\d)", self._phone),
                (r"(?<![\w.+,-])(?:\(0\d{1,2}\)|0\d)[ .-]?(?:\d[ .-])?\d{3,4}[ .-]\d{4}(?!\d|[.,-]\d)", self._phone),
                (r"(?<![\w.+,-])0\d{3}(?: ?[.-] ?\d{3}){2}(?!\d|[.,-]\d)", self._phone),
                (r"(?<![\w.+,-])1[89]00(?:[ .-]?\d{2,4}){1,3}(?!\d|[.,]\d)", self._phone),
                (r"(?<![\w.+,-])0\d{1,2}\.\d{7,8}(?!\d|[.,]\d)", self._phone),
                ((r"(?:(?<=Hà Nội )|(?<=Hồ Chí Minh )|(?<=HCM )|(?<=Đà Nẵng )|(?<=Việt Nam )|(?<=Vietnam ))\d{5,6}"
                  r"(?=, Vi[eệ]t ?[Nn]am|, VN|\.?$)"),
                 lambda m: spell(m[0])),
                (r"(?<![\w.,-])\d{2}-?[A-ZĐ]{1,2}\d?[ -]{1,3}\d{3}\.?\d{1,2}(?!\w)", self._plate),
                (r"(?<![\w.,/-])24/7(?![\w/])", lambda _m: "hai mươi tư trên bảy"),
                (r"(?i)(?<=\d)°" + S + r"(\d{1,2})[′']" + S + r"(?:(\d{1,2})[″\"])?",
                 lambda m: f" độ {say(int(m[1]))} phút" + (f" {say(int(m[2]))} giây" if m[2] else "")),
                (r"(?<![\w.,/-])(\d+)/((?:19|20)\d\d)/([A-ZĐ][\w&-]*)",
                 lambda m: f"{say(int(m[1]))} trên {say(int(m[2]))} {m[3]}"),
                (r"(?<![\w.,/-])(\d+[.,]\d+)/(\d+(?:[.,]\d+)?)(?![\w/])",
                 lambda m: f"{value(m[1])} trên {value(m[2])}"),
                (r"(?<![\w.,:/])(\d+):(\d+(?:\.\d{3})*)(?![\w:]|[.,]\d)", self._ratio),
                ((r"(?<![\w.,/-])(\d{2,3})[-–](\d{2,3})[-–](\d{2,3})(?![\w/-]"
                    r"|[.,]\d)"), lambda m: ", ".join(say(int(n)) for n in m.groups())),
                ((r"(?<![\w.,/-])([2-7])-([2-7])-([2-7])(?![\w/-]"
                    r"|[.,]\d)"), lambda m: ", ".join(say(int(n)) for n in m.groups())),
                (r"(?<!\w)VN(?= \d{2,4}(?!\w))", lambda _m: "VN"),
                (r"(?<=\d)-(I{1,3}|IV|V)(?![\w-])", lambda m: f" {say(from_roman(m[1]))}"),
                (r"(?<![\w.])([IVX]+)\.(\d{1,2})(?!\w|[.,]\d)",
                 lambda m: f"{say(from_roman(m[1]))} chấm {say(int(m[2]))}"),
                (r"(?<![\w.,/-])(\d{1,3})['’′](\d{2})(?:[\"”″]|'')?(\d{2})?(?!\w)",
                 lambda m: f"{say(int(m[1]))} phút {say(int(m[2]))} giây" + (f" {say(int(m[3]))}" if m[3] else "")),
                (r"(?<![\w.,/-])(\d{1,3})\"(\d{2})(?!\w)", lambda m: f"{say(int(m[1]))} giây {say(int(m[2]))}"),
                (r"(?<!\w)PM ?(2[.,]5|10)(?!\w)", lambda m: f"PM {value(m[1].replace(',', '.'))}"),
                (r"(?<![\w.])(?!(?!192\.168)\d{1,3}(?:\.\d{3}){3}(?!\d))\d{1,3}(?:\.\d{1,3}){3}(?![\w.]*\d)",
                 lambda m: " chấm ".join(say(int(n)) for n in m[0].split("."))),
                ((r"(?<![\w@./-])(?![ckm]?m[23](?!\w))([a-zđ]{2,})(\d{1,8})(?![\w@]"
                    r"|[./]\w)"), lambda m: f"{m[1]} {self._groups(m[2]) if len(m[2]) > 2 else say(int(m[2]))}"),
                (r"(?<![\w.])TS(?= [A-ZĐ][^\W\d_A-Z])", lambda _m: "Tiến sĩ"),
                # Dates.
                (r"(?<!\w)([Tt])háng" + S + r"(\d{1,2})" + S + "[-–]" + S + r"(\d{1,2})/((?:19|20)\d\d)(?![\w/])",
                 lambda m: f"{m[1]}{month(int(m[2]))[1:]} đến {month(int(m[3]))} năm {say(int(m[4]))}"),
                (r"(?<![\w.,/-])([1-9])/([2-9]|10)(?=" + S + UNIT + ")" + S + "(" + UNIT + ")",
                 lambda m: f"{say(int(m[1]))} phần {'tư' if m[2] == '4' else say(int(m[2]))} {UNITS[m[3]]}"),
                (r"(?i)(?:(?<=bảo hành )|(?<=kỳ hạn )|(?<=trả góp ))(\d{1,2})T(?!\w)",
                 lambda m: f"{say(int(m[1]))} tháng"),
                (r"(?<![\w.,/-])(\d{4})-(\d{1,2})-(\d{1,2})(?![\w/-])", self._iso),
                (r"(?i)(?<=ngày )(\d{1,2})( )(\d{1,2}) ((?:19|20)\d\d)(?![\w/-]|[.,]\d)", self._date),
                (r"(?<![\w.,/-])(?<!- )(\d{1,2})( - )(\d{1,2}) - ((?:19|20)\d\d)(?![\w/-]| -)", self._date),
                (r"(?<![\w.,/-])(?!1[5-9]|20)(\d\d)()(\d\d)-(20[0-3]\d)(?![\w/-])", self._date),
                # "Thg 9 24, 2021" on the pages of Google.
                (r"(?<!\w)(?:thg|Thg|tháng|Tháng) (1[0-2]|[1-9]) ([12]\d|3[01]|[1-9]), ((?:19|20)\d\d)(?!\w|[.,]\d)",
                 lambda m: f"ngày {say(int(m[2]))} {month(int(m[1]))} năm {say(int(m[3]))}"),
                ((r"(?<!\w)(?:thg|Thg|(t|T)háng|THÁNG) (1[0-2]|0?[1-9]),? ((?:19|20)\d\d)"
                 r"(?!\w|[.,/-]\d| ?(?:người|đồng))"),
                 lambda m: ("T" if m[1] == "T" else "t") + f"{month(int(m[2]))[1:]} năm {say(int(m[3]))}"),
                # "từ 1.7 đến 15.8": the days show that these are dates.
                (r"(?i)(?<=từ )(\d{1,2})\.(\d{1,2})(?= (?:đến|tới) \d{1,2}\.\d{1,2}(?:[,;)\n]|\.?$|\. ))",
                 self._span_day),
                (r"(?i)(?:(?<=đến )|(?<=tới ))(\d{1,2})\.(\d{1,2})(?=[,;)\n]|\.?$|\. )", self._span_day),
                (r"(?<![\w.,/-])(\d{1,2})([/.-])(\d{1,2})\2(\d{4}|\d{2})(?![\w/-]|\.\d)", self._date),
                (r"(?<![\w.,/-])(?<!/ )(\d{1,2})( / )(\d{1,2}) / ((?:19|20)\d\d)(?![\w/-]| /)", self._date),
                # "10.1 đến 12.1.2024"
                (r"(?<![\w.,/-])(\d{1,2})\.(\d{1,2})(?= ?(?:đến|tới|[-–]) ?(?:hết )?(?:ngày )?\d{1,2}\.\d{1,2}\.\d{4})",
                 self._dot_day),
                (r"(?<![\w.,/-])(\d{1,2})[-–](\d{1,2})\.(\d{1,2})\.((?:19|20)\d\d)(?![\w/-]|\.\d)",
                 lambda m: f"{self._day(m, int(m[1]))} đến {say(int(m[2]))} {month(int(m[3]))} năm {say(int(m[4]))}"
                 if 0 < int(m[3]) < 13 else None),
                (r"(?<!\w)[xX](\d{1,3}(?:[.,]\d{3})+)(?!\w|[.,]\d)", lambda m: f"nhân {value(m[1])}"),
                (r"(?i)(?:(?<=iphone )|(?<=ip ))(\d{1,2})s(?!\w)", lambda m: f"{say(int(m[1]))} S"),
                (r"(?<![\w.,/-])(\d{1,2})(?:/(\d{1,2}))?" + S + "[-–]" + S
                  + r"(\d{1,2})/(\d{1,2})(?:/(\d{4}))?(?![\w/-])",
                 self._days),
                (r"(?<!\w)([Qq]uý |Q)([1-4]|IV|I{1,3})[/-]((?:19|20)\d\d)(?![\w/-])", self._quarter),
                (r"(?<![\w.,/-])(?P<t>[Tt]háng |[Tt]\.?)?(0?[1-9]|1[0-2])[/-]((?:19|20)\d\d)(?![\w/-])", self._month),
                (r"(?<![\w.,/-])((?:1[0-9]|20)\d\d)" + S + r"[-–/]" + S + r"((?:1[0-9]"
                    r"|20)\d\d)(?![\w/-])", self._years),
                (r"(?<![\w.,/-])(\d{1,2}) 1/2 ([^\W\d_]+)", lambda m: f"{say(int(m[1]))} {m[2]} rưỡi"),
                (r"(?<![\w.,/-])(\d{1,3})/(\d{1,4})(/\d{1,3})?([A-Z])?(?![\w/]|[.,]\d)", self._slash),
                (r"(?<![\w.,/-])(\d{1,2})[-.](\d{1,2})(?![\w/-]|[.,]\d)", self._dash_date),
                (r"(?<!\w)T([2-7])" + S + "[-–]" + S + r"(?:T([2-7])|(CN))(?!\w)", self._weekdays),
                ((r"(?i)(?:(?<=đầu )|(?<=cuối )|(?<=giữa )|(?<=lương )|(?<=tiền nhà )|(?<=hết )"
                    r"|(?<=trong ))[tT]([1-9]|1[0-2])(?![\w/.-])"),
                 lambda m: month(int(m[1]))),
                (r"(?<!\w)t([2-7])" + S + "[-–]" + S + r"(?:t([2-7])|(cn))(?!\w)", self._weekdays),
                ((r"(?:(?<=sáng )|(?<=trưa )|(?<=chiều )|(?<=tối )|(?<=đêm )|(?<=, )|(?<=và )|(?<=từ )|(?<=đến )"
                    r"|(?<=tới )|(?<=vào )|(?<=hẹn )|^)t([2-7])(?!\w|[./-])"), self._weekday),
                (r"(?<!\w)t([2-7])(?= (?:cn|t\d|này|với|và|đến|tới)(?!\w)|, ?t\d)", self._weekday),
                (r"(?<!\w)t([89]|1[0-2])(?![\w/.-])", self._weekday),
                (r"(?<!\w)(thg|Thg|th) ?([1-9]|1[0-2])(?![\w.-])", self._short_day),
                (r"(?<!\w)T([2-9]|1[0-2])(?![\w/.-])", self._weekday),
                ((r"(?i)(?:(?<=lễ )|(?<=dịp ))((?:30[.-]4|1[.-]5|2[.-]9|8[.-]3|20[.-]10|20[.-]11"
                    r"|14[.-]2|1[.-]6))(?![\w/-]|[.,]\d)"),
                 lambda m: f"{say(int(re.split('[.-]', m[1])[0]))} {month(int(re.split('[.-]', m[1])[1]))}"),
                (r"(?<!\w)(hk|HK) ?([12]|I{1,2})(?!\w)",
                 lambda m: "học kỳ " + ("một" if m[2] in {"1", "I"} else "hai")),
                ((r"(?i)(?<!\w)sn:? ?(?=(?:\d\d?[/-]\d\d?[/-])?(?:19"
                    r"|20)\d\d)"),
                     lambda m: "sinh ngày " if re.match(r"\d\d?[/-]", m.string[m.end() :]) else "sinh năm "),
                (r"(?<!\w)(?:sn|SN)(?!\w)(?! ?\d)", lambda _m: "sinh nhật"),
                (r"(?<=sau )CN(?!\w)|(?<=trước )CN(?!\w)|(?<=đầu )CN(?!\w)", lambda _m: "Công nguyên"),
                (r"(?<![\w.,:/])(\d{1,2})((?::\d{1,2}){2,})(?![\w:])", self._parts),
                (r"(?<![\w@./-])([A-ZĐ]{1,3})(\d{1,3})\.(\d{1,4})(?!\w|[.,]\d)",
                 lambda m: f"{m[1]} {say(int(m[2]))} chấm {spell(m[3]) if m[3][0] == '0' else say(int(m[3]))}"),
                (r"(?i)(?<!\w)(thứ|tháng|quý)" + S + r"([1-9]|1[0-2])(?:" + S + r"[-–]" + S
                 + r"(?:(?:thứ|tháng|quý) )?([1-9]|1[0-2]))?(?![\w/]|[.,:]\d)", self._ordinal),
                (r"(?i)(?<!\w)(ngã) ?4(?!\w|[.,/]\d)", lambda m: f"{m[1]} tư"),
                (r"(?<!\w)(\d)[Nn](\d)[ĐđDd](?!\w)", lambda m: f"{say(int(m[1]))} ngày {say(int(m[2]))} đêm"),
                (r"(?<!\w)[tT] ?([2-7])(?= (?:này|tuần|tới|sau)(?!\w))", self._weekday),
                (r"(?i)(?<!\w)(hạng|giải) (1)(?![\w/]|[.,]\d)", lambda m: f"{m[1]} nhất"),
                ((r"(?<![\w.,/-])\d{1,2}(?:,\d{1,2}){2,}(?![\w/-]"
                    r"|[.,]\d)"), lambda m: ", ".join(say(int(n)) for n in m[0].split(","))),
                (r"(?<=\d)" + S + r"mmHg(?!\w)", lambda _m: " mi li mét thủy ngân"),
                # Times.
                (r"(?<![\w.,:/])(\d{1,2}):([0-5]\d):([0-5]\d)(?![\w:])", self._hms),
                (r"(?<![\w.,:/])(\d{1,3})(?:" + S + r"[hHg:]" + S + r"|" + S + r"giờ" + S + r")([0-5]\d)(?:" + S
                 + r"(?:phút|ph|p|'|’|m)(?![^\W\d_]))?(?:" + S + r"(?P<half>AM|PM|am|pm|SA|CH)(?!\w))?(?!\d|:\d"
                     r"|[^\W\d_])",
                 self._time),
                (r"(?<![\w.,:/])(\d{1,2})[hH](?=" + S + r"[-–]" + S + r"\d{1,2}(?:[hHg:]\d|g"
                    r"|:))", lambda m: f"{say(int(m[1]))} giờ"),
                (r"(?<![\w.,:/])(\d{1,2})" + S + r"(?P<half>AM|PM|am|pm)(?!\w)", self._half),
                (r"(?i)(?:(?<=lúc )|(?<=sau )|(?<=trước )|(?<=cửa ))(\d{1,2})g(?!\w)",
                 lambda m: f"{say(int(m[1]))} giờ"),
                (r"(?<![\w.,/-])(\d{1,2})th(?!\w)", lambda m: f"{say(int(m[1]))} tháng"),
                (r"(?<![\w.,/-])(\d{1,3})(?:p|ph|phút)(\d{1,2})(?:s|giây)?(?!\w|[.,/]\d)",
                 lambda m: f"{say(int(m[1]))} phút {say(int(m[2]))} giây"),
                ((r"(?<![\w.,/-])(\d{1,2})r(?= (?:sáng|trưa|chiều|tối|đêm|nh[éa]|thôi|mai|là|có|ở|đi|thứ"
                    r"|t\d))"), lambda m: f"{say(int(m[1]))} rưỡi"),
                ((r"(?i)(?:(?<=lúc )|(?<=hẹn )|(?<=tới )|(?<=đến )|(?<=từ )|(?<=trước )"
                    r"|(?<=sau ))(\d{1,2})r(?!\w)"), lambda m: f"{say(int(m[1]))} rưỡi"),
                (r"(?<![\w.,/])(\d{1,2})g(?!\w)", self._hour_g),
                # "1,8 lít/100km"
                (r"(?<=[^\W\d_])/(\d+) ?(" + UNIT + ")", lambda m: f" trên {say(int(m[1]))} {UNITS[m[2]]}"),
                (r"(?<![\w/])(?<!\d[ \u00a0])(?:km|m|cm|mm)[23²³](?!\w)", lambda m: UNITS[m[0]]),
                # "2tr5", "1m75", "3 tỷ 2", "2k5".
                (r"(?<![\w.,/-])(\d+)" + S + r"(tr|Tr|triệu|tỷ|tỉ|k|K|m)(\d{1,3})(?:k|K)?(?!\w|/\d"
                    r"|[.,]\d)", self._glued),
                (r"(?<![\w.,/-])(\d+)(kg|cân|h|l)([1-9])(?!\w|/\d|[.,]\d)", self._glued),
                # Sums.
                (r"(?<![\w.,/:$€£-])(?<!\d )(?:√?\d+(?:[.,]\d+)?[a-z²³]?|[a-z][²³]?"
                    r"|\(" + S + r"\d+[a-z]?)(?:" + S + r"(?:[-+−–×xX*:÷/><≥≤()]|=(?!>))" + S
                 + r"(?:√?\d+(?:[.,]\d+)?[a-z²³]?|[xyzabcn][²³]?|\(|\)|\?)?)+(?![\w%/]|[.,:]\d)", self._sum),
                ((rf"(?<![\w.,/-])(\d+(?:[.,]\d+)?)(?:{S}{SIZE_UNIT})?"
                 rf"(?:{S}[xX×*]{S}(?:\d+(?:[.,]\d+)?)(?:{S}{SIZE_UNIT})?){{1,3}}(?!\w)"),
                 self._size),
                # Money before the number.
                (r"(?<!\w)(US\$|\$|€|£|¥)" + S + rf"({NUM})(?:{S}({BIG})(?!\w))?", self._sign),
                (r"(?<!\w)[vV]\d+\.\d+(?!\w|\.\d)",
                 lambda m: "phiên bản " + " chấm ".join(say(int(n)) for n in m[0][1:].split("."))),
                (r"(?<!\w)(?:(?:XS|xs)(MT|MB|MN|mt|mb|mn)|(?<=xổ số )(MT|MB|MN))(?!\w)",
                 lambda m: "xổ số " * bool(m[1]) + "miền "
                 + {"T": "Trung", "B": "Bắc", "N": "Nam"}[(m[1] or m[2])[1].upper()]),
                (r"(?<!\w)(DT|MT)(?=:?" + S + r"\d+(?:[.,]\d+)?" + S + r"(?:m|[x×]))",
                 lambda m: {"DT": "diện tích", "MT": "mặt tiền"}[m[1]]),
                (r"(?<!\w)(CK|LH)(?=:?" + S + r"\d)", lambda m: {"CK": "chuyển khoản", "LH": "liên hệ"}[m[1]]),
                (r"(?<![\w.,])(?!\d{1,3}(?:\.\d{3})+(?!\d))[vV]?\d{1,3}(?:\.\d{1,3}){2,}(?!\w|\.\d)", self._version),
                (START + r"(\d{1,3})" + S + r"[-–]" + S + r"(\d{1,3})(?![\w/-]|[.,:]\d"
                    r"|" + S + UNIT + ")", self._pair),
                (r"(?<=[gG]ửi )\d{4}(?!\w)|(?<=tới )\d{4}(?= để)", lambda m: spell(m[0])),
                ((rf"(?<![\w.,/:])(?P<minus>[-−–](?=\d))?(?P<a>{NUM})(?P<ua>{S}(?:{BIG}(?![^\W\d_])|{UNIT}))?"
                 rf"(?:{S}[-–~]{S}(?P<b>{NUM})(?P<ub>{S}(?:{BIG}(?![^\W\d_])"
                 rf"|{UNIT}))?)?(?:{S}(?P<money>{MONEY}))?{PER}?"),
                 self._amount),
                ((r"(?<![\w@./-])([A-ZĐ][A-Za-zĐđ]{0,9}|[A-Z]\d[A-Z])([ -]?)(\d{1,8})([A-Za-z]{0,2})(?![\w@]"
                    r"|[./]\w)"), self._code),
                (r"(?<![\w@./-])(\d{1,3})(G|D|K|A|B|C|P|E|S|F|H|R|T)(\d*)(?!\w)", self._letter),
                ((r"(?i)(?:(?<=nhiêu )|(?<=mấy )|(?<=vài )|(?<=chục )|(?<=trăm )|(?<=rưỡi )|(?<=nửa )|(?<=nghìn )"
                    r"|(?<=ngàn )|(?<=triệu )|(?<=tỷ )|(?<=mỗi )|(?<=từng )|(?<=một ))"
                 r"(?:kg|km|cm|mm|ml|km/h|mg|GB|MB|kWh|USD|VND|VNĐ|ha)(?!\w)"), lambda m: UNITS.get(m[0])),
                (r"(?<=\d)/(?=[A-ZĐ]{2})", lambda _m: " trên "),
                (r"(?<![\w+])\+(?=\d[\d.,]*%)", lambda _m: "tăng "),
                (r"(?<![\w+])\+(?=\d)", lambda _m: "cộng "),
                ((r"(?<=\d[kK])\+(?![\w+])|(?<=\dtr)\+(?![\w+])|(?<=\d%)\+(?![\w+])"
                    r"|(?<=\dđ)\+(?![\w+])"), lambda _m: " trở lên"),
                (r"(?<=[^\W_])/(?=\d)",
                 lambda m: None if re.search(r"\.[a-z]{2,}\S*$", ahead(m.string, m.start())) else " trên "),
                (r"(?<=[A-ZĐ]{2})-(?=\d{4})", lambda _m: " "),
                (r"\d+", self._left),
            )
        ]  # fmt: skip
        self.romans = re.compile(rf"(?<![\w.'-])({ROMAN})(?![\w'])")

    def prepare(self, text: str) -> str:
        text = unicodedata.normalize("NFC", text).replace("\u202f", " ")
        text = re.sub(r"(?<=\d) ?½", ",5", text)
        for sign, by in (("½", "1/2"), ("¼", "1/4"), ("¾", "3/4"), ("⅓", "1/3"), ("⅔", "2/3")):
            text = text.replace(sign, by)
        # "&" is " và " by now, with a space too many in "A & B".
        text = re.sub(r"(?<![^\s])[ \u00a0]?và (?: (?=\S))?", "và ", text) if "  và" in text or "và  " in text else text
        # A minus sign inside a date.
        text = re.sub(r"(?<!\d)(\d\d?)[−‐‑](\d\d?)[−‐‑](\d{4})(?!\d)", r"\1-\2-\3", text)
        # A word glued to a date: "18-09-2023Kỳ lạ".
        text = re.sub(
            r"(?<![\w./-])(\d\d?([/.-])\d\d?\2(?:19|20)\d\d)(?=([^\W\d_]))",
            lambda m: m[1] + " " * m[3].isupper(),
            re.sub(r"(?<!\d)(\d{4}-\d\d-\d\d)T(?=\d\d:)", r"\1 ", text),
        )
        text = DOTTED.sub(r"\1.", text)
        text = re.sub(r"(?<![\w.])P\. ?(?=\d{4}(?![\d.,]*\d))", "phòng ", text)
        # "2.000 000" and "10 .000" are left as people wrote them.
        return re.sub(r"(?<=\d)\+(?![\w+])(?! ?\d)", " cộng", text)

    def fixed(self, text: str) -> list[Found]:
        taken = bytearray(len(text) + 1)
        for m in GIANT.finditer(text):
            taken[m.start() : m.end()] = b"\1" * len(m[0])
        out: list[Found] = []

        def add(start: int, end: int, said: str) -> None:
            if any(taken[start:end]):
                return
            taken[start:end] = b"\1" * (end - start)
            if start and text[start - 1].isalpha() and said[:1].isalpha():
                said = " " + said
            if text[end : end + 1].isalpha() and said[-1:].isalpha():
                said += " "
            out.append(Found(start, end, None, said))

        for m in OFFICE.finditer(text):
            add(m.start(), m.end(), DATA["offices"][re.sub(r" ?và ?", "&", m[0])])
        for what, by in self.steps:
            for m in what.finditer(text):
                if m.end() > m.start() and not any(taken[m.start() : m.end()]) and (said := by(m)) is not None:
                    add(m.start(), m.end(), said)
        for m in EACH.finditer(text):
            if not re.search(r"(?<!\w)(?:tháng|ngày)$", text[: m.start()][-8:]) and not taken[m.end()]:
                add(m.start(), m.end(), " một ")
        for m in NUMBER_AFTER.finditer(text):
            # "nhà cái K8vina", "Detective K 3"
            if m[0][0] == "K" and (m[0] == "K " or (m[0] == "K" and re.match(r"\d+[A-Za-z]", text[m.end() :]))):
                continue
            word = BEFORE[m[0].strip(" \u00a0")].strip()
            if word.startswith("đường ") and text[: m.start()].lower().endswith("đường "):
                word = word[6:]
            if word == "phường" and re.match(r"\d{3}", text[m.end() :]):
                word = "phòng"
            add(m.start(), m.end(), word + " ")
        for m in self.romans.finditer(text):
            if m[1] and (said := self._roman_said(m)):
                add(m.start(), m.end(), said)
        for m in PLACE.finditer(text):
            # A name such as "H. Bình" often stands alone at the start or signs a text.
            if not text[: m.start()].strip() and not ADDRESS_AFTER.search(text[m.end() :]):
                continue
            # "2 H. Vì", "Hi-Q. Trong", "William H. Thomas"
            foreign = re.search(r"([A-Za-z]*[a-z]) $", text[: m.start()])
            if (foreign and not SYLLABLE.fullmatch(foreign[1])) or (
                re.search(r"\d $|[a-z]-$", text[: m.start()][-2:]) and m[0].endswith(" ")
            ):
                continue
            if re.search(r"(?:^|[.,:(–-] ?|[\w)]{2} )$", text[max(0, m.start() - 5) : m.start()]):
                add(m.start(), m.end(), PLACES[m[1]] + " ")
        # "a", "e" and "c" are people in a chat, and letters beside a formula or a list: "cạnh a và b".
        lettered = re.search(r"(?<![\w'’])[bdnxyz](?![\w'’])|(?<!\w)[a-z] ?[=,;] ?(?:[a-z](?!\w)|\d)", text)
        for m in SHORT.finditer(text):
            if not self._no_short(m, lettered=bool(lettered)):
                add(
                    m.start(),
                    m.end(),
                    "đội tuyển"
                    if m[0] == "ĐT" and TEAM.match(text[m.end() :])
                    else SHORTS[m[0].replace("\u00a0", " ")],
                )
        for m in re.finditer(r"(?<=\w) ?= ?(?=[\w$€£])|(?<= )[+](?= )|(?<=\w)%(?!\w)|(?<= )[%](?=\W|$)|(?<=\w)²", text):
            sign = m[0].strip()
            # "bs=1M" and "?id=5" are code.
            if m[0] == "=" and re.search(r"[A-Za-z_]{3}$|[?&][A-Za-z]+$", text[: m.start()]):
                continue
            words = {"=": " bằng ", "+": "cộng", "%": " phần trăm", "²": " bình phương"}
            add(m.start(), m.end(), words[sign])
        out.sort()
        for n in range(1, len(out)):
            if out[n - 1].end == out[n].start and out[n - 1].said.endswith(" "):
                out[n] = out[n]._replace(said=out[n].said.lstrip())
            # Two times or dates, such as 8:00-17:00.
            first, last = text[out[n - 1].start : out[n - 1].end], text[out[n].start : out[n].end]
            if text[out[n - 1].end : out[n].start] == " " and first[-1:].isdecimal() and last[:1].isdecimal():
                out[n] = out[n]._replace(start=out[n - 1].end, said=f", {out[n].said}")
                continue
            joint = re.fullmatch(r" ?[-–—] ?", text[out[n - 1].end : out[n].start])
            if joint and text[out[n - 1].start - 1 : out[n - 1].start] == "." and (first + last).isdecimal():
                out[n] = out[n]._replace(start=out[n - 1].end, said=f" đến {out[n].said.lstrip()}")
            elif (
                joint
                and min(len(re.sub(r"\D", "", part)) for part in (first, last)) > 7
                and "/" not in first + last
                and ("." not in first or first.lstrip("(+")[0] == "0")
            ):
                out[n] = out[n]._replace(start=out[n - 1].end, said=f", {out[n].said.lstrip()}")
            elif joint and joint[0] == "-" and first[0].isupper() and last[0].isdecimal():
                out[n] = out[n]._replace(start=out[n - 1].end, said=f" {out[n].said.lstrip()}")
            elif joint and re.match(r"\d", first) and re.match(r"\d", last) and re.search(r"\D", first + last):
                out[n] = out[n]._replace(start=out[n - 1].end, said=f" đến {out[n].said.lstrip()}")
        return out

    @staticmethod
    def _no_short(m: re.Match[str], *, lettered: bool) -> bool:
        """Tell whether these letters are something else than the short form."""
        text, short = m.string, m[0].replace("\u00a0", " ")
        before, after = text[max(0, m.start() - 60) : m.start()], text[m.end() :]
        # "huấn luyện viên (HLV)" has it in full already.
        if before.endswith("(") and after.startswith(")") and SHORTS[short].lower() in before.lower():
            return True
        if short in {"CN", "cn"}:
            return bool(re.match(r" [A-ZĐ]", after) or re.search(r"(?<!\w)(?:bằng|các|phí|ngành|thử ngay) $", before))
        if short == "TƯ":
            # The word "TƯ" in a title: "TƯ VẤN", "ĐẦU TƯ".
            return bool(re.match(r"[ -][A-ZĐÀ-Ỹ]{2,}(?!\w)", after) or re.search(r"[À-ỸĐ][A-ZÀ-Ỹ]*[ -]$", before))
        if short == "BTC":
            return bool(COINS.search(text) or re.search(r"[\d$] ?$", before))
        if short in {"SG", "CP"}:
            # The clubs "Paris SG" and "Sporting CP".
            return bool(re.search(r"(?:Paris|Sporting) $", before))
        if short == "vn":
            return before.endswith(". ")
        if len(short) > 1:
            return False
        if (
            lettered
            or LETTER_NAMED.search(before)
            or (re.match(r" ?[=+);]|[.:/](?= )", after) and not before.strip(" -•*"))
        ):
            return True
        if re.match(r" ?[=+);]", after) or (short == "e" and WORD_E.match(after)):
            return True
        if short == "a" and (re.match(r" ?(?:…|\.\.|[.!?] ?[\"”])", after) or re.search(r"(?i)(?<!\w)a $", before)):
            return True
        # Letters of an English sentence: "invite me a coffee".
        near = [re.findall(r"[^\W\d_]+", before)[-3:], re.findall(r"[^\W\d_]+", after[:60])[:3]]
        foreign = [[word.isascii() and not SYLLABLE.fullmatch(word) for word in side] for side in near]
        beside = bool(foreign[0] and foreign[0][-1] and foreign[1] and foreign[1][0])
        return beside or (sum(map(sum, foreign)) > 1 and all(word.isascii() for side in near for word in side))

    @staticmethod
    def _phone(m: re.Match[str]) -> str | None:
        digits = re.sub(r"\D", "", m[0])
        if not 8 <= len(digits) <= 13:
            return None
        plus = "cộng " if m[0].lstrip("(").startswith("+") else ""
        groups = [g for g in re.split(r"[ .()-]+", m[0].lstrip("(+")) if g]
        if len(groups) == 1:
            whole = groups[0]
            groups = [whole[:4], *re.findall(r"\d{3}\d?(?=\d{3}|$)|\d+", whole[4:])]
        return plus + ", ".join(spell(g) for g in groups)

    @staticmethod
    def _plate(m: re.Match[str]) -> str:
        found = re.match(r"(\d{2})-?([A-ZĐ]{1,2})(\d?)[ -]+([\d.]+)", m[0])
        assert found
        return f"{say(int(found[1]))} {found[2]}{' ' + spell(found[3]) if found[3] else ''}, {spell(found[4])}"

    @staticmethod
    def _day(m: re.Match[str], day: int) -> str:
        named = re.search(r"(?i)(?<!\w)(?:ngày:?|mùng|mồng|hôm)[ \u00a0]$", ahead(m.string, m.start()))
        return ("" if named else "ngày ") + say(day)

    @staticmethod
    def _bet(m: re.Match[str]) -> str | None:
        number = m[2]
        if not m[1]:
            return spell(number) if len(number) > 2 or number[0] == number[1] else None
        if not BETS.search(m.string) or int(number) < 60 or number.startswith("0"):
            return None
        return f"{m[1]} {spell(number)}"

    @staticmethod
    def _odds(m: re.Match[str]) -> str | None:
        """The odds "1.95*0.5-1*1.92", which are no sum."""
        text = m[0]
        if text.count("*") < 2 or re.match(r" ?=", m.string[m.end() :]):
            return None
        return ", ".join(
            re.sub(
                NUM,
                lambda n: value(n[0], unit="%"),
                part.replace("-", " đến ").replace(":", ", ").replace("/", " phần "),
            )
            for part in text.split("*")
        )

    @staticmethod
    def _choice(m: re.Match[str]) -> str | None:
        """The sizes "5L/6L" and "8GB/256GB", but "3g/100g" is a part of a hundred."""
        first = re.search(rf"(\d+){S}({SIZE_UNIT})$", ahead(m.string, m.start()))
        stores = {"GB", "TB", "Gb", "gb", "MB"}
        if not first or not (first[2].lower() == m[2].lower() or {first[2], m[2]} <= stores):
            return None
        if re.fullmatch(r"100+", m[1]) and int(m[1]) >= 10 * int(first[1]):
            return None
        return f", {value(m[1], unit='kg')} {UNITS[m[2]]}"

    def _span_day(self, m: re.Match[str]) -> str | None:
        """A day in "từ 1.7 đến 15.8", when the numbers can be nothing else."""
        around = ahead(m.string, m.start()) + m.string[m.start() : m.end() + 14]
        found = re.search(r"(?i)(?<!\w)từ (\d{1,2})\.(\d{1,2}) (?:đến|tới) (\d{1,2})\.(\d{1,2})(?!\d)", around)
        if not found:
            return None
        one, two, three, four = map(int, found.groups())
        real = 1 <= two <= four <= 12 and 1 <= one <= 31 and 13 <= max(one, three) <= 31 and three
        return self._dot_day(m) if real else None

    def _iso(self, m: re.Match[str]) -> str | None:
        year, months, day = int(m[1]), int(m[2]), int(m[3])
        if not (1 <= months <= 12 and 1 <= day <= 31):
            return None
        return f"{self._day(m, day)} {month(months)} năm {say(year)}"

    def _date(self, m: re.Match[str]) -> str | None:
        day, months, year = int(m[1]), int(m[3]), int(m[4])
        if not (1 <= months <= 12 and 1 <= day <= 31) or (m[2] == "." and len(m[4]) == 2):
            return None
        said = say(year) if len(m[4]) == 4 else say(2000 + year if year < 60 else 1900 + year)
        return f"{self._day(m, day)} {month(months)} năm {said}"

    def _dot_day(self, m: re.Match[str]) -> str | None:
        day, months = int(m[1]), int(m[2])
        return f"{self._day(m, day)} {month(months)}" if 1 <= months <= 12 and 1 <= day <= 31 else None

    def _days(self, m: re.Match[str]) -> str | None:
        """Read "5-7/3" and "28/2 - 3/3"."""
        first, one, last, two = int(m[1]), int(m[2] or 0), int(m[3]), int(m[4])
        if not (1 <= two <= 12 and 1 <= first <= 31 and 1 <= last <= 31 and one <= 12):
            return None
        begin = f"{self._day(m, first)}{' ' + month(one) if one else ''}"
        year = f" năm {say(int(m[5]))}" if m[5] else ""
        return f"{begin} đến {'ngày ' if one else ''}{say(last)} {month(two)}{year}"

    @staticmethod
    def _month(m: re.Match[str]) -> str:
        begin = month(int(m[2]))
        return (
            f"{'Tháng' if m['t'] and m['t'][0] == 'T' and len(m['t']) > 2 else 'tháng'}{begin[5:]} năm {say(int(m[3]))}"
        )

    @staticmethod
    def _quarter(m: re.Match[str]) -> str:
        number = int(m[2]) if m[2].isdigit() else from_roman(m[2])
        return f"{'Quý' if m[1] == 'Quý ' else 'quý'} {'tư' if number == 4 else say(number)} năm {say(int(m[3]))}"

    @staticmethod
    def _years(m: re.Match[str]) -> str | None:
        return f"{say(int(m[1]))} đến {say(int(m[2]))}" if int(m[2]) >= int(m[1]) else None

    def _slash(self, m: re.Match[str]) -> str | None:
        before, after = ahead(m.string, m.start()), m.string[m.end() :]
        first, second = int(m[1]), int(m[2])
        over = f"{say(first)} trên {say(second)}"
        if m[3] or m[4]:
            return over + (f" trên {say(int(m[3][1:]))}" if m[3] else "") + (f" {m[4]}" if m[4] else "")
        day = 1 <= second <= 12 and 1 <= first <= 31
        if DAY_BEFORE.search(before) and day:
            return f"{say(first)} {month(second)}"
        if re.search(r"(?i)(?<!\w)(?:thắng|thua|hòa|hoà) $", before) and re.match(r" (?:kèo|trận|lần)", after):
            return over
        if re.search(r"(?i)(?<!\w)(?:huyết áp|ha)(?!\w)[^.!?\n]{0,25}$", before) or re.match(
            r" ?(?:mmHg|điểm|sao)", after
        ):
            return over
        if re.match(r" ?[+=×](?!\d{3})", after) or re.search(r"\d ?[+=×] $", before):
            return f"{say(first)} phần {'tư' if second == 4 else say(second)}"
        if re.search(r"24/24,? ?$", before) or re.match(r" ?-? ?\(\d+ (?:votes?|bình chọn|đánh giá|lượt|phiếu)", after):
            return over
        if first == 1 and second in {8, 16, 32} and re.search(r"(?i)(?:vòng|suất vào) $", before):
            return f"một phần {say(second)}"
        if day and re.search(r"(?<!\w)(?:[Đđ]ường|[Pp]hố|[Qq]uảng trường|[Cc]ầu|[Cc]ông viên) $", before):
            return f"{say(first)} {month(second)}"
        if re.search(
            r"(?i)(?<!\w)(?:phần|tập|trang|bước|câu|bài|vòng|kỳ|đợt|top|tờ|level) $|(?:tỷ lệ|tỉ lệ|tỷ số|tỉ số"
            r"|xác suất)[^.!?\d\n]{0,15}$",
            before,
        ):
            return over
        if m[1][0] == "0" and day:
            return f"{self._day(m, first)} {month(second)}"
        if first < second <= 10 and (PART.match(after) or PART_BEFORE.search(before)):
            if (first, second) == (1, 2) and re.match(
                r" ?(?:quả|củ|cái|trái|ly|cốc|bát|chén|ổ|gói|con|hộp|bánh)", after
            ):
                return "nửa"
            return f"{say(first)} phần {'tư' if second == 4 else say(second)}"
        if (
            (first, second) in {(1, 2), (1, 3), (2, 3), (1, 4), (3, 4)}
            and not DAY_NEAR.search(before)
            and re.match(
                r" (?!tại|ở|này|tới|vừa|là|đến|và|năm|nh[éa]|nè|âm|dương|tức|hàng|sẽ|đã|đang|có|thì|cho|để|được"
                r"|trên|với|từ|về|đi|em|anh"
                r"|chị|mình|bạn|cả|sau|trước|vào|lúc|không|ko|hoặc|hay|rồi|do)[^\W\d_A-ZĐ]{2,}",
                after,
            )
            and not re.search(r"(?i)(?<!\w)(?:từ|đến|tới|trước|sau|hạn|lễ|dịp|số|nhà|ngõ|hẻm) $", before)
        ):
            return f"{say(first)} phần {'tư' if second == 4 else say(second)}"
        if day and (LUNAR.match(after) or (m[2][0] == "0" and STREET.match(after) and not ADDRESS.search(before))):
            return f"{self._day(m, first)} {month(second)}"
        if STREET.match(after) and not re.search(r"(?i)(?:sáng|chiều|tối|hôm|thứ \w+,?|lễ|dịp) $", before):
            return over
        if ADDRESS.search(before) and not day:
            return over
        if second == 10 and first <= 10 and RATED.search(before):
            return over
        if not day or (
            first <= 10 and second == 10 and re.match(r" ?(?:luôn|nha|nhé|$|[,.!])", after) and RATED.search(before)
        ):
            return over
        if re.search(r"(?<!\w)(?:lịch|ca|làm|chế độ|nhịp) $", before) and second <= 7 and first <= 7:
            return over
        return (say(first) if (first, second) in HOLIDAYS else self._day(m, first)) + f" {month(second)}"

    def _dash_date(self, m: re.Match[str]) -> str | None:
        """Read "ngày 20-11" and "ngày 20.11"."""
        if not DAY_NEAR.search(ahead(m.string, m.start())) or not (1 <= int(m[2]) <= 12 and 1 <= int(m[1]) <= 31):
            return None
        return f"{self._day(m, int(m[1]))} {month(int(m[2]))}"

    @staticmethod
    def _week(number: int) -> str:
        return "thứ tư" if number == 4 else f"thứ {say(number)}"

    def _short_day(self, m: re.Match[str]) -> str | None:
        """Read "thg 5" as a month and "th 3" as a day of the week."""
        number = int(m[2])
        if m[1] != "th":
            return month(number)
        return self._week(number) if 1 < number < 8 else None

    def _weekdays(self, m: re.Match[str]) -> str:
        return f"{self._week(int(m[1]))} đến {'chủ nhật' if m[3] else self._week(int(m[2]))}"

    def _weekday(self, m: re.Match[str]) -> str | None:
        # A size of lamps: "đèn led tuýp T8".
        if re.search(r"(?i)(?:tuýp|đèn|led)[^.!?\n]{0,12}$", ahead(m.string, m.start())):
            return None
        return self._week(int(m[1])) if int(m[1]) < 8 else month(int(m[1]))

    @staticmethod
    def _ordinal(m: re.Match[str]) -> str:
        """Read "thứ 2", "tháng 4", "quý 4"; and "thứ 2-6"."""
        word = m[1]
        if word.lower() == "tháng" and re.search(r"\d $", ahead(m.string, m.start())):
            return f"{word} {say(int(m[2]))}"

        def said(number: int) -> str:
            if number == 4:
                return "tư"
            return "nhất" if number == 1 and word.lower() == "thứ" else say(number)

        return f"{word} {said(int(m[2]))}" + (f" đến {word.lower()} {said(int(m[3]))}" if m[3] else "")

    @staticmethod
    def _hms(m: re.Match[str]) -> str:
        parts = zip((int(g) for g in m.groups()), ("giờ", "phút", "giây"), strict=True)
        return " ".join(f"{say(n)} {name}" for n, name in parts if n) or "không giờ"

    @staticmethod
    def _parts(m: re.Match[str]) -> str | None:
        """Read "theo tỉ lệ 1:1:5"."""
        numbers = m[0].split(":")
        if re.fullmatch(r"\d{1,2}:[0-5]\d:[0-5]\d", m[0]):
            return None
        return " ".join(say(int(n)) for n in numbers)

    @staticmethod
    def _ratio(m: re.Match[str]) -> str | None:
        """Read "tỷ lệ 1:10" and "1:1000", but not the time "1:10"."""
        named = re.search(r"(?i)(?<!\w)(?:tỷ lệ|tỉ lệ|bản đồ|pha|scale)[^.!?\d\n]{0,20}$", ahead(m.string, m.start()))
        if not named and re.fullmatch(r"\d\d", m[2]):
            return None
        last = int(m[2].replace(".", "") or 0)
        return f"{say(int(m[1]))} {'trên' if named or last > 60 else ' '} {say(last)}".replace("   ", " ")

    @staticmethod
    def _hour_g(m: re.Match[str]) -> str | None:
        """Read "7g" as an hour in a text that has one such as "7g sáng" or "7g30"; "7g" is seven grams elsewhere."""
        day = (
            r"(?<![\w.,/])\d{1,2}g(?:[0-5]\d(?!\d)| ?(?:sáng|trưa|chiều|tối|đêm|khuya|đúng|rưỡi|kém|hàng|mỗi|thứ"
            r"|ngày|mai|hôm)(?!\w))"
        )
        clock = re.search(day, m.string) or re.search(r"(?i)(?:lúc|mở cửa) \d{1,2}g(?!\w)", m.string)
        return f"{say(int(m[1]))} giờ" if clock and int(m[1]) <= 24 else None

    @staticmethod
    def _of_day(hour: int, half: str) -> str:
        if half.upper() in {"AM", "SA"}:
            return "đêm" if hour == 12 else "sáng"
        if hour == 12:
            return "trưa"
        return "chiều" if hour < 6 else "tối" if hour < 10 else "đêm"

    def _time(self, m: re.Match[str]) -> str | None:
        hour, minutes = int(m[1]), int(m[2])
        colon = ":" in m[0]
        before = ahead(m.string, m.start())
        if colon and (hour > 24 or (LENGTH.search(before) and not re.search(r"(?i)(?:lúc|từ|đến) ?$", before))):
            return f"{say(hour)} phút {say(minutes)} giây" if minutes else f"{say(hour)} phút"
        if hour > 99:
            return None
        if not colon and re.match(r" (?:nữa|đồng hồ)(?!\w)", m.string[m.end() :]):
            return f"{say(hour)} tiếng {say(minutes)} phút"
        said = f"{say(hour)} giờ" + (
            f" {say(minutes)}{' phút' if minutes < 10 or 'ph' in m[0] else ''}" if minutes else ""
        )
        return said + (f" {self._of_day(hour, m['half'])}" if m["half"] else "")

    def _half(self, m: re.Match[str]) -> str | None:
        return f"{say(int(m[1]))} giờ {self._of_day(int(m[1]), m['half'])}" if int(m[1]) <= 12 else None

    @staticmethod
    def _glued(m: re.Match[str]) -> str | None:
        """Read "2tr5" as "hai triệu rưỡi" and "1m75" as "một mét bảy mươi lăm"."""
        first, unit, rest = say(int(m[1])), m[2], m[3]
        name = {
            "tr": "triệu",
            "Tr": "triệu",
            "k": "nghìn",
            "K": "nghìn",
            "m": "mét",
            "kg": "cân",
            "h": "giờ",
            "l": "lít",
        }.get(unit, unit)
        if unit == "h":
            return f"{first} giờ {say(int(rest))}"
        if unit == "m" and rest in {"2", "3"} and int(m[1]) > 2:
            return f"{first} mét {'vuông' if rest == '2' else 'khối'}"
        if len(rest) == 1:
            return f"{first} {name} {'rưỡi' if rest == '5' else 'tư' if rest == '4' else say(int(rest))}"
        if name == "triệu" and len(rest) == 3:
            return f"{first} triệu {small(int(rest), padded=True)} nghìn"
        if name == "tỷ" and len(rest) == 3:
            return f"{first} tỷ {small(int(rest), padded=True)} triệu"
        return f"{first} {name} {say(int(rest)) if rest[0] != '0' else 'linh ' + say(int(rest))}"

    @staticmethod
    def _sum(m: re.Match[str]) -> str | None:
        text = m[0]
        if re.search(r"[<>] ?[<>]", text):
            return None
        real = "=" in text or re.search(r"[+×*÷²³√<>≥≤]", text) or m.string[m.end() :].lstrip()[:1] in {"?", "="}
        after = m.string[m.end() :]
        other = re.search(r"\d ?=(?!>)", m.string) or re.match(
            r" ?(?:bằng|còn|được|thì được|dư|là bao|là mấy)(?!\w)", after
        )
        if other and re.search(r"[\d)] [-−–:/] [\d(]", text) and not SCORE.search(ahead(m.string, m.start())):
            real = True
        if not real or not re.search(r"\d", text) or re.fullmatch(r"\W*\d+\W*", text):
            return None
        size = "=" not in text and re.search(r"\d ?[x×*] ?\d", text) and not re.search(r"[+÷]", text)
        if size and not re.match(r" ?(?:=|\?|là|bằng)", after):
            return None
        out: list[str] = []
        for part in re.finditer(
            r"√|\d+(?:[.,]\d+)?|[a-z](?=[²³]?(?:\W|$))|[²³]|[-+−–×xX*:÷/=><≥≤]|[()?]"
            r"|[a-z]",
            text,
        ):
            piece = part[0]
            letter = piece.isalpha() and piece.lower() == "x"
            if piece[0].isdecimal():
                out.append(value(piece, unit="%"))
            elif letter:
                rest, done = text[part.end() :].lstrip(), text[: part.start()].rstrip()
                times = re.match(r"[\d(√]", rest) and re.search(r"[\d)²³]$", done)
                out.append("nhân" if times else "ích")
            elif piece in "²³":
                out.append("bình phương" if piece == "²" else "lập phương")
            elif piece == "√":
                out.append("căn bậc hai của")
            elif piece in SAME_SIGNS:
                first = not out or out[-1] in {"bằng", "mở ngoặc"}
                out.append("âm" if piece in "-−–" and first else SAME_SIGNS[piece])
            elif piece == "(":
                out.append("mở ngoặc")
            elif piece == ")":
                out.append("đóng ngoặc")
            elif piece == "?":
                return " ".join(out) + (" mấy?" if text.endswith("?") and "=" in text else "?")
            else:
                thousand = piece == "k" and part.start() and text[part.start() - 1].isdecimal()
                out.append("nghìn" if thousand else piece)
        return " ".join(out)

    @staticmethod
    def _size(m: re.Match[str]) -> str:
        out = [
            value(part[1], unit="m") + (f" {UNITS[part[2]]}" if part[2] else "")
            for part in re.finditer(rf"({NUM})(?:{S}({SIZE_UNIT}))?", m[0])
        ]
        return " nhân ".join(out)

    @staticmethod
    def _sign(m: re.Match[str]) -> str:
        big = f" {BIG_SAID.get(m[3], m[3])}" if m[3] else ""
        return f"{value(m[2], unit='$')}{big} {MONEY_BEFORE[m[1]]}"

    @staticmethod
    def _version(m: re.Match[str]) -> str:
        return " chấm ".join(say(int(part)) for part in m[0].lstrip("vV").split("."))

    @staticmethod
    def _pair(m: re.Match[str]) -> str | None:
        """Read "2-1" as a score and "10-15" as from ten to fifteen."""
        first, last = int(m[1]), int(m[2])
        before, after = ahead(m.string, m.start()), m.string[m.end() :]
        named = re.search(r"[A-ZĐ][^\W\d_]* $", before) and re.match(r" [A-ZĐ]", after)
        named = named or re.search(r"[A-ZĐ][^.:\n]{2,30} vs\.? [A-ZĐ][^.:\n]{2,30}: $", before)
        if SCORE.search(before) or (named and max(first, last) < 10) or last <= first:
            return f"{say(first)} {say(last)}"
        return None

    def _amount(self, m: re.Match[str]) -> str | None:
        before, after = ahead(m.string, m.start()), m.string[m.end() :]
        a, b = m["a"], m["b"]
        ua, ub = (m["ua"] or "").strip(" \u00a0"), (m["ub"] or "").strip(" \u00a0")
        # The quote closes a title: "Detective K 3".
        if not b and ((ua == '"' and m.string[: m.end("a")].count('"') % 2) or (ua == "”" and "“" in before)):
            return self._left(re.match(r"\d+", a)) + ua if a.isdecimal() else f"{value(a)}{ua}"  # type: ignore[arg-type]
        plain = re.fullmatch(r"\d+", a) and not (b or ua or m["money"])
        if (
            re.match(r"[A-Za-zĐđ]", after)
            and not (ua or m["money"] or m["per"])
            and re.match(r"[A-ZĐ](?![a-zà-ỹ])", after)
        ):
            return value(a, unit="M") if not b and re.fullmatch(r"\d+[.,]\d\d?", a) else None
        if plain and not m["per"]:
            if len(a) == 3 and (
                PHONE_WORD.search(before) or (a[:2] in {"11", "19"} and re.search(r"(?i)(?<!\w)gọi[^.!?\n]*$", before))
            ):
                return spell(a)
            if len(a) in {3, 4} and re.search(
                r"(?i)(?:(?:soạn|tin|cú pháp|nhắn)[^.!?\n]*(?:gửi|đến|tới)|lỗi|error|số cuối(?: là)?|đuôi(?: là)?"
                r"|dãy số|chuyến(?: bay)? [A-Z]{2}) $",
                before,
            ):
                return spell(a)
            if len(a) > 3 and re.search(r"#$", before):
                return self._groups(a)
            if (
                (len(a) >= 7 and not a.endswith("000"))
                or (len(a) in {5, 6} and LONG_CODE_WORD.search(before))
                or (len(a) >= 4 and CODE_WORD.search(before) and not re.search(r"(?i)năm $", before))
            ):
                return self._groups(a)
            if (
                len(a) > 1
                and a[0] == "0"
                and (len(a) > 2 or CODE_WORD.search(before) or re.search(r"(?i)số $", before))
            ):
                return spell(a)
        if " " in a and not (ua or b or m["money"] or m["per"]) and LONG_CODE_WORD.search(before):
            return ", ".join(spell(part) for part in re.split(r"\s", a))
        # "4K" is a kind of picture.
        if ua == "K" and a in {"2", "4", "8"} and not (b or m["money"] or m["per"]):
            return f"{say(int(a))} K"
        if b and b.isdecimal() and len(b) == 2 and b[0] == "0" and not (ua or ub):
            return f"{value(a)} {spell(b)}"
        if (
            b
            and not (ua or ub or m["money"])
            and a.isdecimal()
            and b.isdecimal()
            and int(a) < 100
            and (int(b) <= int(a) or (int(b) < 30 and SCORE.search(before)))
        ):
            return f"{say(int(a))} {say(int(b))}"
        aged = ua == "t" and a.isdecimal() and int(a) <= 110 and m.string[m.end("a")] == "t"
        if aged and not (b or m["per"] or LOADS.search(before)):
            return f"{say(int(a))} tuổi"
        if ua == "ng" and (m["money"] or re.match(r" ?(?:đồng|đ)(?!\w)", after) or re.search(r"(?i)giá $", before)):
            return f"{value(a)} nghìn" + (" đồng" if m["money"] else "")
        if (
            ub == "t"
            and b
            and b.isdecimal()
            and a.isdecimal()
            and 14 <= int(a) < int(b) <= 80
            and not LOADS.search(before)
        ):
            return f"{say(int(a))} đến {say(int(b))} tuổi"
        if ua == "p" and a in {"240", "360", "480", "720", "1080", "1440", "2160"}:
            return f"{say(int(a))} p"
        said = self._with(a, ua, m["money"] or ub)
        if m["minus"]:
            glued = before[-1:] and not before[-1:].isspace() and before[-1:] not in "(["
            if glued:
                said = f" {said}"
            elif (
                ua.startswith(("°", "º", "độ"))
                or re.search(r"(?i)(?:nhiệt độ|xuống|dưới|còn|bằng|là|tủ đông|lạnh|mức) $", before)
                or re.match(r"[^.!?\n]{0,20}(?:độ|°)", after)
            ):
                said = f"âm {said}"
            elif m["minus"] == "-" and ua == "%":
                said = f"giảm {said}"
            else:
                said = f"trừ {said}"
        if b:
            said += f" đến {self._with(b, ub, m['money'] or '')}"
        if m["money"]:
            money = m["money"]
            said += f" {UNITS.get(money, money)}"
        if m["per"]:
            per = m["per"]
            if not (ua or ub or m["money"] or re.fullmatch(r"[^\W\d_]{2,}(?: .*)?", per)):
                return None
            word = UNITS.get(per, SHORTS.get(per, per))
            measure = per in {"kg", "l", "L", "lít", "dl", "dL", "ml", "m3", "m³", "h", "giờ", "s", "giây", "phút"}
            said += (
                f" trên {word}" if measure and ua in {"mg", "g", "ml", "l", "L", "kcal", "km", "m"} else f" một {word}"
            )
        return said

    @staticmethod
    def _with(number: str, unit: str, money: str) -> str:
        said = value(number, unit="kg" if unit in {"%", "kg", "m", "km", "l", "L"} else unit or money)
        if unit:
            said += f" {BIG_SAID.get(unit) or UNITS.get(unit, unit)}"
        return said

    @staticmethod
    def _groups(digits: str) -> str:
        """A long code digit by digit, with a short stop after every three or four."""
        size = 4 if len(digits) % 4 == 0 or len(digits) == 7 else 3
        return (
            ", ".join(spell(digits[i : i + size]) for i in range(0, len(digits), size))
            if len(digits) > 4
            else spell(digits)
        )

    def _code(self, m: re.Match[str]) -> str | None:
        letters, joint, digits, ending = m[1], m[2], m[3], m[4]
        before_all = ahead(m.string, m.start())
        capitals = letters.isupper()
        letters = re.sub(r"\d", lambda d: f" {say(int(d[0]))} ", letters)
        if letters == "K" and re.search(r"(?i)(?:khóa|khoá|lớp|sinh viên) $", ahead(m.string, m.start())):
            return f"K {say(int(digits))}{ending}"
        if letters == "P" and not joint and not ending and not re.search(r"[A-Z] và $", ahead(m.string, m.start())):
            before, after = ahead(m.string, m.start()), m.string[m.end() :]
            near = re.search(r"(?<!\w)(?:Q\.? ?\d|quận|Quận|đường|Đường|phường)", m.string) or re.match(
                r", ?[A-ZĐ][^\W\d_]+ [A-ZĐ]", after
            )
            model = re.search(r"(?<!\w)(?:[A-Z][A-Za-z]{2,}|chip|loại) $", before) or re.match(r" (?:Pro|Plus)", after)
            if (model or len(digits) == 2) and not near and not re.search(r"(?i)(?:phòng|tầng|tòa|tập|clip) $", before):
                return f"P {say(int(digits))}"
            word = "phòng" if len(digits) > 2 else "phường" if near else "phần"
            return f"{word} {say(int(digits)) if digits[0] != '0' and len(digits) < 4 else spell(digits)}"
        if joint == " " and not (capitals and len(letters) <= 3 and len(digits) > 2):
            return None
        car = letters == "Q" and re.search(r"(?:Audi|Infiniti|Chery|QLED|Mercedes)(?!\w)[^.!?\n]*$", before_all)
        shorter = ending and (letters == "K" or (letters == "P" and len(digits) < 3))
        if letters in BEFORE and len(digits) < 4 and not joint and not car and not shorter:
            number = f"{BEFORE[letters].strip()} {say(int(digits))}"
        elif (
            len(digits) > 3
            or (digits[0] == "0" and len(digits) > 1)
            or (len(digits) == 3 and capitals and len(letters) == 2)
        ):
            number = f"{letters} {self._groups(digits)}"
        else:
            number = f"{letters} {say(int(digits))}"
        return number + (f" {ending}" if ending else "")

    @staticmethod
    def _letter(m: re.Match[str]) -> str:
        return f"{say(int(m[1]))} {m[2]}" + (f" {say(int(m[3]))}" if m[3] else "")

    def _left(self, m: re.Match[str]) -> str:
        return self._groups(m[0]) if len(m[0]) > 6 or (m[0][0] == "0" and len(m[0]) > 1) else say(int(m[0]))

    @staticmethod
    def _roman_said(m: re.Match[str]) -> str | None:
        number, before = from_roman(m[1]), ahead(m.string, m.start())
        if not number:
            return None
        if KINGS.search(before):
            return f"đệ {HAN[number]}" if number < 11 else say(number)
        after_word = ROMAN_WORD.search(before)
        if m[1] in NOT_ROMAN and not (after_word and len(m[1]) == 1 and m[1] in "IVX"):
            return None
        if after_word and re.search(r"(?i)(?:thứ|quý) $", before):
            return "tư" if number == 4 else "nhất" if number == 1 and before.lower().endswith("thứ ") else say(number)
        return say(number)
