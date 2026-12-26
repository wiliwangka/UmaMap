"""Read whole YouTube channels through the official Data API and link their Shorts to known restaurants.

A search costs far more of the daily limit than reading a channel: one unit gives 50 videos. So the channels are
read in bulk, and each description is compared with our own list and with OpenStreetMap on this computer.

Needs YOUTUBE_API_KEY. Results are kept in data/work/channel_matches.json (not in git) for at most 30 days, as
YouTube's API policy demands. Nothing goes on the map until `link-shorts` writes the seed file.
"""

from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import Counter, defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import unquote

from . import db as database
from .adapters.files import split_names
from .adapters.youtube_api import reserve_quota
from .area import KINDS, category_of, is_closed, is_not_for_eating
from .config import Config, json_files
from .export import _atomic_write
from .extract.rules import _category
from .geo import distance_m
from .gsi import Gsi
from .http import FetchError, Http, SourceBlocked
from .japan import CITIES, PREFECTURES
from .labels import is_doubtful, shop_name
from .language import language_of
from .models import SourceCollection
from .normalize import (
    _SHOP_WORDS,
    Address,
    NameMatcher,
    _is_dish,
    branch_key,
    branches_agree,
    branches_overlap,
    fold,
    name_key,
    nfkc,
    parse_address,
)
from .osm import Osm, Poi, load
from .shorts import _ID, API, KEEP_DAYS, _judge, _link, _links, _read, find_shorts
from .store import creator_url

PAGES = 20  # per channel and run: 1,000 videos
LOOKUPS = 600  # address lookups per run. GSI gets one a second, so this is ten minutes
OSM_RADIUS_M = 150  # the same as in resolve.py
LEFT_OUT = "left_out.json"  # in pipeline/: shops that have closed, or may have. Old videos keep showing them
SHOP_CHANNELS = "shop_channels.json"  # in pipeline/: channels that belong to a restaurant or its landlord
STILL_OPEN = "still_open.json"  # in pipeline/: shops for which a search found no closure, with the day of the search
RECENT_DAYS = 180  # a new shop needs a Short or such a search that is not older
TWO_SHOPS_DAYS = 60  # videos can go online weeks after the visit, so two addresses must overlap by this much
TWO_SHOPS_M = 500  # nearer than this, two addresses can be one shop that is written in two ways
NOT_FOOD = 200  # of so many videos of a channel, one in a hundred must point to a shop. If not, it is not read further
SAVE_SECONDS = 60  # a scan that is killed reads the channels of the last minute again
OWN_SHOP = 3  # a channel that shows one shop this often, and in a third of its matches, probably belongs to it
OWN_SHOP_MANY = 10  # or this often, and in two thirds of the matches that name a shop
MAX_FAILURES = 3  # in a row, then the run stops
SEEDS = "youtube_channels.json"
QUERY_WORDS = ("グルメ", "ラーメン", "ランチ", "居酒屋", "カフェ")

_WARDS = (
    "千代田|中央|港|新宿|文京|台東|墨田|江東|品川|目黒|大田|世田谷|"
    "渋谷|中野|杉並|豊島|北|荒川|板橋|練馬|足立|葛飾|江戸川"
)  # fmt: skip
# Where an address starts. 大阪市北区 is not in Tokyo, so a ward after a city does not count.
_NO_WORDS = re.compile(
    r"〒?\s*\d{3}-\d{4}|住所|所在地|アクセス|場所|address|店舗情報|地図|google\s*maps?|マップ|\bmap\b", re.IGNORECASE
)
_HOURS_OR_WAY = re.compile(
    r"\d:\d\d|\d{2,4}-\d{2,4}-\d{4}|^[\W_]*(?:営業|定休|電話|予約|最寄|tel\b)"
    r"|^[\W_]*[^\s\W]{1,8}駅(?:から|より)?\s*(?:徒歩)?\s*(?:約?\d+分)?[\W_]*$",
    re.IGNORECASE,
)
_NAME_BEHIND = re.compile(r"\s*\([^()]*[^\W\d]{2}")  # 見本町1-2-3 (架空亭)
_BAR = re.compile(r"\b(?:hub|pub|bar)\b|パブ|バー(?!ガー|グ|ベキュー)", re.IGNORECASE)
_IZAKAYA = re.compile(r"[一-龠ぁ-ん]")
_CHINESE = re.compile(r"飯店|酒家|中華(?!そば|蕎麦)|中国")
_WARD = re.compile(r"(?<=[都道府県])[^\d\s]{1,8}?[市区]")
_START = re.compile(
    rf"(?P<pref>{'|'.join(PREFECTURES)})\s*|(?:(?<![一-龠])|(?<=住所)|(?<=所在地)|(?<=東京))(?:{_WARDS})区"
    rf"|(?<![東北])(?P<city>{'|'.join(CITIES)})市"  # 東大阪市 and 北広島市 are other cities
)
# 台東区の名店3選 and 港区で5軒 are not addresses.
_TOWN = re.compile(r"[一-龠々ァ-ヶー][一-龠々ァ-ヶーぁ-ん]{0,9}")
_PHONE = re.compile(r"(?<!\d)(?:\+81[- ]?|0)\d{1,4}[-() ]{0,2}\d{1,4}[-() ]{0,2}\d{3,4}(?!\d)")
_QUOTED = re.compile(r"[「『【〈《\"“]([^」』】〉》\"”]{1,30})[」』】〉》\"”]")
_MARKS = re.compile(r"[()\[\]{}「」『』【】〈〉《》\"“”]")
_HASHTAG = re.compile(r"#\S+")
_LABEL = re.compile(r"^(?:店名|店舗名|お店|店舗|shop|restaurant)")
# Names that say nothing about which shop it is.
_GENERIC = frozenset(map(name_key, (
    "カフェ", "喫茶", "喫茶店", "食堂", "定食", "居酒屋", "酒場", "レストラン", "バー", "ダイニング", "キッチン",
    "焼鳥", "焼き鳥", "弁当", "惣菜", "中華", "中華料理", "中国料理", "韓国料理", "インド料理", "洋食", "和食", "海鮮",
    "餃子", "売店", "パン屋", "ベーカリー", "グルメ", "ランチ", "ディナー", "テイクアウト", "ラーメン",
    "らーめん",
    "大人気", "人気", "人気店", "名物", "名店", "元祖", "初代", "老舗", "話題", "絶品", "行列", "本店", "王道",
    "一番", "かつ丼", "串揚げ", "ちゃんこ", "中華食堂",
    "中華そば", "つけ麺", "油そば", "担々麺", "カレーライス", "カレー", "ハンバーグ", "天丼", "牛丼", "海鮮丼",
    "おでん", "もつ焼き", "もつ鍋", "焼きそば", "お好み焼き", "もんじゃ", "もんじゃ焼き", "たこ焼き", "串カツ",
    "唐揚げ", "鉄板焼き", "しゃぶしゃぶ", "すき焼き", "ステーキ", "パスタ", "ピザ", "パン", "スイーツ", "デザート",
    "ケーキ", "クレープ", "かき氷", "抹茶", "おにぎり", "パンケーキ", "ジェラート", "ワイン", "ビール", "日本酒",
    "立ち飲み", "食べ放題", "飲み放題", "モーニング", "オムライス", "ハンバーガー", "ジンギスカン", "ホルモン", "火鍋",
    "麻辣湯", "点心", "飲茶", "小籠包", "刺身", "牡蠣", "ふぐ", "かに", "炭火焼", "焼き鳥屋", "ラーメン屋", "食べ歩き",
    "cafe", "coffee", "bar", "restaurant", "dining", "kitchen", "bakery", "ramen", "sushi", "curry", "izakaya",
)))  # fmt: skip
# 挽肉と米 渋谷店で修業した店主, 一蘭の向かい: the text names a shop only to say something about another one.
_ABOUT_ANOTHER = re.compile(
    r"(?:\w{1,8}店)?(?:さん|様)?(?:"
    r"(?:の|で|から|に)?(?:修[業行]|出身|独立|姉妹|系列|監修|暖簾|のれん|隣|となり|向かい|むかい|店主|店長|おーなー|料理長|しぇふ)"
    r"|(?:の|と|から)(?:すぐ|近く|裏|跡|元|同じ|場所|建物|びる|上|下|前)|があった|だった|から移)"
)
_FORMER = re.compile(r"(?:旧|(?<!地)元|以前は|かつて|かつての|前は)$")
# From such a line on, a description is about other videos.
_OTHER_VIDEOS = re.compile(
    r"(?:前回|過去|他|別|関連|おすすめ|オススメ|人気|最新)の?(?:動画|ショート|投稿|リール|shorts)", re.IGNORECASE
)
# Signs that a text is about several shops, also when their addresses cannot be read (武蔵野市, 東大阪市, 山下町145).
_LIKE_ADDRESS = re.compile(r"[都道府県市区郡町村][^\s\d、。]{1,12}\d+(?:丁目|番|-\d)|[市区郡][^\s\d、。]{1,8}[町村]\d")
_LIST_MARK = re.compile(r"[①-⑳❶-❿]|^\s*\d{1,2}[.)．）、](?!\d)", re.MULTILINE)
_LIST_TITLE = re.compile(r"(?:[2-9]|\d\d)\s*(?:選|軒|店舗|店を)|ランキング|まとめ")
_BETWEEN = re.compile(r"[\s/|・,、。!?:;~〜→=…♪★☆●■◆▼▶►#@-]+|[^\w\s]")
_ELSEWHERE = ("conflict", "block_differs")
_NOT_A_BRANCH = re.compile(r"[はがをのでもとにへや]|.*(?:の|名|人気|専門|有名|料理|お|新)店$")


# ---------------------------------------------------------------- the places we can recognise


@dataclass
class Place:
    ref: str
    names: list[str]
    branch: str | None
    candidate: dict  # what the seed file says about it, without anything the video did not state
    known: bool  # already in our seeds
    addresses: dict[str, str] = field(default_factory=dict)  # key -> as our seeds write it
    lat: float | None = None
    lng: float | None = None
    poi: Poi | None = None
    creators: set[str] = field(default_factory=set)  # who shows it in our seeds
    ask_titles: bool = False  # nothing but the titles of its Shorts says what it serves

    @property
    def label(self) -> str:
        return " ".join(x for x in (self.names[0], self.branch) if x)

    @property
    def restaurant(self) -> str:
        """The same for every branch."""
        return self.candidate.get("restaurantSlug") or name_key(self.candidate["nameJa"])

    def shares_name(self, other: Place) -> bool:
        return bool({name_key(n) for n in self.names} & {name_key(n) for n in other.names})


@dataclass
class Found:
    """One place that a text could mean."""

    place: Place
    how: str  # address, phone or branch
    in_title: bool
    branch_in_title: bool
    named_at: int = 0  # how many of the addresses in the text have this name in front of them


@dataclass
class Reading:
    found: dict[str, Found] = field(default_factory=dict)
    shops: int = 0  # how many shops the text seems to list
    doubts: list[str] = field(default_factory=list)  # about one address of the text
    conflicts: list[str] = field(default_factory=list)  # about the text as a whole
    waiting: bool = False  # an address could not be looked up now


def _says_something(key: str) -> bool:
    """Whether a name can be recognised in a text at all."""
    return len(key) >= (4 if key.isascii() else 2) and key not in _GENERIC and not _is_dish(key)


class Lines:
    """A text prepared for finding names, line by line so that words of two lines never form a name."""

    def __init__(self, text: str):
        lines = [line for line in nfkc(text).splitlines() if line.strip()]
        quoted = {name_key(q) for line in lines for q in _QUOTED.findall(line)}
        # name_key drops what stands in brackets, but in a text the name itself often does: 【架空亭 仮町店】
        lines = [_MARKS.sub(" ", line) for line in lines]
        self.keys = [name_key(line) for line in lines]
        self.folded = [fold(line) for line in lines]
        # Hashtags are left out from here on: #うどん names no shop.
        lines = [_HASHTAG.sub(" ", line) for line in lines]
        self.whole = {_LABEL.sub("", name_key(line)) for line in lines} | quoted
        # Every run of up to five neighbouring words. A name that is one of them stands alone, not inside a sentence.
        self.alone = set(self.whole)
        for line in lines:
            words = [w for w in (name_key(w) for w in _BETWEEN.split(line)) if w]
            self.alone |= {_LABEL.sub("", "".join(words[i:j])) for i in range(len(words)) for j in range(i + 1, i + 6)}

    def has(self, name: str) -> bool:
        """The text names this shop somewhere, and not only to say something about another one."""
        key = name_key(name)
        if not _says_something(key) or (len(key) == 2 and key not in self.whole):
            return False  # two characters turn up inside other words
        if key.isascii():  # bar must not be found in barbecue
            words = r"\W*".join(map(re.escape, re.findall(r"[a-z0-9]+", fold(name))))
            pattern, texts = rf"(?<![a-z0-9]){words}(?![a-z0-9])", self.folded
        else:
            pattern, texts = re.escape(key), self.keys
        return any(
            not _ABOUT_ANOTHER.match(name_key(x[m.end() :])) and not _FORMER.search(name_key(x[: m.start()]))
            for x in texts
            for m in re.finditer(pattern, x)
        )

    def stands(self, name: str) -> bool:
        """The name stands alone, or with its branch behind it. For places that only OpenStreetMap knows."""
        key = name_key(name)
        alone = key in (self.whole if len(key) == 2 else self.alone) or bool(self.branches([name]))
        return alone and self.has(name)

    def branches(self, names: list[str]) -> set[str]:
        """The branches that the text gives to a shop: 仮町店 for 架空亭 仮町店."""
        keys = [k for k in map(name_key, names) if len(k) >= 2]
        rest = {a.removeprefix(k) for a in self.alone for k in keys if a.startswith(k) and a.endswith("店")}
        return {b for b in rest if 2 <= len(b) <= 12 and not _NOT_A_BRANCH.match(b)}


def _fits(place: Place, said: set[str]) -> bool:
    """Whether the branch in the text can be this one. Without a branch on either side there is nothing to compare."""
    if not said or not place.branch:
        return True
    loose = place.known and any(branches_overlap(b, place.branch) for b in said)  # 新宿 in our list, 新宿東口店 there
    return loose or any(branches_agree(b, place.branch) for b in said)


class Finder:
    def __init__(self, cfg: Config, osm: Osm, gsi: Gsi):
        self.osm, self.gsi = osm, gsi
        self.names = NameMatcher({s.name_ja.split("〈")[0] for s in osm.stations})
        self.shop_channels = _shop_channels(cfg)
        self.today = cfg.now().date().isoformat()
        self.known = self._from_seeds(cfg)
        self.by_address: dict[str, list[Place]] = defaultdict(list)
        for place in self.known:
            for key in place.addresses:
                self.by_address[key].append(place)
        self._by_phone, self._by_branch = self._index()

    def _from_seeds(self, cfg: Config) -> list[Place]:
        out: dict[tuple, Place] = {}
        cached = Gsi(cfg.gsi_cache_path, None, cfg.now_iso)
        keep = ("restaurantSlug", "branchSlug", "singleBranch", "nameJa", "nameZh", "branchJa", "category")
        for path in json_files(cfg.seeds_dir):
            for c, creator in _read(path, lambda b: [
                (x, p["creator"].get("url")) for p in b["posts"] for x in p.get("candidates", [])
            ]):  # fmt: skip
                name = c.get("nameJa")
                address = parse_address(c["address"]) if c.get("address") else None
                # Entries that link-shorts added have no slug, so their name and address tell them apart.
                if not name or not (c.get("restaurantSlug") or address):
                    continue
                # An entry with neither a branch nor "the only one" is told apart by its address.
                sure = c.get("branchSlug") or c.get("singleBranch")
                shop = c.get("restaurantSlug") or name_key(name)
                key = (shop, c.get("branchSlug") or (None if sure or not address else address.key))
                place = out.setdefault(key, Place(
                    "-".join(x for x in key if x), [name, *c.get("aliases", [])], c.get("branchJa"),
                    {k: c[k] for k in keep if c.get(k) is not None}, True,
                ))  # fmt: skip
                more = [name, c.get("nameZh"), *c.get("aliases", [])]
                place.names += [n for n in more if n and n not in place.names]
                if creator:
                    place.creators.add(creator_url(creator))
                if address:
                    # With the floor if any entry gives it: without it, two shops of one building go to review.
                    if address.rest or address.key not in place.addresses:
                        place.addresses[address.key] = address.display
                    where = cached.locate(address)
                    if place.lat is None and where.level in ("building", "block"):
                        place.lat, place.lng = where.lat, where.lng
        return list(out.values())

    def _index(self) -> tuple[dict[str, list[Poi]], dict[str, list[Place]]]:
        phones: dict[str, list[Poi]] = defaultdict(list)
        branches: dict[str, list[Place]] = defaultdict(list)
        for place in self.known:
            if place.branch and name_key(place.branch).endswith("店"):
                for name in place.names:
                    branches[name_key(name) + name_key(place.branch)].append(place)
        for poi in self.osm.pois:
            if not self._usable(poi):
                continue
            for key in ("phone", "contact:phone"):
                for number in re.split(r"[;,/]", poi.tags.get(key, "")):
                    if digits := _digits(number):
                        phones[digits].append(poi)
            if poi.branch and name_key(poi.branch).endswith("店"):
                key = name_key(poi.tags["name"]) + name_key(poi.branch)
                if not any(p.known for p in branches[key]):
                    branches[key].append(self._from_poi(poi))
        return phones, {k: v for k, v in branches.items() if len(k) >= 6 and len({p.ref for p in v}) == 1}

    def _usable(self, poi: Poi) -> bool:
        return poi.tags.get("amenity") in KINDS and not is_closed(poi, self.today) and not is_not_for_eating(poi)

    def _from_poi(self, poi: Poi) -> Place:
        name = poi.tags.get("name:ja") or poi.tags["name"]
        branch = poi.branch or self.names.own_branch([name])[0]
        kind = category_of(poi.tags) or _category(name)
        if kind == "other" and poi.tags.get("amenity") == "cafe":
            kind = "cafe"
        elif kind == "other" and poi.tags.get("amenity") == "pub" and _IZAKAYA.search(name) and not _BAR.search(name):
            kind = "izakaya"  # OpenStreetMap calls it a pub in Japan, but BOMBAY SIZZLERS is none
        # A Chinese or Italian restaurant is not a ramen shop because two videos show its noodles.
        ask = kind == "other" and not poi.tags.get("cuisine") and not _CHINESE.search(name)
        candidate = {"nameJa": name, "category": kind}
        if branch:
            candidate["branchJa"] = branch
        return Place(poi.ref, poi.names, poi.branch, candidate, False, {}, poi.lat, poi.lng, poi, ask_titles=ask)

    def _ours(self, poi: Poi) -> list[Place]:
        """The entries in our seeds that can be this OpenStreetMap place."""
        return [
            p for p in self._listed_near(poi.lat, poi.lng)
            if self.names.similar(p.names, poi.names, p.branch, poi.branch)
            and (branches_agree(p.branch, poi.branch) is not False or branches_overlap(p.branch, poi.branch))
        ]  # fmt: skip

    def _listed_near(self, lat: float, lng: float) -> list[Place]:
        return [
            p for p in self.known
            if p.lat is not None and abs(p.lat - lat) < 0.002 and distance_m(p.lat, p.lng, lat, lng) <= OSM_RADIUS_M
        ]  # fmt: skip

    # ------------------------------------------------------------ reading one text

    def signals(self, title: str, description: str) -> bool:
        """Whether the text names an address, a known phone number or a branch. Asks nobody."""
        description = _own_part(description)
        text = f"{title}\n{description}"
        return bool(self._blocks(title, description) or self._phones(text) or self._branches(Lines(text)))

    def _blocks(self, title: str, description: str) -> list[Block]:
        """One number is a whole address only in some old towns (山下町145), so then we must know it already."""
        both = addresses(description), addresses(title)
        kept = ([b for b in found if len(b.address.numbers) > 1 or b.address.key in self.by_address] for found in both)
        return next(kept) or next(kept)

    def read(self, title: str, description: str) -> Reading:
        out = Reading()
        description = _own_part(description)
        head, whole = Lines(title), Lines(f"{title}\n{description}")
        blocks = self._blocks(title, description)
        # An address can stand twice in a text, the second time behind "Google Map:".
        texts: dict[str, list[str]] = defaultdict(list)
        for b in blocks:
            texts[b.address.key].append(b.before)
        before = {key: Lines("\n".join(parts)) for key, parts in texts.items()}
        everything = Lines("\n".join([title, *(x for b in blocks for x in (b.before, b.after))])) if blocks else head
        for block in blocks:
            alone = len(before) == 1
            self._at_address(out, block.address, everything if alone else before[block.address.key], head)
        others = []
        for poi in self._phones(f"{title}\n{description}"):
            if any(whole.has(n) for n in poi.names):
                ours = self._ours(poi)
                others.append(ours[0] if len(ours) == 1 else self._from_poi(poi))
        for how, places in (("phone", others), ("branch", self._branches(whole))):
            for place in places:
                if any(_is_same(f.place, place) for f in out.found.values()):
                    continue
                several = len(whole.branches(place.names)) > 1 and not _in_title(place, head)
                if several:
                    out.conflicts.append(f"the text gives {place.names[0]} several branches and the title none of them")
                elif blocks:
                    out.conflicts.append(f"the text also names {place.label}, which is not at an address it gives")
                else:
                    self._add(out, place, how, head)
        named = {b.address.key for b in blocks if not self._only_a_branch(b)}
        for found in out.found.values():
            # An address without a name of its own can be another branch: 架空亭, then 【仮町店】 and 【別町店】.
            found.named_at = len(before.keys() - named) + sum(
                key in named and any(lines.has(n) for n in found.place.names) for key, lines in before.items()
            )
        out.shops = max(len(before), len(out.found), 2 if _names_several(title, description) else 0)
        return out

    def _add(self, out: Reading, place: Place, how: str, head: Lines) -> None:
        named = any(head.has(n) for n in place.names)
        out.found.setdefault(place.ref, Found(place, how, named, _in_title(place, head)))

    def _at_address(self, out: Reading, address: Address, near: Lines, head: Lines) -> None:
        listed = self.by_address.get(address.key, [])
        if listed:
            hits = [p for p in listed if any(near.has(n) or head.has(n) for n in p.names)]
            if not hits:
                # Two shops at one address both go to review, so the one on the map would disappear from it.
                out.doubts.append(f"{address.query}: another shop is listed there already")
                return
        else:
            where = self.gsi.locate(address)
            if where.level == "unavailable":
                out.waiting = True
                return
            if where.level != "building":
                out.doubts.append(f"{address.query}: the address was not located to the building")
                return
            # A listed shop counts only at its own address. Near it, the text may mean another branch or a neighbour.
            close = [p for p in self._listed_near(where.lat, where.lng)
                     if any(near.has(n) or head.has(n) for n in p.names)]  # fmt: skip
            if close:
                out.doubts.append(f"{address.query}: {close[0].label} is listed nearby with another address")
                return
            hits = self._near_osm(address, where.lat, where.lng, near, head)
        hits = _same_shop(_longest(hits, near, head))
        if len(hits) != 1:
            names = ", ".join(p.label for p in hits)
            why = f"could be {names}" if hits else "no listed place there has a name from the text"
            out.doubts.append(f"{address.query}: {why}")
            return
        place = hits[0]
        if not _fits(place, near.branches(place.names) or head.branches(place.names)):
            out.doubts.append(f"{address.query}: the text gives {place.label} another branch name")
            return
        # Our own spelling may add the floor. Without it, the shop would seem to share the address with others.
        stated = place.addresses.get(address.key, address.query)
        self._add(out, replace(place, candidate=place.candidate | {"address": stated}), "address", head)

    def _near_osm(self, address: Address, lat: float, lng: float, near: Lines, head: Lines) -> list[Place]:
        return [
            place
            for poi, _ in self.osm.near(lat, lng, OSM_RADIUS_M)
            if self._usable(poi) and poi.address_verdict(address) not in _ELSEWHERE
            for place in [self._from_poi(poi)]
            if name_key(place.names[0]) not in self.names.places  # a bar called 上野
            and any(near.stands(n) or head.stands(n) for n in place.names)
            and not self._ours(poi)
        ]

    def _only_a_branch(self, block: Block) -> bool:
        """Whether nothing but a branch stands in front of an address: 【仮町店】, 2. 上野, or nothing at all."""
        if _NAME_BEHIND.match(block.address.rest):
            return False
        lines = [_NO_WORDS.sub("", x) for x in nfkc(block.before).splitlines() if not _HOURS_OR_WAY.search(x)]
        words = [[w for w in map(name_key, _BETWEEN.split(_MARKS.sub(" ", x))) if w and not w.isdigit()] for x in lines]
        last = next((w for w in reversed(words) if w), [])
        if len(last) > 1:
            return False
        # 四つ角飯店 is a name, 仮町店 is not.
        return not last or last[0] in self.names.places or (
            last[0].endswith("店") and len(last[0]) <= 10 and not last[0].endswith(_SHOP_WORDS)
        )  # fmt: skip

    def _phones(self, text: str) -> list[Poi]:
        found = [self._by_phone.get(_digits(m) or "", []) for m in _PHONE.findall(nfkc(text))]
        return [pois[0] for pois in found if len(pois) == 1]  # a number shared by several places proves nothing

    def _branches(self, lines: Lines) -> list[Place]:
        """Shops named together with their branch, standing alone: not 架空亭 仮町店で修業した店主."""
        found = (self._by_branch[key][0] for key in lines.alone & self._by_branch.keys())
        return [p for p in found if any(lines.has(n) for n in p.names)]


def _in_title(place: Place, head: Lines) -> bool:
    """Whether the title gives this branch."""
    return any(branches_agree(b, place.branch) for b in head.branches(place.names))


def _is_same(a: Place, b: Place) -> bool:
    return a.ref == b.ref or (a.shares_name(b) and branches_agree(a.branch, b.branch) is not False)


def _candidates(body: dict) -> list[dict]:
    return [c for p in body["posts"] for c in p.get("candidates", [])]


def _longest(hits: list[Place], near: Lines, head: Lines) -> list[Place]:
    """Without places whose name is only a part of another hit: もと村 next to 牛かつもと村."""
    seen = {
        p.ref: max((name_key(n) for n in p.names if any(x.has(n) or x.stands(n) for x in (near, head))), key=len)
        for p in hits
    }
    return [p for p in hits if not any(seen[p.ref] != o and seen[p.ref] in o for o in seen.values())]


def _same_shop(hits: list[Place]) -> list[Place]:
    """Our seeds can list one shop twice, once without saying that it is the only one. Then the full entry counts."""
    slugs = {p.candidate.get("restaurantSlug") for p in hits}
    if len(hits) < 2 or len(slugs) > 1 or None in slugs or len({a for p in hits for a in p.addresses}) > 1:
        return hits
    sure = [p for p in hits if p.candidate.get("branchSlug") or p.candidate.get("singleBranch")]
    return sure if len(sure) == 1 else hits


def _digits(number: str) -> str | None:
    digits = re.sub(r"\D", "", re.sub(r"^\s*\+81[\s-]*0?", "0", nfkc(number)))
    return digits if len(digits) in (10, 11) and digits[0] == "0" and digits[1] != "0" else None


def _own_part(description: str) -> str:
    """The description without the links to other videos at its end."""
    lines = description.splitlines()
    return "\n".join(lines[: next((i for i, line in enumerate(lines) if _OTHER_VIDEOS.search(line)), len(lines))])


def _names_several(title: str, description: str) -> bool:
    """Whether the text seems to list several shops, even if only one address in it can be read."""
    text = f"{title}\n{description}"
    if len(_LIST_MARK.findall(text)) > 1 or _LIST_TITLE.search(nfkc(text)):
        return True
    for part in (title, description):
        blocks = addresses(part)
        # What is left when the addresses that we can read are taken out.
        rest = [blocks[0].before, *(b.address.rest + b.after for b in blocks)] if blocks else [part]
        if (
            any(_LIKE_ADDRESS.search(re.sub(r"[ー―−‐–]", "-", nfkc(x))) for x in rest)
            or part.count("〒") > max(len(blocks), 1)
            or (len(blocks) > 1 and any(len(b.address.numbers) == 1 for b in blocks))
        ):
            return True
    return False


@dataclass
class Block:
    address: Address
    before: str  # the text since the previous address, where the name of the shop normally stands
    after: str


def addresses(text: str) -> list[Block]:
    """The addresses in a free text, each with the text around it. The address itself is left out of that text."""
    # 3ー17ー7 is typed with the long vowel mark as often as with a dash.
    text = re.sub(r"(?<=\d)[ー―](?=\d)", "-", nfkc(text))
    spots: list[tuple[int, int, Address]] = []
    offset = 0
    for line in text.splitlines(keepends=True):
        starts = []
        for m in _START.finditer(line):
            if not starts or m.start() > starts[-1].end():  # 東京都 and 台東区 belong together
                starts.append(m)
        for i, m in enumerate(starts):
            end = min(starts[i + 1].start() if i + 1 < len(starts) else len(line), m.start() + 80)
            prefix = "" if m["pref"] else CITIES[m["city"]] if m["city"] else "東京都"
            address = parse_address(prefix + line[m.start() : end].strip())
            if address and _TOWN.fullmatch(address.town):
                spots.append((offset + m.start(), offset + end, address))
        offset += len(line)
    out = []
    for i, (start, end, address) in enumerate(spots):
        before = text[spots[i - 1][1] if i else 0 : start]
        after = text[end : spots[i + 1][0] if i + 1 < len(spots) else len(text)]
        out.append(Block(address, before, after))
    return out


# ---------------------------------------------------------------- the files


def _matches_path(cfg: Config) -> Path:
    return cfg.work_dir / "channel_matches.json"


def _state_path(cfg: Config) -> Path:
    return cfg.work_dir / "channel_state.json"


def _save(path: Path, body: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    _atomic_write(path, json.dumps(body, ensure_ascii=False, indent=1))


def _known(cfg: Config) -> set[str | None]:
    return {link for f in json_files(cfg.seeds_dir) for link in _read(f, _links)}


def _state(cfg: Config) -> dict:
    return _read(_state_path(cfg), dict) if _state_path(cfg).exists() else {}


def purge(cfg: Config) -> dict[str, dict]:
    """Drop entries past KEEP_DAYS. Returns the others."""
    path = _matches_path(cfg)
    if not path.exists():
        return {}
    oldest = (cfg.now() - timedelta(days=KEEP_DAYS)).isoformat().replace("+00:00", "Z")
    entries, kept = _read(path, lambda body: (body, {k: v for k, v in body.items() if v["foundAt"] > oldest}))
    if len(kept) < len(entries):
        # Their channels are read again from the start, or a match that was not used in time would never come back.
        known, state = _known(cfg), _state(cfg)
        for vid in entries.keys() - kept.keys():
            if entries[vid].get("status") != "unclear" and _link(vid) not in known:
                state.pop(entries[vid].get("channel"), None)
        _save(_state_path(cfg), state)
        _save(path, kept)
    return kept


# ---------------------------------------------------------------- the scan


class _QuotaReached(Exception):
    pass


class _Refused(FetchError):
    """An answer about this one channel or page, such as 404. Asking again would not help."""


# YouTube answers 403 for these too, but they say nothing about our key.
_ONE_CHANNEL = frozenset({"playlistItemsNotAccessible", "channelForbidden", "channelClosed", "channelSuspended"})


def _reasons(response) -> set[str]:
    """The reason codes of an error, such as quotaExceeded or accessNotConfigured. Never its free text."""
    try:
        error = response.json()["error"]
        found = [e.get("reason") for e in [*error.get("errors", []), *error.get("details", [])]]
    except (ValueError, KeyError, TypeError, AttributeError):
        return set()
    return {r for r in found if isinstance(r, str) and re.fullmatch(r"[A-Za-z_]{1,40}", r)}


class Scanner:
    def __init__(self, db: sqlite3.Connection, cfg: Config, http: Http, finder: Finder):
        self.db, self.cfg, self.http, self.finder = db, cfg, http, finder
        self.key = cfg.env["YOUTUBE_API_KEY"].strip()
        self.units = 0
        self.failures = 0  # in a row

    def ask(self, method: str, params: dict) -> dict:
        with database.transaction(self.db):
            if not reserve_quota(self.db, self.cfg, 1):
                raise _QuotaReached
        self.units += 1
        try:
            # The key goes in a header, so it never appears in a URL or log.
            response = self.http.get(
                API + method, params=params, headers={"X-Goog-Api-Key": self.key}, blocks=frozenset()
            )  # fmt: skip
            status, reasons = response.status_code, _reasons(response) if response.status_code != 200 else set()
            answer = " ".join([f"YouTube answered {status}", *sorted(reasons)])
            if "API_KEY_INVALID" in reasons or (status in (401, 403, 429) and not reasons & _ONE_CHANNEL):
                raise SourceBlocked(answer)
            if status != 200:
                raise _Refused(answer) if status < 500 else FetchError(answer)
            try:
                body = response.json()
                body |= {"items": [i for i in body.get("items") or [] if isinstance(i, dict)]}
            except (ValueError, AttributeError, TypeError) as exc:
                raise FetchError("unexpected YouTube answer") from exc
        except _Refused:
            self.failures = 0
            raise
        except FetchError as exc:
            self.failures += 1
            if self.failures >= MAX_FAILURES:
                raise SourceBlocked(f"{exc}, {self.failures} times in a row") from exc
            raise
        self.failures = 0
        return body

    def handles(self, links: Iterable[str], skipped: Counter) -> dict[str, str]:
        """Channel id -> the link we already use for it."""
        out = {}
        for link in links:
            tail = link.rsplit("/", 1)[1]
            if tail.startswith("@"):
                try:
                    items = self.ask("channels", {"part": "id", "forHandle": unquote(tail), "maxResults": 1})["items"]
                except FetchError as exc:
                    skipped[f"channel not found ({exc})"] += 1
                    continue
                if items:
                    out[items[0]["id"]] = link
            elif re.fullmatch(r"UC[\w-]{22}", tail, re.ASCII):
                out[tail] = link
        return out

    def videos(self, channel: str, state: dict, pages: int) -> tuple[list[dict], dict]:
        """New uploads first, then older ones from where the last run stopped. Returns them and the next state."""
        started, since, backlog = self.cfg.now_iso(), state.get("since"), state.get("backlog")
        # Upload dates can lie a little before the moment a video becomes public.
        until = (self.cfg.now().fromisoformat(since) - timedelta(days=2)).isoformat() if since else ""
        found: dict[str, dict] = {}
        token, done = None, False
        while pages > 0 and not done:
            items, token = self._page(channel, token)
            pages -= 1
            found |= {i["id"]: i for i in items}
            done = not token or bool(until and items and items[-1]["publishedAt"].replace("Z", "+00:00") < until)
        if not done:
            backlog = token  # it leads to everything older, so it also covers what the old one did
        while pages > 0 and done and backlog:
            items, backlog = self._page(channel, backlog)
            pages -= 1
            found |= {i["id"]: i for i in items}
        return list(found.values()), {"since": started} | ({"backlog": backlog} if backlog else {})

    def _page(self, channel: str, token: str | None) -> tuple[list[dict], str | None]:
        body = self.ask("playlistItems", {
            "part": "snippet", "playlistId": "UU" + channel[2:], "maxResults": 50,
            **({"pageToken": token} if token else {}),
            "fields": "nextPageToken,items/snippet(title,description,publishedAt,resourceId/videoId)",
        })  # fmt: skip
        items = [
            {"id": s["resourceId"]["videoId"], "title": s.get("title", ""), "description": s.get("description", ""),
             "publishedAt": s["publishedAt"]}
            for s in (i.get("snippet") or {} for i in body["items"])
            if _ID.fullmatch((s.get("resourceId") or {}).get("videoId") or "") and s.get("publishedAt")
        ]  # fmt: skip
        return items, body.get("nextPageToken")

    def judge(self, ids: list[str], channel: str) -> tuple[dict[str, dict], Counter]:
        """Only now is each video itself looked up: length, shape and paid label."""
        good, skipped = {}, Counter()
        for i in range(0, len(ids), 50):
            part = ids[i : i + 50]
            videos = self.ask("videos", {
                "part": "snippet,contentDetails,paidProductPlacementDetails,player", "maxHeight": 1000,
                "id": ",".join(part),
            })["items"]  # fmt: skip
            skipped["gone"] += len(part) - len(videos)
            for video in videos:
                try:
                    why, entry = _judge(video, "", self.cfg)
                    entry |= {"channel": channel, "channelName": video["snippet"].get("channelTitle", "")}
                    player = video.get("player") or {}
                    if not why and int(player.get("embedWidth") or 0) > int(player.get("embedHeight") or 0) > 0:
                        why = "not vertical"
                except (KeyError, TypeError, AttributeError, ValueError):
                    why, entry = "unclear answer", {}
                if why:
                    skipped[why] += 1
                else:
                    good[video["id"]] = entry
        return good, skipped


def decide(reading: Reading) -> tuple[str, list[Place], str]:
    """(status, places, reason). Any doubt means unclear: a missing Short is better than a wrong one."""
    if reading.waiting:
        return "waiting", [], ""
    found = list(reading.found.values())
    places = [f.place for f in found]
    if reading.conflicts:
        return "unclear", places, "; ".join(reading.conflicts)
    if reading.shops > 1:
        titled = [f for f in found if f.in_title]
        # もと村 is also in a title that says 牛かつもと村.
        titled = [f for f in titled if not any(_part_of(f.place, g.place) for g in titled if g is not f)]
        # And when the title gives the branch, the other branches of that name are out.
        exact = [f.place for f in titled if f.branch_in_title]
        titled = [f for f in titled if f.branch_in_title or not any(f.place.shares_name(p) for p in exact)]
        if not titled:
            return "unclear", places, "the text lists several shops and the title names none of them"
        for f in titled:
            same = sum(f.place.shares_name(g.place) for g in found)
            if max(f.named_at, same) > 1 and not f.branch_in_title:
                return "unclear", places, f"the text lists several branches and the title does not say {f.place.label}"
        places = [f.place for f in titled]
    elif reading.doubts or not found:
        return "unclear", places, "; ".join(reading.doubts)
    elif found[0].how != "address" and not found[0].in_title:
        return "unclear", places, "the title does not name this shop, and the text gives no address"
    for p in places:
        c = p.candidate
        if not c.get("address") and not (p.known and (c.get("branchSlug") or c.get("singleBranch"))):
            return "unclear", places, "the text gives no address, and without one the place is not certain"
    return ("linked" if all(p.known for p in places) else "new"), places, ""


# The doubts that a labelled name can settle: the address is clear, only the shop is not known.
_SOLVABLE = ("no listed place there has a name from the text", "the address was not located to the building")
_FLOOR = re.compile(r"[^、。()|/※]{0,25}?B?\d{1,2}(?:F|階)")


def _labelled(finder: Finder, reading: Reading, base: dict) -> tuple[str, Place] | None:
    """A shop that neither our list nor our reading of OpenStreetMap has, when the description labels its name.

    "labelled": nothing else confirms it, so it can only go to the review queue. "new": OpenStreetMap has it under a
    similar name, so the publishing gate can publish it.
    """
    if reading.shops != 1 or reading.found or reading.conflicts or len(reading.doubts) != 1:
        return None
    description = _own_part(base["description"])
    block = finder._blocks(base["title"], description)[0]
    name = shop_name(base["title"], description, block.before)
    if not name or is_doubtful(name) or not reading.doubts[0].endswith(_SOLVABLE):
        return None
    key, clear = finder.names.own_branch([name])
    branch = None
    if key:
        start = next((i for i in range(len(name) - 1, 0, -1) if name_key(name[i:]) == key), 0)
        name, branch = name[:start].strip(), name[start:].strip()
        # 47都道府県の日本酒 夢酒渋谷店 under a title with #夢酒渋谷店: the last word is the name, not a branch.
        title = name_key(base["title"].replace("#", " "))
        if name_key(branch) in title and name_key(name) not in title:
            return None
    text = Lines(f"{base['title']}\n{description}")
    if not clear or not _says_something(name_key(name)) or name_key(name) in finder.names.places or not text.has(name):
        return None
    # A second entry for a shop that we list would send both to review, so the listed one would leave the map.
    if any(
        finder.names.similar([name], p.names, branch, p.branch) and branches_agree(branch, p.branch) is not False
        for p in finder.known
    ):
        return None
    where = finder.gsi.locate(block.address)
    if where.level not in ("building", "block"):
        return None
    similar = [  # what resolve.py will match
        poi for poi, _ in finder.osm.near(where.lat, where.lng, OSM_RADIUS_M)
        if finder.names.similar([name], poi.names, branch, poi.branch)
    ]  # fmt: skip
    # With the floor, or two shops of one building could not be told apart. The rest of the line can be anything.
    floor = _FLOOR.match(block.address.rest)
    address = f"{block.address.query} {floor[0].strip() if floor else ''}".strip()
    if similar:
        poi = similar[0]
        if where.level != "building" or len(similar) > 1 or not finder._usable(poi) or finder._ours(poi):
            return None
        if branches_agree(branch, poi.branch) is False or poi.address_verdict(block.address) in _ELSEWHERE:
            return None
        place = finder._from_poi(poi)
        return "new", replace(place, candidate=place.candidate | {"address": address})
    kind = _category(name)
    candidate = {"nameJa": name, "category": _category(base["title"]) if kind == "other" else kind}
    if branch:
        candidate["branchJa"] = branch
    candidate["address"] = address
    return "labelled", Place(f"labelled-{block.address.key}", [name], branch, candidate, False)


def _part_of(a: Place, b: Place) -> bool:
    x, y = name_key(a.names[0]), name_key(b.names[0])
    return x != y and x in y


def _entry(finder: Finder, base: dict, link: str) -> dict:
    """The decision about one Short, with what is needed to check it."""
    reading = finder.read(base["title"], base["description"])
    status, places, reason = decide(reading)
    if status == "unclear" and (labelled := _labelled(finder, reading, base)):
        status, places, reason = labelled[0], [labelled[1]], ""
    elif status in ("linked", "new") and (other := _other_name(finder, reading, base, places)):
        status, reason = "unclear", f"the description calls the shop {other}"
    if status in ("linked", "new", "labelled"):
        if base["channel"] in finder.shop_channels:
            status, reason = "unclear", _LISTED_OWNER
        elif any(_named_after(finder, base.get("channelName", ""), p) for p in places):
            status, reason = "unclear", _NAMESAKE
    return {k: v for k, v in base.items() if k not in ("query", "hasAddress")} | {
        "channelUrl": link, "status": status, "reason": reason,
        "places": [
            {"ref": p.ref, "restaurant": p.restaurant, "name": p.label, "known": p.known, "candidate": p.candidate}
            | ({"askTitles": True} if p.ask_titles else {})
            for p in places
        ],
    }  # fmt: skip


def _other_name(finder: Finder, reading: Reading, base: dict, places: list[Place]) -> str | None:
    """The labelled name, if it is not the place that we found. A text about the new shop of an old family also names
    the old one, which can still be on the map next door."""
    description = _own_part(base["description"])
    blocks = finder._blocks(base["title"], description)
    if reading.shops != 1 or len(places) != 1 or not blocks:
        return None
    name, own = shop_name(base["title"], description, blocks[0].before), places[0].names
    if not name or finder.names.similar([name], own):
        return None
    key = name_key(name)
    return None if any(k and (k in key or key in k) for k in map(name_key, own)) else name


_CHANNEL_WORDS = re.compile(r"公式|オフィシャル|チャンネル|ちゃんねる|\bofficial\b|\bchannel\b", re.IGNORECASE)


def _named_after(finder: Finder, channel: str, place: Place) -> bool:
    full, short_title = name_key(channel), name_key(_CHANNEL_WORDS.sub(" ", nfkc(channel)))
    names = {k for n in place.names for k in (name_key(n), finder.names.core(n, place.branch))}
    # The owner of 架空亭新宿 is called 架空亭.
    short = {k.removesuffix(p) for k in names for p in finder.names.places if k.endswith(p)}
    names |= {k for k in short if len(k) >= 3 and not _is_dish(k)}
    names = {k for k in names if len(k) >= 2 and k not in _GENERIC}
    if any(k in full or k in short_title for k in names):
        return True
    # うどんチャンネル and 下北沢チャンネル do not belong to うどん花丸 下北沢.
    titles = {full} if _is_dish(short_title) or short_title in finder.names.places else {full, short_title}
    return any(len(t) >= 3 and t not in _GENERIC and any(t in k for k in names) for t in titles)


_OWN = "this channel keeps showing this shop, so it may be its own"
_NAMESAKE = "the channel has the name of the shop, so it may be its own"
_LISTED_OWNER = f"{SHOP_CHANNELS} says that this channel belongs to a shop"
_ITS_OWN = (_OWN, _NAMESAKE, _LISTED_OWNER)


def _both(place: dict) -> set[str]:
    return {place["restaurant"], name_key(place["candidate"]["nameJa"])}


def _own_shops(matches: dict[str, dict]) -> None:
    """A channel that keeps showing one restaurant, whichever branch, is probably its own."""
    channels: dict[str, list[dict]] = defaultdict(list)
    for e in matches.values():
        channels[e["channel"]].append(e)
    for entries in channels.values():
        # By name too: a shop gets its slug when it is listed, and the older videos do not have it.
        counts = Counter(r for e in entries for r in {r for p in e["places"] for r in _both(p)})
        named = sum(bool(e["places"]) for e in entries)
        own = {
            r for r, n in counts.items()
            if (n >= OWN_SHOP and n * 3 >= len(entries)) or (n >= OWN_SHOP_MANY and n * 3 >= named * 2)
        }  # fmt: skip
        for e in entries:
            if e["status"] in ("linked", "new", "labelled") and any(_both(p) & own for p in e["places"]):
                e["status"], e["reason"] = "unclear", _OWN


def _same_labels(matches: dict[str, dict]) -> None:
    """Videos can spell one shop differently. At one address, 花丸 and うどん花丸 get the more frequent name."""
    at: dict[str, list[dict]] = defaultdict(list)
    for e in matches.values():
        if e["status"] == "labelled":
            at[e["places"][0]["ref"]].append(e["places"][0])
    for places in at.values():
        groups: list[list[dict]] = []
        for p in places:
            home = next((g for g in groups if all(_one_shop(p["candidate"], q["candidate"]) for q in g)), None)
            home.append(p) if home else groups.append([p])
        for group in groups:
            shops = [p["candidate"] for p in group]
            name = Counter(c["nameJa"] for c in shops).most_common(1)[0][0]
            kinds = Counter(c["category"] for c in shops if c["category"] != "other").most_common(1)
            branch = next((c["branchJa"] for c in shops if c.get("branchJa")), None)
            # The longest address is the one with the floor.
            one = {"nameJa": name, "address": max((c["address"] for c in shops), key=len)}
            one |= ({"category": kinds[0][0]} if kinds else {}) | ({"branchJa": branch} if branch else {})
            for p in group:
                p["candidate"] |= one
                p |= {"name": " ".join(x for x in (name, branch) if x), "restaurant": name_key(name)}


def _same_kinds(matches: dict[str, dict]) -> None:
    """What a new shop serves, if OpenStreetMap does not say it: two titles or more, and twice as many as for the
    next kind. One title can be about a side dish."""
    at: dict[str, list[tuple[dict, str]]] = defaultdict(list)
    for e in matches.values():
        for p in e["places"] if e["status"] == "new" else []:
            if p.get("askTitles"):
                at[p["ref"]].append((p["candidate"], _category(e["title"])))
    for found in at.values():
        kinds = Counter(kind for _, kind in found if kind != "other").most_common(2)
        sure = kinds and kinds[0][1] >= 2 * max([1, *(n for _, n in kinds[1:])])
        for candidate, _ in found:
            candidate["category"] = kinds[0][0] if sure else "other"


def _one_shop(a: dict, b: dict) -> bool:
    """うどん花丸 1F and とんかつ花丸 2F are two."""
    x, y = name_key(a["nameJa"]), name_key(b["nameJa"])
    floors = {
        f[-1].replace("地下", "B") for c in (a, b) if (f := re.findall(r"(?:B|地下)?\d{1,2}(?=F|階)", c["address"]))
    }
    return (x in y or y in x) and len(floors) < 2 and branches_agree(a.get("branchJa"), b.get("branchJa")) is not False


def _judge_again(finder: Finder, matches: dict[str, dict]) -> None:
    """Our own list has grown since. A channel's own shop stays out, also when its older videos have been dropped."""
    # The newest first: a run can look up only so many addresses.
    for vid, e in sorted(matches.items(), key=lambda item: item[1]["publishedAt"], reverse=True):
        if e["reason"] != _OWN:
            matches[vid] = _entry(finder, e, e["channelUrl"])
    _same_labels(matches)
    _same_kinds(matches)
    _own_shops(matches)


def look_up(cfg: Config, gsi_http: Http, lookups: int = LOOKUPS) -> dict:
    """Judge the found Shorts again and look up the addresses they wait for. YouTube is not asked: no key needed."""
    matches = purge(cfg)
    gsi = Gsi(cfg.gsi_cache_path, _Limited(gsi_http, lookups), cfg.now_iso)
    _judge_again(Finder(cfg, load(cfg.osm_dir), gsi), matches)
    _save(_matches_path(cfg), matches)
    return {"inFile": _in_file(matches), "gsi": gsi.error or "ok", "file": str(_matches_path(cfg))}


def _in_file(matches: dict[str, dict]) -> dict[str, int]:
    status = Counter(m["status"] for m in matches.values())
    return {k: status[k] for k in ("linked", "new", "labelled", "unclear", "waiting")}


def scan(
    db: sqlite3.Connection, cfg: Config, http: Http, gsi_http: Http, pages: int = PAGES, searches: int = 0,
    names: int = 0,
) -> dict:  # fmt: skip
    """Give a `http` without retries: every attempt may count against the quota."""
    matches = purge(cfg)
    if not cfg.env.get("YOUTUBE_API_KEY", "").strip():
        raise FetchError("YOUTUBE_API_KEY is not set. See .env.example")
    state, known = _state(cfg), _known(cfg)
    known |= {_link(vid) for vid in state.get("written", [])}  # also those that a person has deleted since
    gsi = Gsi(cfg.gsi_cache_path, _Limited(gsi_http, LOOKUPS), cfg.now_iso)
    scanner = Scanner(db, cfg, http, Finder(cfg, load(cfg.osm_dir), gsi))
    out: dict = {"status": "ok", "searches": 0, "names": 0, "channels": 0, "videosRead": 0, "withSignal": 0}
    skipped: Counter = Counter()

    def save() -> None:
        _same_labels(matches)
        _same_kinds(matches)
        _own_shops(matches)
        _save(_matches_path(cfg), matches)
        _save(_state_path(cfg), state)

    def save_state() -> None:
        _save(_state_path(cfg), state)

    saved = time.monotonic()
    _judge_again(scanner.finder, matches)
    out["searches"], problem = _search(db, cfg, http, state, searches, save_state)
    if not problem:
        out["names"], problem = _search_names(
            db, cfg, http, state, _by_fame(scanner.finder, matches), names, save_state
        )
    if problem:  # searches have a daily limit of their own, so the channels are still read
        out["status"], out["searchesStopped"] = "partial", problem
    try:
        links = scanner.handles(_channel_links(cfg), skipped)
        # Channels that were never tried come first, then the one that waited longest.
        for channel in sorted(links, key=lambda c: state.get(c, {}).get("tried", "")):
            if time.monotonic() - saved > SAVE_SECONDS:  # the file grows to 100 MB and more
                save()
                saved = time.monotonic()
            before = state.get(channel, {})
            state[channel] = before | {"tried": cfg.now_iso()}
            try:
                videos, after = scanner.videos(channel, before, pages)
                fresh = [v for v in videos if _link(v["id"]) not in known and v["id"] not in matches]
                hits = [v["id"] for v in fresh if scanner.finder.signals(v["title"], v["description"])]
                good, why = scanner.judge(hits, channel)
            except _QuotaReached:
                state[channel] = before
                raise
            except FetchError as exc:
                skipped[f"channel not readable ({exc})"] += 1
                if isinstance(exc, _Refused):  # a stale page mark would fail again
                    state[channel] = {"tried": cfg.now_iso()}
                continue
            shops = len(videos) - len(fresh) + len(hits)  # those that we have already point to one too
            if len(videos) >= NOT_FOOD and shops * 100 < len(videos):
                after.pop("backlog", None)  # television news, music: the older videos are not worth the quota
            matches |= {vid: _entry(scanner.finder, base, links[channel]) for vid, base in good.items()}
            skipped += why
            out["channels"] += 1
            out["videosRead"] += len(videos)
            out["withSignal"] += len(hits)
            state[channel] = after | {"tried": cfg.now_iso()}
    except _QuotaReached:
        out["status"], out["stopped"] = "partial", "the daily quota cap is reached. The next run goes on from here"
    except SourceBlocked as exc:
        out["status"], out["stopped"] = "partial", str(exc)
    save()
    return out | {
        "inFile": _in_file(matches), "skipped": dict(skipped),
        "unitsUsed": scanner.units, "gsi": gsi.error or "ok", "file": str(_matches_path(cfg)),
    }  # fmt: skip


def _channel_links(cfg: Config) -> list[str]:
    """Channels from the list, from Shorts already on the map, and from found Shorts that state an address."""
    links: list[str] = []
    listed = cfg.inputs_dir / "youtube_channels.json"
    if listed.exists():
        links += _read(listed, lambda b: [f"https://www.youtube.com/channel/{c['id']}" for c in b["channels"]])
    for path in json_files(cfg.seeds_dir):
        links += _read(path, lambda b: [p["creator"].get("url") for p in b["posts"] if p["platform"] == "youtube"])
    found = cfg.work_dir / "shorts.json"
    if found.exists():
        links += _read(found, lambda b: [v.get("channelUrl") for v in b.values() if v.get("hasAddress")])
    return list(dict.fromkeys(creator_url(link) for link in links if link))


def _search(db: sqlite3.Connection, cfg: Config, http: Http, state: dict, count: int, save) -> tuple[int, str | None]:
    """Searches that find new channels: every area with every word in turn, going on where the last run stopped.

    Returns how many were made, and why it stopped early.
    """
    areas = json.loads((Path(__file__).parent / "areas.json").read_text(encoding="utf-8"))
    queries = [f"{a['ja']} {word}" for word in QUERY_WORDS for a in areas]
    for done in range(count):
        at = state.get("search", {}).get("next", 0) % len(queries)
        try:
            find_shorts(db, cfg, http, queries[at])
        except (FetchError, SourceBlocked) as exc:
            return done, str(exc)
        state["search"] = {"next": (at + 1) % len(queries)}
        save()
    return count, None


def _by_fame(finder: Finder, matches: dict[str, dict]) -> list[tuple[str, str]]:
    """(ref, search text) of the listed shops. Those that the most channels show come first: they lead to the most
    channels that we do not know yet."""
    creators = {p.ref: set(p.creators) for p in finder.known}
    for m in matches.values():
        for p in m["places"] if m["status"] == "linked" else []:
            creators[p["ref"]].add(f"https://www.youtube.com/channel/{m['channel']}")
    out = []
    for place in sorted(finder.known, key=lambda p: (-len(creators[p.ref]), p.ref)):
        town = next((m[0] for a in place.addresses.values() if (m := _WARD.search(a))), "")
        # In a YouTube search | means "or", and -word leaves the word out: POTERI BAKERY -TOKYO-
        text = re.sub(r"\||(?<!\S)-+", " ", f"{place.names[0]} {place.branch or town}")
        out.append((place.ref, " ".join(text.split())))
    return out


def _search_names(
    db: sqlite3.Connection, cfg: Config, http: Http, state: dict, shops: list[tuple[str, str]], count: int, save
) -> tuple[int, str | None]:
    """Searches for listed shops: whoever shows one of them probably shows others that we do not have.

    Shops that were never searched for come first, then the one that waited longest.
    """
    searched, count = state.setdefault("names", {}), max(count, 0)
    for done, (ref, text) in enumerate(sorted(shops, key=lambda s: searched.get(s[0], ""))[:count]):
        try:
            find_shorts(db, cfg, http, text)
        except (FetchError, SourceBlocked) as exc:
            return done, str(exc)
        searched[ref] = cfg.now_iso()
        save()
    return min(count, len(shops)), None


class _Limited:
    """Stops asking after `left` requests. Gsi then reports the address as unavailable, and it waits."""

    def __init__(self, http: Http, left: int):
        self.http, self.left = http, left

    def get(self, url: str, **kwargs):
        if self.left <= 0:
            raise FetchError("the limit of address lookups for one run is reached")
        self.left -= 1
        return self.http.get(url, **kwargs)


# ---------------------------------------------------------------- the seed file


def link_shorts(cfg: Config, include_new: bool = False, include_labelled: bool = False) -> dict:
    """Write the certain matches to pipeline/seeds/youtube_channels.json. `umamap run` then checks them like any other.

    Titles and channel names stay out: YouTube allows us to keep them for 30 days only.
    """
    matches, path = purge(cfg), cfg.seeds_dir / SEEDS
    finder = Finder(cfg, load(cfg.osm_dir), Gsi(cfg.gsi_cache_path, None, cfg.now_iso))
    _judge_again(finder, matches)  # the list can have grown since the scan
    _save(_matches_path(cfg), matches)
    wanted = ["linked"] + (["new"] if include_new else []) + (["labelled"] if include_labelled else [])
    posts = _read(path, lambda b: b["posts"]) if path.exists() else []
    known, state = _known(cfg), _state(cfg)
    # What was written before and is gone now was deleted by a person, so it stays out.
    written = {_link(vid) for vid in state.get("written", [])}
    left_out, last_seen = _left_out(cfg), _last_seen(cfg, matches)
    since = (cfg.now() - timedelta(days=RECENT_DAYS)).date().isoformat()
    not_seen: set[tuple] = set()
    shops = _shops_by_address(c for f in json_files(cfg.seeds_dir) for c in _read(f, _candidates))
    # A shop's own video is not used, but it knows best that the shop has moved.
    unlisted = [
        m for m in matches.values() if m["status"] in ("new", "labelled") or m["reason"] in _ITS_OWN
    ]  # fmt: skip
    seen = _seen(cfg, unlisted)
    good, refused, deleted = [], [], 0
    for status in wanted:
        added = []
        for m in (m for m in matches.values() if m["status"] == status and m["url"] not in known):
            if m["url"] in written:
                deleted += 1
            elif problem := _is_left_out(m, left_out) or (
                _has_moved(finder, m, unlisted, seen) if status != "linked" else None
            ):
                refused.append(f"{m['url']}: {problem}")
            elif status != "linked" and (old := {k for k in _shops_in(m) if last_seen[k] < since}):
                not_seen |= old
            else:
                added.append({
                    "platform": "youtube", "url": m["url"], "creator": {"url": m["channelUrl"]},
                    "language": language_of(m["title"], m["description"], m.get("spoken")),
                    "publishedAt": m["publishedAt"], "checkedAt": m["foundAt"],
                    "candidates": [p["candidate"] for p in m["places"]],
                })  # fmt: skip
        # Two unknown shops at one address: neither goes in. But a labelled one does not keep a new one out.
        for key, names in _shops_by_address(c for post in added for c in post["candidates"]).items():
            shops[key] |= names
        for post in added:
            if problem := _problem(post, shops):
                refused.append(f"{post['url']}: {problem}")
            else:
                good.append(post)
    if good:
        _save(path, {"collection": "youtube-channels", "posts": posts + good})
        ids = {p["url"].rsplit("/", 1)[1] for p in good}
        _save(_state_path(cfg), state | {"written": sorted({*state.get("written", []), *ids})})
    status = Counter(m["status"] for m in matches.values() if m["url"] not in known)
    return {
        "status": "ok", "added": len(good), "refused": refused, "inSeedFile": len(posts) + len(good),
        "newPlacesNotAdded": sum(status[k] for k in {"new", "labelled"} - {*wanted}), "unclear": status["unclear"],
        "waiting": status["waiting"], "deletedByHand": deleted, "shopsNotSeenLately": len(not_seen), "file": str(path),
    }  # fmt: skip


def _problem(post: dict, shops: dict) -> str | None:
    """Why a match is not written. One bad entry would block the whole file, so each is tried first."""
    try:
        checked = SourceCollection.model_validate({"collection": "x", "posts": [post]}).posts[0]
        if problems := split_names(checked.candidates)[1]:
            return problems[0]
    except ValueError as exc:
        return str(exc).splitlines()[0]
    for c in post["candidates"]:
        # Two shops at one address both go to review, and one that was on the map would disappear from it.
        if not c.get("restaurantSlug") and any(len(shops[k]) > 1 for k in _shops_by_address([c])):
            return f"another shop has the address {c['address']}"
    return None


def _has_moved(finder: Finder, m: dict, unlisted: list[dict], seen: dict[tuple, tuple[str, str, str]]) -> str | None:
    """Our list or a newer Short gives the shop another address. Two shops of one name look the same, and are left out
    too, unless both were open at the same time. This does not depend on what this run writes, or the old address would
    go in the next time."""

    def same(c: dict, names: list[str], branch: str | None) -> bool:
        return (
            finder.names.similar([c["nameJa"]], names, c.get("branchJa"), branch)
            and branches_agree(c.get("branchJa"), branch) is not False
        )

    def with_address(match: dict) -> list[dict]:  # a listed shop can be found by its branch alone
        return [p["candidate"] for p in match["places"] if p["candidate"].get("address")]

    for c in with_address(m):
        key, here = parse_address(c["address"]).key, (c["address"], [c["nameJa"]], c.get("branchJa"))
        for p in finder.known:
            if p.addresses and key not in p.addresses and same(c, p.names, p.branch):
                for address in p.addresses.values():
                    only_one = p.candidate.get("singleBranch")
                    if only_one or not _two_shops(finder, seen, here, (address, p.names, p.branch)):
                        return f"{p.label} is listed with the address {address}"
        for other in unlisted:
            if (other["publishedAt"], other["url"]) <= (m["publishedAt"], m["url"]):
                continue
            for o in with_address(other):
                there = o["address"], [o["nameJa"]], o.get("branchJa")
                if (
                    parse_address(o["address"]).key != key
                    and same(c, there[1], there[2])
                    and not _two_shops(finder, seen, here, there)
                ):
                    return f"a newer Short gives {c['nameJa']} the address {o['address']}"
    return None


def _two_shops(finder: Finder, seen: dict, *shops: tuple[str, list[str], str | None]) -> bool:
    """Whether the first (address, names, branch) can go on the map beside the other one.

    Each was still in use after the other had turned up. A shop that moves does not do that. One channel can show an old
    visit months later, so for the first one two channels must say so. One branch has one address: a second one would
    send the listed place to review."""
    spans, spots, branches = [], [], []
    for text, names, branch in shops:
        address = parse_address(text)
        days = [seen[address.key, k] for k in map(name_key, names) if (address.key, k) in seen]
        where = finder.gsi.locate(address)
        if not days or where.level not in ("building", "block"):
            return False
        firsts, lasts, sure = zip(*days, strict=True)
        spans.append((min(firsts), max(lasts), max(sure)))
        spots.append((where.lat, where.lng))
        branches.append(branch or finder.names.own_branch(names)[0])
    if branches_agree(*branches) or distance_m(*spots[0], *spots[1]) < TWO_SHOPS_M:
        return False
    (first, _, sure), (other_first, other_last, _) = spans
    return _days_between(other_first, sure) >= TWO_SHOPS_DAYS and _days_between(first, other_last) >= TWO_SHOPS_DAYS


def _days_between(start: str, end: str) -> int:
    return (date.fromisoformat(end) - date.fromisoformat(start)).days if end else -1


def _seen(cfg: Config, unlisted: list[dict]) -> dict[tuple[str, str], tuple[str, str, str]]:
    """(address, name) -> the first and the last day on which a video shows the shop there, and the last day that a
    second channel or a search for a closure confirms (empty without either)."""
    days: dict[tuple[str, str], dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    searched, search = _searched(cfg), {}
    posts = [p for f in json_files(cfg.seeds_dir) for p in _read(f, lambda b: b["posts"])]
    shown = [
        (p.get("publishedAt"), str(p["creator"].get("url") or p["creator"]), p.get("candidates", [])) for p in posts
    ]
    shown += [(m["publishedAt"], m["channelUrl"], [p["candidate"] for p in m["places"]]) for m in unlisted]
    for day, channel, candidates in shown:
        for c in candidates:
            if day and c.get("address") and c.get("nameJa") and (address := parse_address(c["address"])):
                key = address.key, name_key(c["nameJa"])
                days[key][channel].append(day[:10])
                with_branch = key[0], key[1] + name_key(c.get("branchJa") or "")
                search[key] = max(search.get(key, ""), searched.get(key, ""), searched.get(with_branch, ""))
    out = {}
    for key, channels in days.items():
        newest = [*sorted(map(max, channels.values()), reverse=True), ""]
        out[key] = min(map(min, channels.values())), max(newest[0], search[key]), max(newest[1], search[key])
    return out


def _searched(cfg: Config) -> dict[tuple[str, str], str]:
    """(address, name) -> the day of the search in still_open.json that found no closure."""
    path = cfg.pipeline_dir / STILL_OPEN
    if not path.exists():
        return {}
    return _read(path, lambda body: {
        (parse_address(x["address"]).key, name_key(x["name"])): date.fromisoformat(x["checkedAt"]).isoformat()
        for x in body
    })  # fmt: skip


def _shops_in(m: dict) -> list[tuple[str | None, str, str]]:
    """(address, name, branch) of the shops in a match that are not listed yet."""
    found = [p["candidate"] for p in m["places"] if not p["known"]]
    return [(
        parse_address(c["address"]).key if c.get("address") else None,
        name_key(c["nameJa"]), name_key(c.get("branchJa") or ""),
    ) for c in found]  # fmt: skip


_MONTH = r"(20\d\d)年\s*(1[0-2]|0?[1-9])月"
_VISITED = (  # 2023年7月当時 / 2023年7月に新橋本店で撮影 / 訪問日：2025.10.24 / a title that ends with 2024年02月
    re.compile(
        _MONTH + r"(?:(?!オープン|開店|開業|創業|移転|リニューアル|時点|現在|open)[^。！!\n〜~年]){0,12}?"
        r"(?:当時|撮影|訪問|来店)",
        re.IGNORECASE,
    ),
    re.compile(r"(?:撮影|訪問|来店)[^\d\n]{0,4}(20\d\d)\s*[年./-]\s*(1[0-2]|0?[1-9])(?!\d)"),
)
_TITLE_MONTH = re.compile(_MONTH + r"\s*$")
_AS_OF = re.compile(_MONTH + r"\s*(?:\d{1,2}日)?\s*(?:時点|現在(?!の(?:場所|地|店)))")


def _shown_on(m: dict) -> str:
    """The day that a Short shows: its date, or the start of the month in which it says that it was filmed. Some
    channels put old videos online again, and a shop can have closed in between. 「2026年6月時点で127店」 says less than
    a visit, so it counts only alone."""
    title, text = nfkc(m["title"]), nfkc(m["description"])
    said = [day for pattern in _VISITED for day in pattern.findall(f"{title}\n{text}")] + _TITLE_MONTH.findall(title)
    said = said or _AS_OF.findall(f"{title}\n{text}")
    filmed = max((f"{year}-{int(month):02}-01" for year, month in said), default="9999")
    return min(m["publishedAt"][:10], filmed)


def _last_seen(cfg: Config, matches: dict) -> dict[tuple, str]:
    """Shop -> the day of its newest Short, or of the search in still_open.json that found no closure."""
    searched = _searched(cfg)
    out: dict[tuple, str] = {}
    for m in matches.values():
        if m["status"] in ("new", "labelled"):
            for at, name, branch in _shops_in(m):
                days = _shown_on(m), searched.get((at, name), ""), searched.get((at, name + branch), "")
                out[at, name, branch] = max(out.get((at, name, branch), ""), *days)
    return out


def _left_out(cfg: Config) -> list[tuple[str, str, str]]:
    """(name, address, reason) of the shops in left_out.json."""
    path = cfg.pipeline_dir / LEFT_OUT
    if not path.exists():
        return []
    return _read(path, lambda body: [(name_key(x["name"]), parse_address(x["address"]).key, x["reason"]) for x in body])


def _shop_channels(cfg: Config) -> set[str]:
    path = cfg.pipeline_dir / SHOP_CHANNELS

    def ids(body: list[dict]) -> set[str]:
        found = {x["channel"] for x in body}
        if wrong := [c for c in found if not re.fullmatch(r"UC[\w-]{22}", c)]:
            raise ValueError(f"not a channel id: {wrong[0]}")
        return found

    return _read(path, ids) if path.exists() else set()


def _is_left_out(m: dict, left_out: list[tuple[str, str, str]]) -> str | None:
    for c in (p["candidate"] for p in m["places"]):
        name, address = name_key(c["nameJa"]), parse_address(c["address"]) if c.get("address") else None
        for closed, key, reason in left_out:
            if address and address.key == key and (name in closed or closed in name):
                return f"left out: {reason}"
    return None


def _shops_by_address(candidates: Iterable[dict]) -> dict[str, set[tuple[str, str]]]:
    """Address -> the name and branch of every shop that is said to be there."""
    out: dict[str, set[tuple[str, str]]] = defaultdict(set)
    for c in candidates:
        address = parse_address(c["address"]) if c.get("address") else None
        if address and c.get("nameJa"):
            out[address.key].add((name_key(c["nameJa"]), branch_key(c.get("branchJa"))))
    return out
