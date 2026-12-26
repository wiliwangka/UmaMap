"""Text normalization shared by name matching and address checks."""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from rapidfuzz import fuzz

from .japan import CITIES, PREFECTURES

# Chinese or old form -> current Japanese form, position by position.
_VARIANTS = str.maketrans(
    "區澀澁麵麪淺舍燒雞鷄壽豐廣惠國檯臺藏縣濱黑團櫻澤齋敍敘樓圓寳寶鐵㐂號步壹貳參賣驛關內藥榮龜瀧邊邉髙橫鹽總氣緣淸’‘`´",
    "区渋渋麺麺浅舎焼鶏鶏寿豊広恵国台台蔵県浜黒団桜沢斎叙叙楼円宝宝鉄喜号歩壱弐参売駅関内薬栄亀滝辺辺高横塩総気縁清''''",
)
# More old and Chinese forms, for addresses only: name_key and the ids made from it must not change.
_ADDRESS_VARIANTS = str.maketrans("戶綠瀨稻狹鄉巢", "戸緑瀬稲狭郷巣")
_DASHES = re.compile(r"[‐‑‒–—―−﹣－ｰ]")
_KANJI_DIGITS = {c: i for i, c in enumerate("〇一二三四五六七八九")}


def nfkc(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def _japanese_spelling(text: str) -> str:
    """NFKC, kanji variants and dash variants."""
    return _DASHES.sub("-", nfkc(text).translate(_VARIANTS)).replace("丸之内", "丸の内")


def to_japanese(text: str) -> str:
    """The same, with the repeated-character mark written out. For comparing names."""
    return re.sub(r"(.)々", r"\1\1", _japanese_spelling(text))


def fold_kana(text: str) -> str:
    """Katakana -> hiragana."""
    return "".join(chr(ord(c) - 0x60) if "ァ" <= c <= "ヶ" else c for c in text)


def _strip_accents(text: str) -> str:
    # Latin only: decomposing kana would drop the voicing marks.
    return "".join(unicodedata.normalize("NFD", c)[0] if c.isalpha() and ord(c) < 0x250 else c for c in text)


def fold(text: str) -> str:
    """Comparable form that still contains spaces."""
    text = _strip_accents(fold_kana(to_japanese(text)).lower()).replace("之", "の")
    text = _BRACKETS.sub(" ", text)
    return re.sub(r"\s+", " ", text).strip()


# Food words that the two languages write differently -> one canonical spelling.
_GLOSSARY = [
    ("roast beef", "ろーすとびーふ"), ("炸肉餅", "めんち"), ("玉子焼き", "玉子焼"), ("章魚焼", "たこ焼"),
    ("烏龍麺", "うどん"), ("烏冬", "うどん"), ("炸猪排", "とんかつ"), ("炸豬排", "とんかつ"),
    ("炸牛排", "牛かつ"), ("拉麺", "らーめん"), ("寿司", "すし"), ("鮨", "すし"), ("三昧", "ざんまい"),
    ("糰子", "だんご"), ("団子", "だんご"), ("鰻魚飯", "うなぎ"), ("鰻魚", "うなぎ"), ("蕎麦麺", "そば"),
    ("蕎麦", "そば"), ("焼肉亭", "焼肉"), ("沾麺", "つけ麺"), ("牛舌", "牛たん"), ("親子丼", "親子丼"),
]  # fmt: skip
# What kind of food it is. Removed before comparing, because sources add or drop it freely.
_DISH_WORDS = [
    "ろーすとびーふ", "とんかつ", "うなぎ", "蒲焼", "うどん", "らーめん", "らー麺", "麺屋", "麺処", "麺創房",
    "つけ麺", "牛かつ", "牛たん", "炭焼", "焼肉", "焼鳥", "そば", "すし", "だんご", "玉子焼専門店",
    "玉子焼", "たこ焼", "親子丼", "天ぷら", "restaurant",
]  # fmt: skip
_HONORIFICS = re.compile(r"^(?:名代|元祖|[二三四五六七八九十]代目)\s*")
# Units inside one shop. A separate annex (別館) is a different branch and is not listed.
SUB_UNITS = ("喫茶室",)
# Endings that name a branch, and endings in 店 that say what kind of shop it is instead.
_BRANCH_ENDINGS = ("店", "別館", "本館", "新館", "別邸")
# Those that belong to the name of a single shop. 商店 is often a chain, and 専門店 only describes the shop.
TRADES = ("飯店", "肉店", "魚店", "煎店")
_SHOP_WORDS = (*TRADES, "商店", "料理店", "茶店", "珈琲店", "酒店", "専門店", "売店", "菓子店", "の店")
# Endings that name a branch also without a space or a place in front.
_KNOWN_BRANCHES = ("総本店", "本店", "別館", "本館", "新館", "別邸")
# 東仮町店 is not 仮町店. When such a character comes before a known place, it is kept with the branch.
_PLACE_PREFIXES = "東西南北新元奥裏前上中下"
_BRACKETS = re.compile(r"[(\[【「『](.*?)[)\]】」』]")


@lru_cache(maxsize=100_000)
def name_key(name: str) -> str:
    """Full name: canonical food words, no spaces or punctuation."""
    text = fold(name)
    for source, target in _GLOSSARY:
        text = text.replace(source, target)
    return re.sub(r"[^\w]|_", "", text)


class NameMatcher:
    """Compares restaurant names. `places` are station names, used to drop '<place>店' suffixes."""

    THRESHOLD = 85.0

    def __init__(self, places: set[str]):
        self.places = {name_key(p) for p in places if len(p) >= 2}
        self._cache: dict[tuple[str, str], str] = {}

    def core(self, name: str, branch: str | None = None) -> str:
        """Name without branch, honorific and food-type words."""
        key = (name, branch or "")
        if key in self._cache:
            return self._cache[key]
        text = whole = name_key(_HONORIFICS.sub("", fold(name)))
        if branch:
            suffix = name_key(branch)
            if suffix and text.endswith(suffix) and len(text) - len(suffix) >= 2:
                text = text[: -len(suffix)]
        text = self._drop_place(text)
        for unit in SUB_UNITS:
            if text.endswith(unit) and len(text) - len(unit) >= 2:
                text = text[: -len(unit)]
        changed = True
        while changed:
            changed = False
            for word in _DISH_WORDS:
                if len(text) - len(word) < 2:
                    continue
                if text.startswith(word):
                    text, changed = text[len(word) :], True
                elif text.endswith(word):
                    text, changed = text[: -len(word)], True
        if _is_dish(text):  # only a food word, which every other shop of its kind has too
            if lead := name_key(name).removesuffix(whole):  # 元祖寿司 is a name of its own
                text = lead + text
            else:  # and so is ラーメン 神田店
                text = whole if not whole or branch_key(branch) in whole else whole + name_key(branch)
        self._cache[key] = text
        return text

    def branch_in(self, name: str, ours: list[str], branch: str | None = None) -> str | None:
        """The branch at the end of an OSM name: 渋谷店 in 架空亭 渋谷店 for our 架空亭.

        Only what follows our own name counts, so 星乃珈琲店 never contains a branch called 珈琲店.
        """
        text, suffix = name_key(name), name_key(branch or "")
        rests = []
        for our in ours:
            full = name_key(our)
            if suffix and len(full) - len(suffix) >= 2:
                full = full.removesuffix(suffix)
            known = next((k for k in (full, self.core(our, branch)) if len(k) >= 2 and k in text), None)
            if known:
                rests.append(text[text.rindex(known) + len(known) :])
        return self._as_branch(min(rests, key=len, default=""))

    @staticmethod
    def _as_branch(text: str) -> str | None:
        """The text if it names a branch, without food words in front. Not for 店 alone or a kind of shop."""
        while word := next((w for w in _DISH_WORDS if text.startswith(w)), None):
            text = text[len(word) :]
        if text == "店" or text.endswith(_SHOP_WORDS) or not text.endswith(_BRANCH_ENDINGS):
            return None
        return text

    def own_branch(self, names: list[str]) -> tuple[str | None, bool]:
        """The branch that a source wrote inside its own names, and whether that reading is clear.

        Unclear: two names give different branches, or a name ends in 店 and nothing shows where the branch starts.
        """
        branches: list[str] = []
        unclear: list[str] = []
        for name in names:
            branch, clear = self._own_branch(name)
            if branch:
                branches.append(branch)
            elif not clear:
                unclear.append(name_key(name))
        first = branches[0] if branches else None
        agree = all(branches_agree(first, b) for b in branches[1:])
        return first, agree and all(first is not None and text.endswith(first) for text in unclear)

    def _own_branch(self, name: str) -> tuple[str | None, bool]:
        inside = _BRACKETS.findall(to_japanese(name))
        if inside and (branch := self._as_branch(name_key(inside[-1]))):
            return branch, True
        words = [w for w in map(name_key, _HONORIFICS.sub("", fold(name)).split()) if w]
        while len(words) > 1 and _is_dish(words[-1]):
            words.pop()
        if len(words) > 1 and not all(map(_is_dish, words[:-1])):
            return self._as_branch(words[-1]), True
        # No space shows where the branch starts, so only known endings and places can.
        text = "".join(words)
        ending = next((e for e in _KNOWN_BRANCHES if text.endswith(e)), "店")
        head = text.removesuffix(ending)
        if head == text or len(head) < 2 or text.endswith(("日本館", *_SHOP_WORDS)):
            return None, True
        if ending == "店" and head.endswith(tuple(_DISH_WORDS)):
            return None, True
        ends = (head[start:] for start in range(len(head) - 1))
        spots = [p for p in ends if p in self.places or p.removesuffix("駅") in self.places]
        place = max((p for p in spots if len(head) - len(p) >= 2), key=len, default="")
        before = head.removesuffix(place)
        if place and before[-1] in _PLACE_PREFIXES:
            place = before[-1] + place
        if place or ending != "店":
            return place + ending, True
        return None, bool(spots)  # 仮町店 alone is a name; 架空亭南口店 hides a branch

    def _drop_place(self, text: str) -> str:
        for ending in ("総本店", "本店"):
            if text.endswith(ending) and len(text) - len(ending) >= 2:
                return text[: -len(ending)]
        # There are thousands of places, so the parts of the name are looked up and not the places one by one.
        if text.endswith("店"):
            for start in range(2, len(text) - 2):
                if text[start:-1].removesuffix("駅") in self.places or text[start:-1] in self.places:
                    return text[:start]
        for end in range(2, len(text) - 2):
            if text[end] == "駅" and text[:end] in self.places:
                return text[end + 1 :]
        return text

    def similarity(
        self, left: list[str], right: list[str], left_branch: str | None = None, right_branch: str | None = None
    ) -> float:
        """0-100. Whole-string ratios only: 今半 must not match 浅草今半 by being contained in it."""
        best = 0.0
        for a in left:
            for b in right:
                full = fuzz.ratio(name_key(a), name_key(b))
                core = fuzz.ratio(self.core(a, left_branch), self.core(b, right_branch))
                best = max(best, full, core)
        return best

    def similar(self, *args, **kwargs) -> bool:
        return self.similarity(*args, **kwargs) >= self.THRESHOLD


def _is_dish(word: str) -> bool:
    """Only food words, so not a name: 麺屋."""
    for dish in _DISH_WORDS:
        word = word.replace(dish, "")
    return not word


def branch_key(branch: str | None) -> str:
    if not branch:
        return ""
    key = name_key(branch)
    return key if key in ("本店", "総本店") else key.removesuffix("店")


def branches_agree(a: str | None, b: str | None) -> bool | None:
    """True or False when both are named, None when either is unknown. 新宿店 is not 新宿南口店."""
    x, y = branch_key(a), branch_key(b)
    return x == y if x and y else None


def branches_overlap(a: str | None, b: str | None) -> bool:
    """One name contains the other. A hint for comparing with OSM, never a reason to merge."""
    x, y = branch_key(a), branch_key(b)
    return min(len(x), len(y)) >= 2 and (x in y or y in x)


# ---------------------------------------------------------------- addresses


@dataclass(frozen=True)
class Address:
    municipality: str  # 新宿区, 横浜市中区
    town: str  # 西新宿
    numbers: tuple[int, ...]  # (7, 22, 34)
    rest: str  # building and floor, as the source wrote it
    prefecture: str = "東京都"

    @property
    def query(self) -> str:
        return f"{self.prefecture}{self.municipality}{self.town}{'-'.join(map(str, self.numbers))}"

    @property
    def key(self) -> str:
        # Tokyo keys leave out the prefecture. Review decisions are stored under them, so this must not change.
        return self.query.removeprefix("東京都").replace("ヶ", "ケ")

    def same_town(self, other: Address) -> bool:
        """保土ヶ谷区 and 保土ケ谷区 are one ward. Many people leave out the county, 大字 and 字."""
        return self._plain_town() == other._plain_town()

    def _plain_town(self) -> str:
        city = re.sub(rf"^{_COUNTY}(?=.*[町村]$)", "", self.municipality)
        return (self.prefecture + city + re.sub("大字|字", "", self.town)).replace("ヶ", "ケ")

    @property
    def display(self) -> str:
        return f"{self.query} {self.rest}".strip()


def _kanji_number(text: str) -> int:
    if "十" not in text:
        return int("".join(str(_KANJI_DIGITS[c]) for c in text))
    tens, _, ones = text.partition("十")
    return (_KANJI_DIGITS[tens] if tens else 1) * 10 + (_KANJI_DIGITS[ones] if ones else 0)


def _to_kanji(number: str) -> str:
    """Up to 99: the streets of Sapporo are called 南三条西 in official addresses."""
    tens, ones = divmod(int(number), 10)
    digits = "〇一二三四五六七八九"
    return (digits[tens] if tens > 1 else "") + ("十" if tens else "") + (digits[ones] if ones or not tens else "")


_PREFECTURES = "|".join(PREFECTURES)
_COUNTY = r"(?:高市|余市|[^\d\s市区]{1,4}?)郡"
# Names that have 市, 町, 村 or 郡 inside.
_CITIES = "東村山|武蔵村山|羽村|田村|大村|十日町|大町|四日市|廿日市|野々市|蒲郡|小郡|大和郡山|郡山|郡上"
# 京都市中京区寺町通三条上る桜之町 is 桜之町 in 中京区. The way to it is not part of the official address.
_KYOTO_WAY = re.compile(r"^.*(?:[上下](?:る|ル|がる)|[東西](?:入る|入ル|入))")
_ADDRESS = re.compile(
    rf"^(?:〒?\d{{3}}-?\d{{4}}\s*)?(?P<pref>{_PREFECTURES})(?:(?P=pref))*"
    # Cities with wards, then cities with another ending inside their name, then towns in a county, then all others.
    rf"(?P<city>(?:{'|'.join(CITIES)})市[^\d\s]{{1,4}}?区|(?:{_CITIES})市"
    rf"|{_COUNTY}(?:(?:玉村|大町)町|[^\d\s][^\d\s]{{0,6}}?[町村])|[^\d\s]+?[区市町村])"
    r"(?P<town>[^\d\s-]+?)\s*"
    r"(?P<nums>\d+(?:(?:丁目|丁|番地の|番の|番地|番|-|の)\d+)*(?:丁目|番地|番|号)*)(?P<rest>.*)$"
)


def parse_address(raw: str) -> Address | None:
    """Split a Japanese address. None without a prefecture or without a number."""
    # Official addresses keep the mark: 代々木, 等々力. Chinese sources write the character twice.
    text = _japanese_spelling(raw).translate(_ADDRESS_VARIANTS).replace("代代木", "代々木").replace("等等力", "等々力")
    text = re.sub(r"\s+", " ", text).strip()
    text = re.sub(rf"({_PREFECTURES})\s*", r"\1", text)
    # Spaces between ward, town and number are layout, not content.
    text = re.sub(r"(?<=[都府県郡区市町村])\s+(?=\S)", "", text)
    text = re.sub(r"(?<=[^\d\s])(\d{1,2})(?=条)", lambda m: _to_kanji(m.group(1)), text)
    text = re.sub(r"([一二三四五六七八九十]+)(?=丁目|丁\d)", lambda m: str(_kanji_number(m.group(1))), text)
    m = _ADDRESS.match(text)
    if not m:
        return None
    numbers = tuple(int(n) for n in re.findall(r"\d+", m.group("nums")))
    rest = re.sub(r"\s+", " ", m.group("rest")).strip(" ,、-")
    town = m.group("town")
    if m.group("pref") == "京都府":
        town = _KYOTO_WAY.sub("", town) or town
    return Address(m.group("city"), town, numbers, rest, m.group("pref"))
