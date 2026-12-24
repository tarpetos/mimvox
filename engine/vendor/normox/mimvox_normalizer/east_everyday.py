"""What people type every day in Chinese, Japanese and Korean: sums, codes, flights and scores of sets."""

import re
from typing import ClassVar

NUMBER = r"\d+(?:\.\d+)?"
SUM = re.compile(rf"(?<![\w.,/:-]){NUMBER}(?: ?[-+−–×xX*÷/] ?{NUMBER})+(?= ?[=＝?？])", re.ASCII)
SIGN = re.compile(r" ?([-+−–×xX*÷/]) ?")
SAME = {"−": "-", "–": "-", "x": "×", "X": "×", "*": "×", "/": "÷"}
# "1ドル=149円", "x = 5" and "1kg=1000g", but not "?id=5" of a link.
EQUALS = re.compile(
    r"((?:\d ?[A-Za-z]{1,3}|(?<![?&\w])[A-Za-z]|[\d)）²³%々-〇぀-ヿ㐀-鿿가-힣])) ?[=＝] ?(?=[-−]?[\d$¥￥€₩])(?!0[bx])"
)
SETS = re.compile(r"(?<![\w.-])\d{1,2}[-–]\d{1,2}(?:(?:、|，|,|/) ?\d{1,2}[-–]\d{1,2})+(?![\w.-]\d?)", re.ASCII)
LINK = re.compile(r"[!-~]*(?:://|www\.|@)[!-~]*")
VERSION = re.compile(r"(?<![A-Za-z\d])([Vv])(\d{1,3}(?:\.\d{1,3})+)(?![A-Za-z\d.])")
# "12.31" may be a day, and "12.1-12.7" two of them.
DAY = re.compile(
    r"(?<![\w./:$€£¥₩+-])(0?[1-9]|1[0-2])\.(0?[1-9]|[12]\d|3[01])"
    r"(?:([日号號일]? ?[-–—~～到至] ?)(0?[1-9]|1[0-2])\.(0?[1-9]|[12]\d|3[01]))?(?![\w%°]|\.\d|,\d)",
    re.ASCII,
)
# "(本月-上月)/上月×100%": what stands before "×100%" is a sum of words.
FORMULA = re.compile(r"[^=＝:：,，、。;；\n]{0,80}(?:[=＝][^=＝:：,，、。;；\n]{0,80})?[×xX*] ?100 ?[%％]")
METRES = r"mm|MM|cm|CM|m"
CODE = re.compile(r"(?<![A-Za-z\d./@#:&_=-])(?<!\d )([A-Z]{1,2})(\d{1,4})(?![A-Za-z\d²³°'’%_]|[./:@-][A-Za-z\d]|,\d)")


class Everyday:
    """A part of the rules of these languages. What is "" or "(?!)" is not looked for."""

    # The words for "+", "-", "×", "÷" and "=", and for "3²" and "3³".
    sums: ClassVar[dict[str, str]] = {}
    squared, cubed = "", ""
    # Between the parts of "12GB+256GB".
    plus = ""
    # Words before a code that is said digit by digit: "验证码：629481".
    codes = "(?!)"
    # "0425#"
    hash_word = ""
    # "0915*" on a lock or a telephone, and the words that tell of one.
    star_word = ""
    keys = "(?!)"
    # The words before and after "12.31" that make it a day, those before it that do not, and the signs of a date.
    day_before, day_after, no_day = "(?!)", "(?!)", "(?!)"
    date_signs = ("月", "日")
    # The words after a day of history: "5.4运动".
    history = "(?!)"
    # The days of history that look like "4.5", which is mostly a decimal.
    famous: ClassVar[set[str]] = set()
    # The words for the sides of a thing: "长30*宽20".
    sides = "(?!)"
    # What stands before "x2" when it is a name: "宝马x5".
    models = "(?!)"
    # Metres in "1m83", and the quarter in "2023Q3".
    metre, quarter = "", ""
    # The words before "130/85", and what is said for the stroke.
    pressure = ("(?!)", "")

    # The word before a unit without a number, and the names of the units: "何km".
    how_many: ClassVar[tuple[str, dict[str, str]]] = ("(?!)", {})

    def everyday(self, text: str) -> str:
        if not re.search(rf"\d|(?:{self.how_many[0]})", text):
            return text
        links = LINK.findall(text)
        parts = [self._everyday(part) for part in LINK.split(text)]
        return "".join(part + link for part, link in zip(parts, [*links, ""], strict=True))

    def _everyday(self, text: str) -> str:
        text = self._days_with_a_point(self._products(text))
        if self.star_word and re.search(self.keys, text):
            words = {"": "", "*": self.star_word, "#": self.hash_word or "#"}
            text = re.sub(
                r"(?<![\w*#.,])([*#]?)(\d{4,8})([*#]?)(?![\w*#]|[.,]\d)",
                lambda m: (
                    f"{words[m[1]].strip()}{self.gap if m[1] else ''}{self.digits(m[2])}{words[m[3]]}"
                    if "*" in m[1] + m[3]
                    else m[0]
                ),
                text,
                flags=re.ASCII,
            )
        if self.metre:
            text = re.sub(r"(?<![\w.,])([12])m(\d\d)(?![\w.])", rf"\1{self.metre}\2", text, flags=re.ASCII)
        text = re.sub(r"(?<![\w.,])([12]m)(?=\d\d ?cm)", r"\1 ", text, flags=re.ASCII)
        if self.quarter:
            text = re.sub(r"(?<!\w)(20\d\d) ?Q([1-4])(?!\w)", self.quarter, text, flags=re.ASCII)
        # "2h30min", "30mins", "24H"
        text = re.sub(r"(?<![\w.])(\d{1,2}) ?h ?([0-5]?\d) ?(?:mins?|m)(?!\w)", r"\1h \2min", text, flags=re.ASCII)
        text = re.sub(r"(?<=\d)( ?min)s(?![A-Za-z])", r"\1", text)
        text = re.sub(r"(?<![\w.,-])(24|48|72)H(?!\w)", r"\1h", text, flags=re.ASCII)
        # The memory of a telephone: "iPhone 15,256G".
        text = re.sub(r"(?<![\d.,])(\d{1,2}),(?=(?:128|256|512) ?GB?(?![A-Za-z]))", r"\1, ", text)
        # The number of a card, and a foreign postal code: ", 31350 Ipoh".
        text = re.sub(r"(?<![\w.,-])\d{4}(?: \d{4}){3}(?![\w-]| \d)", self._card, text, flags=re.ASCII)
        text = re.sub(r"(?<=[A-Za-z], )\d{5}(?= [A-Z][a-z]{2})", lambda m: self.digits(m[0]), text)
        if self.hash_word:
            text = re.sub(r"(?<=\d)#(?![\w#])", self.hash_word, text)
        text = SETS.sub(self._sets, text)
        word, names = self.how_many
        text = re.sub(rf"((?:{word}) ?)([A-Za-z]+)(?![A-Za-z\d/²³])", lambda m: m[1] + names.get(m[2], m[2]), text)
        words, between = self.pressure
        text = re.sub(
            rf"((?:{words})[^\d\n]{{0,8}})(\d{{2,3}})/(\d{{2,3}})(?![\d/])",
            lambda m: f"{m[1]}{self._said(m[2])}{between}{self._said(m[3])}",
            text,
        )
        text = SUM.sub(self._sum, text)
        text = EQUALS.sub(lambda m: m[1] + self.equals(m.string[: m.end(1)]), text)
        for sign, word in (("²", self.squared), ("³", self.cubed)):
            text = re.sub(rf"(?<=\d){sign}", word or sign, text)
        text = re.sub(r"(?<=[\d%℃CKkgm円元원점점点分]) ?(?:→|➡|⇒|->) ?(?=\d)", self.to, text)
        if self.plus:
            text = re.sub(r"(?<=[GT]B) ?\+ ?(?=\d+ ?[GT]B)|(?<=\d[GT]) ?\+ ?(?=\d+[GT](?!\w))", self.plus, text)
        text = re.sub(
            rf"((?:{self.codes})[^\d\n]{{0,8}})(\d{{4,8}})(?![\d]|[.,-]\d|[年년])",
            lambda m: f"{m[1]}{self.gap if m[1][-1:].isalpha() and m[1][-1:].isascii() else ''}{self.digits(m[2])}",
            text,
        )
        text = VERSION.sub(self._named_version, text)
        return CODE.sub(self.code, text)

    def _products(self, text: str) -> str:
        """Signs of a product and of a sum beside words: "牛奶x3", "长30*宽20", "收入×100%"."""
        if not self.times or not self.sums:
            return text
        if re.search(r"100 ?[%％]", text):
            text = FORMULA.sub(self._formula, text)
        sides = rf"{self.sides}|[WDHL]"
        text = re.sub(rf"(?<=\d)((?:{METRES})?) ?[*×xX] ?(?=(?:{sides}) ?\d{{1,4}}(?!\d))", rf"\1{self.times}", text)
        text = re.sub(rf"(?<=\d)(ml|mL|k?g|L|{METRES}|GB)(?:[*×xX]| [*×xX] )(?=\d)", rf"\1{self.times}", text)
        return re.sub(
            r"(?<=[々-〇぀-ヿ㐀-鿿가-힣)）」])( ?)(×|x(?!\d{3}|64|86|32)) ?(?=\d{1,3}(?![\w.×*]|,\d{3}))",
            lambda m: (
                m[0]
                if m[2] == "x" and re.search(rf"(?:{self.models})$", m.string[max(0, m.start() - 8) : m.start()])
                else self.times
            ),
            text,
            flags=re.ASCII,
        )

    def _formula(self, found: re.Match[str]) -> str:
        # "2×100%" is a product of numbers, which has a rule of its own.
        if not re.search(r"[)）] ?[/÷]|[㐀-鿿가-힣ァ-ヿ)）] ?[×xX*] ?100 ?[%％]$", found[0]):
            return found[0]
        word = r"[㐀-鿿가-힣ぁ-ヿ()（）%\d]"
        return re.sub(
            rf"(?<={word}) ?([-−+×xX*÷/=＝]) ?(?={word})",
            lambda m: self.sums[{"＝": "="}.get(m[1], SAME.get(m[1], m[1]))],
            found[0],
        )

    def _days_with_a_point(self, text: str) -> str:
        after, history = re.compile(self.day_after), re.compile(rf" ?(?:{self.history})")
        alone = re.compile(r" ?(?:$|[\n，,、。;；!！)）])")

        def day(m: re.Match[str]) -> str:
            before = m.string[max(0, m.start() - 12) : m.start()]
            if re.search(rf"(?:[A-Za-z\d.]|{self.no_day}) ?$", before):
                return m[0]
            if not m[3] and (len(m[2]) == 2 or m[0] in self.famous) and history.match(text, m.end()):
                return self.day_of_history(int(m[1]), m[2])
            named = re.search(rf"(?:{self.day_before})$", before) and alone.match(text, m.end())
            if not named and not after.match(text, m.end()):
                return m[0]
            month, sign = self.date_signs
            last = "" if text[m.end() : m.end() + 1] in {sign, "号", "號"} else sign
            if not m[3]:
                return f"{int(m[1])}{month}{self.gap}{int(m[2])}{last}"
            first = f"{int(m[1])}{month}{self.gap}{int(m[2])}{sign}"
            return f"{first}~{int(m[4])}{month}{self.gap}{int(m[5])}{last}"

        return DAY.sub(day, text)

    def day_of_history(self, month: int, day: str) -> str:
        """As in "5.4运动" and "9.11"."""
        return self.count(month, "", "", "") + self.digits(day)

    def _card(self, found: re.Match[str]) -> str:
        groups = found[0].split(" ")
        if all(1900 <= int(group) < 2100 for group in groups):
            return found[0]
        return self.pause.join(map(self.digits, groups))

    def _named_version(self, found: re.Match[str]) -> str:
        point = f"{self.gap}{self.point}{self.gap}"
        return f"{found[1]}{self.gap}{point.join(map(self._said, found[2].split('.')))}"

    def _said(self, digits: str) -> str:
        return self.count(int(digits), digits, "", "")

    def equals(self, _before: str) -> str:
        """What is said for "=" after this text."""
        return self.sums.get("=", "=")

    def code(self, found: re.Match[str]) -> str:
        """A letter and a number: "G4", "S25"."""
        return found[0]

    def _sum(self, found: re.Match[str]) -> str:
        after = found.string[found.end() :]
        signs = {SAME.get(sign, sign) for sign in SIGN.findall(found[0])}
        if (not re.match(r" ?[=＝]", after) and not signs & {"÷", "×", "+"}) or not self.sums:
            return found[0]
        if not re.match(r" ?[=＝]", after) and "/" in found[0]:
            return found[0]
        if re.fullmatch(r"\d+/\d+", found[0]) or (signs == {"-"} and not self._true(found[0], after)):
            return found[0]
        return SIGN.sub(lambda m: self.sums[SAME.get(m[1], m[1])], found[0])

    @staticmethod
    def _true(terms: str, after: str) -> bool:
        """Whether "10-3" is 7. Times of a race and scores look the same: "34.4-11.4 = 1:20.9"."""
        numbers = [float(number) for number in re.findall(NUMBER, terms)]
        result = re.match(r" ?[=＝] ?(-?\d+(?:\.\d+)?)(?![:\d])", after)
        return result is not None and abs(numbers[0] - sum(numbers[1:]) - float(result[1])) < 0.01

    def _sets(self, found: re.Match[str]) -> str:
        """The sets of a match, of which one side does not win all: "25-21、23-25"."""
        pairs = [(int(a), int(b)) for a, b in re.findall(r"(\d+)[-–](\d+)", found[0])]
        if not any(a > b for a, b in pairs):
            return found[0]
        return re.sub(r"(\d+)[-–](\d+)", lambda m: f"{self._said(m[1])}{self.score}{self._said(m[2])}", found[0])
