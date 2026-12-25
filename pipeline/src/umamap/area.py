"""Every OpenStreetMap food place around one station: web/public/data/areas/<id>.json.

This list is separate from the reviewed dataset. Its places come from one source and nobody checked them, so
the command never writes umamap.json or the database. Videos come only from data/inputs/area_videos.json.
"""

from __future__ import annotations

import gzip
import json
import re
from datetime import timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import parse_qs, urlencode, urlsplit

from pydantic import Field, ValidationError

from .config import Config
from .export import ExportRefused, _atomic_write, read_current
from .gsi import Gsi
from .http import FetchError, Http, SourceBlocked
from .models import Category, Model, Text, Url
from .normalize import NameMatcher, branches_agree, branches_overlap, name_key, nfkc, parse_address
from .oembed import ENDPOINTS, EXPIRE_AFTER_DAYS, REFRESH_AFTER_DAYS, Asker, Unavailable
from .osm import Osm, Poi, load, web_url
from .reels import reel_link, reel_platform, why_not_reel
from .store import post_key

AREAS_PATH = Path(__file__).parent / "areas.json"
RADIUS_M = 800
VIDEO_RADIUS_M = 80
Kind = Literal["restaurant", "cafe", "fast_food", "pub", "bar", "ice_cream", "food_court"]
KINDS = frozenset(Kind.__args__)

# Only values that mean one of our categories. `barbecue` is not one: it is also used for yakitori and lamb.
CUISINES: dict[str, Category] = {
    value: category
    for category, values in {
        "ramen": "ramen ラーメン", "sushi": "sushi すし 寿司 鮨", "yakiniku": "yakiniku 焼肉", "wagyu": "wagyu 和牛",
        "tonkatsu": "tonkatsu とんかつ", "gyukatsu": "gyukatsu 牛かつ", "curry": "curry curry_rice カレー",
        "udon": "udon うどん", "soba": "soba そば 蕎麦", "tempura": "tempura 天ぷら てんぷら 天麩羅",
        "unagi": "unagi うなぎ 鰻", "yakitori": "yakitori 焼き鳥 焼鳥", "izakaya": "izakaya 居酒屋",
        "kaisendon": "kaisendon 海鮮丼", "gyoza": "gyoza 餃子", "matcha": "matcha 抹茶",
        "chinese": "chinese sichuan cantonese shanghai dim_sum 中華 中華料理 中国料理 四川料理 広東料理",
        "italian": "italian pizza pasta イタリア料理 イタリアン ピザ パスタ",
        "western": "western french burger steak steak_house american german spanish european 洋食 フランス料理 "
                   "フレンチ ハンバーガー ステーキ",
        "dessert": "dessert cake donut ice_cream crepe", "cafe": "cafe coffee_shop", "bakery": "bakery",
    }.items()
    for value in values.split()
}  # fmt: skip
_WIDE = frozenset({"chinese", "italian", "western"})  # a more exact kind beside them says more
# Mappers often write a closure in free text instead of using the tags for it.
_FREE_TEXT = ("name", "name:ja", "description", "description:ja", "description:en", "wheelchair:description",
              "note", "note:ja", "fixme")  # fmt: skip
_GONE = re.compile(
    r"閉店|閉業|廃業|休業|営業[をは]?終了|(?:permanently|temporarily) closed|closed (?:permanently|temporarily)"
    r"|business is (?:now )?closed(?! on\b)",
    re.IGNORECASE,
)
# Daily closing times and regular days off use the same words. They are removed before looking for a closure.
_END = r"(?:閉店|営業[をは]?終了)"
_ROUTINE = re.compile(
    rf"{_END}(?:時間|時刻|前|後|間際|まで|の?\d+分|は\D{{0,3}}\d{{1,2}}[時:])|次第[、,\s]*{_END}"
    rf"|(?:\d時|\d分|\d:\d\d)\s*(?:頃|ごろ)?[にで]?{_END}|休業日|臨時休業(?:あり|有|の場合)"
    r"|(?:曜日?|平日|土日|祝日?|年末年始|お?盆|正月|[夏冬][季期])[はもにの]?(?:臨時)?休業"
)
# With a date in front it is the end of the shop: 2026年10月閉店後, 2026-10-01 12:30 閉店. Not 2026年10月から22時閉店.
_DAY = r"(?:\d{1,2}日|末|[初上中下]旬)"
_ENDED_ON = re.compile(
    rf"(?:(?:\d{{4}}|令和\s*\d{{1,2}})年(?:\s*\d{{1,2}}月(?:\s*{_DAY})?)?|\d{{4}}[-/.]\d{{1,2}}(?:[-/.]\d{{1,2}})?)"
    rf"[\s、,]*(?:に|で|付で?|をもって)?\s*(?:\d{{1,2}}[:時]\d{{0,2}}分?)?\s*(?:に|で)?{_END}"
    rf"|\d{{1,2}}月\s*{_DAY}\s*(?:に|で|付で?|をもって)?{_END}"  # without a year, 12月31日18時閉店 is only that day
)

# Places that OSM calls a cafe or pub although people do not go there to eat or drink.
_DATING = re.compile(r"出[会逢]い(?:カフェ|喫茶)")
_NET_CAFE = re.compile(
    r"(?:インター|(?<![ァ-ヶー]))ネット(?:コミック)?(?:カフェ|喫茶|ルーム)|サイバーカフェ"
    r"|(?:まんが|マンガ|漫画|コミック)(?:カフェ|喫茶)|\b(?:internet|net|cyber|manga|comic) ?cafe\b",
    re.IGNORECASE,
)
_KARAOKE = re.compile(r"カラオケ|からおけ|karaoke", re.IGNORECASE)
# A cafe called まんがランド is a manga cafe. まんがん堂, 漫画家の隠れ家 and まんがと珈琲 are not.
_MANGA_NAME = re.compile(r"^(?:まんが(?:の|(?![ぁ-んー]))|マンガ(?![ァ-ヶー])|漫画(?!家))")
_NOT_FOOD_TEXT = re.compile(
    rf"^(?:{_DATING.pattern}|{_NET_CAFE.pattern}|カラオケ(?:店|の店|ボックス)|karaoke box)\s*(?:$|[。.、,/(・\n])",
    re.IGNORECASE,
)
# Looked for in the rest of the name, so the カフェ of ネットカフェ and the バー of サイバー do not count.
_SERVES = re.compile(
    r"ダイニング|レストラン|食堂|居酒屋|酒場|スナック|ラウンジ|キッチン|料理|喫茶|カフェ|珈琲|パブ|(?<!シル)バー(?![ァ-ヶー])"
    r"|\b(?:dining|restaurant|snack|lounge|kitchen|cafe|coffee|pub|bar)\b",
    re.IGNORECASE,
)


# ---------------------------------------------------------------- the published file


class Video(Model):
    platform: Literal["tiktok", "youtube", "instagram", "facebook"]
    url: Url
    title: str | None
    creator: str | None
    creator_url: Url | None
    checked_at: str


class Place(Model):
    id: str = Field(pattern=r"^osm-[nwr]\d+$")
    name_ja: str
    name_zh: str | None
    name_en: str | None
    branch_ja: str | None
    kind: Kind
    category: Category | None
    lat: float
    lng: float
    distance_m: int = Field(alias="distanceM")
    address: str | None
    opening_hours: str | None
    website: Url | None
    instagram: Url | None
    facebook: Url | None
    branch_id: str | None
    videos: list[Video]


# ---------------------------------------------------------------- the reviewed input


class _InputPlace(Model):
    name: Text
    address: Text


class _InputVideo(Model):
    url: Url
    places: list[_InputPlace] = Field(min_length=1)
    # When a person last opened the link. Used only if it cannot be checked automatically: Instagram and
    # Facebook need a key, and TikTok sometimes gives an answer that would be the same for an invented video.
    checked_at: str | None = Field(default=None, pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")


class _Input(Model):
    area: str
    videos: list[_InputVideo]


def _read_videos(cfg: Config, area_id: str) -> list[_InputVideo] | None:
    """None when there is no list for this area. An empty list is a decision to have no videos."""
    path = cfg.inputs_dir / "area_videos.json"
    if not path.exists():
        return None
    try:
        content = _Input.model_validate_json(path.read_text(encoding="utf-8"))
    except ValidationError as exc:
        raise ExportRefused(f"{path.name}: {exc}") from exc
    return content.videos if content.area == area_id else None


# ---------------------------------------------------------------- values from OSM tags


def is_closed(poi: Poi, today: str) -> bool:
    tags = poi.tags
    if any(tags.get(k, "no") != "no" for k in ("disused", "abandoned", "closed")) or tags.get("shop") == "vacant":
        return True
    if any(_is_former_self(poi, k) for k in ("disused", "abandoned", "closed")):
        return True
    if tags.get("opening_hours", "").strip().lower() in ("closed", "off") or tags.get("operational_status") == "closed":
        return True
    ended = tags.get("end_date", "")
    if re.match(r"\d{4}", ended) and ended <= today[: len(ended)]:
        return True
    # A note with a question mark counts too: such a place is not certain enough to list.
    texts = [nfkc(tags[k]) for k in _FREE_TEXT if k in tags]
    return any(_ENDED_ON.search(t) or _GONE.search(_ROUTINE.sub(" ", t)) for t in texts)


def _is_former_self(poi: Poi, prefix: str) -> bool:
    """Whether disused:amenity=* is about this shop. It often keeps the previous one: a bank, or another name."""
    value = poi.tags.get(f"{prefix}:amenity")
    if value is None:
        return False
    old_names = [v for k, v in poi.tags.items() if k == f"{prefix}:name" or k.startswith(f"{prefix}:name:")]
    if old_names:
        return bool({name_key(n) for n in old_names} & {name_key(n) for n in poi.names})
    return value in ("yes", poi.tags.get("amenity"))


def is_not_for_eating(poi: Poi) -> bool:
    """Dating, manga and internet cafes and plain karaoke shops. Not if it clearly serves food or drink."""
    tags = poi.tags
    names = [nfkc(tags[k]) for k in ("name", "name:ja", "name:en") if k in tags]
    texts = [nfkc(tags[k]).strip() for k in ("description", "description:ja", "description:en") if k in tags]
    if any(_DATING.search(n) for n in names) or any(_DATING.match(t) for t in texts):
        return True
    if tags.get("cuisine") or tags["amenity"] not in ("cafe", "pub", "bar"):
        return False
    words = [_NET_CAFE, _KARAOKE] + [_MANGA_NAME] * (tags["amenity"] == "cafe")
    if not any(w.search(n) for w in words for n in names) and not any(_NOT_FOOD_TEXT.match(t) for t in texts):
        return False
    rest = " ".join(names)
    for w in (_NET_CAFE, _KARAOKE):
        rest = w.sub(" ", rest)
    return not _SERVES.search(rest)


def category_of(tags: dict) -> Category | None:
    values = [
        v.strip().lower().replace(" ", "_")
        for key in ("cuisine", "cuisine:ja")
        for v in re.split(r"[;,、]", tags.get(key, ""))
        if v.strip()
    ]
    found = {CUISINES[v] for v in values if v in CUISINES}
    if found - _WIDE - {"cafe"}:
        found -= _WIDE  # ramen;chinese is a ramen shop
    elif found & _WIDE and tags.get("amenity") != "cafe":
        found.discard("cafe")  # an Italian restaurant that serves coffee. A cafe that serves pasta stays a cafe
    if len(found) != 1 or (found == {"cafe"} and len(values) > 1):
        return None
    return found.pop()


def without_codes(url: str) -> str:
    """The link without tracking codes. Only Facebook needs a part of the query to find the page or video."""
    parts = urlsplit(url)
    keep = ("v", "story_fbid", "id", "fbid") if (parts.hostname or "").endswith("facebook.com") else ()
    query = parse_qs(parts.query)
    return parts._replace(query=urlencode([(k, query[k][0]) for k in keep if k in query]), fragment="").geturl()


def _social(tags: dict, site: str, handle: str) -> str | None:
    for key in (f"contact:{site}", site):
        value = tags.get(key, "").strip()
        if url := web_url(value, f"{site}.com"):
            return without_codes(url)
        name = value.removeprefix("@")
        if re.fullmatch(handle, name) and not name.lower().endswith(f"{site}.com"):
            return f"https://www.{site}.com/{name}/"
    return None


def address_of(tags: dict) -> str | None:
    """The address as far as the tags give it. None when they do not name both a town and a block."""

    def part(key: str) -> str:
        return nfkc(tags.get(f"addr:{key}", "")).strip()

    quarter, hood, block, house = part("quarter"), part("neighbourhood"), part("block_number"), part("housenumber")
    town = hood if hood.startswith(quarter) else quarter + hood  # 上野 + 七丁目, or 上野七丁目 in one tag
    number = r"\d+(?:-\d+)*"
    if not town and re.fullmatch(rf"[^\d\s-][^\d\s]*{number}", house):
        line = house  # the whole address in one tag: 上野6-13-2
    elif not town or re.match(r"[\d一二三四五六七八九十]+(?:丁目|-|$)", town):
        return None
    elif re.fullmatch(number, block):
        line = town + block + (f"-{house}" if re.fullmatch(number, house) else "")
    elif re.fullmatch(r"\d+-\d+(?:-\d+)*", house):
        line = town + house
    else:
        return None
    city, ward = part("city"), part("suburb") if part("suburb").endswith("区") else ""
    if not city.endswith("区"):
        city += ward  # 横浜市 + 中区
    return f"{part('province')}{city}{line} {part('housename')}".strip()


def _place(poi: Poi, distance: float, branch_id: str | None) -> dict:
    tags = poi.tags
    # Plain name:zh is often Simplified or mixed, so only tags that say Traditional count.
    chinese = next((tags[k] for k in ("name:zh-Hant", "name:zh-TW", "name:zh-HK") if tags.get(k)), None)
    return {
        "id": place_id(poi), "nameJa": tags["name"], "nameZh": chinese, "nameEn": tags.get("name:en") or None,
        "branchJa": poi.branch or None, "kind": tags["amenity"], "category": category_of(tags),
        "lat": poi.lat, "lng": poi.lng, "distanceM": round(distance), "address": address_of(tags),
        "openingHours": tags.get("opening_hours") or None,
        "website": web_url(tags.get("website")) or web_url(tags.get("contact:website")),
        "instagram": _social(tags, "instagram", r"(?!\.)(?!.*\.\.)[A-Za-z0-9._]{1,30}(?<!\.)"),
        "facebook": _social(tags, "facebook", r"(?!\.)[A-Za-z0-9.]{5,50}(?<!\.)"),
        "branchId": branch_id, "videos": [],
    }  # fmt: skip


def place_id(poi: Poi) -> str:
    return f"osm-{poi.type[0]}{poi.id}"


def _branch_id(poi: Poi, branches: list[dict], names: NameMatcher) -> str | None:
    """The published branch that the pipeline confirmed at this OSM place.

    The name must still be similar, because a mapper can give the same entry to the next shop.
    """
    here = [b for b in branches if b["verification"]["osmUrl"] == poi.url]
    if len(here) != 1:
        return None
    ours = [n for n in (here[0]["nameJa"], here[0]["nameZh"]) if n]
    return here[0]["id"] if names.similar(ours, poi.names, here[0]["branchJa"], poi.branch) else None


# ---------------------------------------------------------------- videos


class LinkChecker:
    """Title and creator from oEmbed. Answers are kept, so a run repeats a check only when it gets old."""

    def __init__(self, cfg: Config, http: Http):
        self.cfg, self.asker = cfg, Asker(http)
        self.path = cfg.work_dir / "area_links.json"
        self.unconfirmed: list[str] = []  # Shorts that are used although YouTube never answered about them
        self.known: dict[str, dict] = json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else {}

    def check(self, video: _InputVideo) -> tuple[dict | None, str]:
        """The published form of the link, or None and the reason. Only reels are published."""
        platform, url = reel_platform(video.url), reel_link(video.url)
        if platform is None:
            return None, why_not_reel(video.url)
        if platform not in ENDPOINTS:
            if not video.checked_at:
                return None, f"{platform} links cannot be checked automatically: add checkedAt after opening it"
            return self._entry(platform, url, {"checkedAt": video.checked_at}), ""
        meta = self.known.get(url)
        if not meta or meta["checkedAt"] < self._days_ago(REFRESH_AFTER_DAYS):
            try:
                answer = self.asker.ask(platform, url)
            except Unavailable as exc:
                self.known.pop(url, None)
                self._save()
                return None, f"unavailable: {exc}"
            except (FetchError, SourceBlocked) as exc:
                landscape = meta is not None and meta.get("portrait") is False  # still true when it gets old
                if not landscape and (not meta or meta["checkedAt"] < self._days_ago(EXPIRE_AFTER_DAYS)):
                    if platform == "youtube" and meta:  # it was confirmed: only its title and creator expire
                        meta = {"checkedAt": meta["checkedAt"]}
                    elif not video.checked_at:
                        return None, f"could not be checked: {exc}"
                    else:
                        if platform == "youtube":
                            self.unconfirmed.append(url)
                        meta = {"checkedAt": video.checked_at}
            else:
                meta = self.known[url] = {
                    "title": answer["title"].strip(), "creator": answer["author"].strip(),
                    "creatorUrl": web_url(answer["author_url"]), "checkedAt": self.cfg.now_iso(),
                    "portrait": answer["portrait"],
                }  # fmt: skip
                self._save()
        if meta.get("portrait") is False:
            return None, "a landscape video, not a reel"
        return self._entry(platform, url, meta), ""

    @staticmethod
    def _entry(platform: str, url: str, meta: dict) -> dict:
        return {"platform": platform, "url": url,
                "title": meta.get("title"), "creator": meta.get("creator"), "creatorUrl": meta.get("creatorUrl"),
                "checkedAt": meta["checkedAt"]}  # fmt: skip

    def _days_ago(self, days: int) -> str:
        return (self.cfg.now() - timedelta(days=days)).isoformat().replace("+00:00", "Z")

    def _save(self) -> None:
        _atomic_write(self.path, json.dumps(self.known, ensure_ascii=False, indent=1, sort_keys=True))


class PlaceFinder:
    """Finds the one place that a video shows. Any doubt means no place."""

    def __init__(self, osm: Osm, gsi: Gsi):
        self.osm, self.gsi = osm, gsi
        self.names = NameMatcher({s.name_ja.split("〈")[0] for s in osm.stations})
        self.today = osm.timestamp[:10]

    def find(self, name: str, address: str) -> tuple[Poi | None, str]:
        parsed = parse_address(address) or parse_address(f"東京都{address}")
        if parsed is None:
            return None, "the address is not readable"
        if parsed.prefecture == "東京都" and re.search(r"市.*区$", parsed.municipality):
            return None, "the address needs its prefecture"  # no city in Tokyo has wards
        where = self.gsi.locate(parsed)
        if where.level != "building":
            why = self.gsi.error if where.level == "unavailable" else where.level
            return None, f"the address was not located to the building (GSI: {why})"
        branch, clear = self.names.own_branch([name])
        if not clear:
            return None, "the name does not show which branch it is"
        fits, maybe, others = [], [], []
        for poi, distance in self.osm.near(where.lat, where.lng, VIDEO_RADIUS_M):
            if poi.tags.get("amenity") not in KINDS or is_closed(poi, self.today):
                continue
            theirs = poi.tags["name"]
            other, other_clear = (poi.branch, True) if poi.branch else self.names.own_branch([theirs])
            similar = self.names.similar([name], poi.names, branch, other)
            a, b = self.names.core(name, branch), self.names.core(theirs, other)
            related = min(len(a), len(b)) >= 2 and (a in b or b in a)
            if not similar and not related:
                continue
            shown = f"{' '.join(x for x in (theirs, poi.branch) if x)} ({poi.ref}, {round(distance)} m)"
            elsewhere = poi.address_verdict(parsed) in ("conflict", "block_differs")
            differs = branches_agree(branch, other) is False
            # 上野店 and 上野駅前店 may be one branch written in two ways: not ruled out, but not certain either.
            if elsewhere or (differs and not branches_overlap(branch, other)):
                others.append(shown)
            elif similar and other_clear and not differs:
                fits.append((poi, shown))
            else:
                maybe.append(shown)
        listed = ", ".join([s for _, s in fits] + maybe)
        if len(fits) == 1 and not maybe:
            return fits[0][0], ""
        if fits:
            return None, f"several places could be meant: {listed}"
        if maybe:
            return None, f"only a similar name is near: {listed}"
        if others:
            return None, f"only another branch or address is near: {', '.join(others)}"
        return None, f"no place with this name within {VIDEO_RADIUS_M} m of the address"


# ---------------------------------------------------------------- the command


def _attached(path: Path) -> dict[tuple[str, str], str] | None:
    """(place, video) -> link in the current file. None when there is no usable file."""
    try:
        places = json.loads(path.read_text(encoding="utf-8"))["places"]
        return {(p["id"], post_key(v["url"])): v["url"] for p in places for v in p["videos"]}
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        return None


def run_area(cfg: Config, http: Http, area_id: str, force: bool = False) -> dict:
    """Writes the area file and returns the counts and everything that was not used.

    A usable file is not replaced by a poorer one because something was missing, unless `force` is given.
    """
    spec = next((a for a in json.loads(AREAS_PATH.read_text(encoding="utf-8")) if a["id"] == area_id), None)
    osm = load(cfg.osm_dir)
    station = spec and next((s for s in osm.stations if s.name_ja == spec["station"]), None)
    if not station:
        raise ExportRefused(f"unknown area: {area_id}")
    videos = _read_videos(cfg, area_id)
    path = cfg.public_dir / "areas" / f"{area_id}.json"
    before, dataset = _attached(path), read_current(cfg)
    if dataset is None and before is not None and not force:
        raise ExportRefused(
            f"{cfg.dataset_path.name} is missing or unreadable, so every branchId would be lost. "
            f"The current {path.name} is kept. Run `umamap run` first, or use --force"
        )
    if videos is None and before and not force:
        raise ExportRefused(
            f"area_videos.json is missing or is not for {area_id}, so {len(before)} attached videos would be lost. "
            f"The current {path.name} is kept. Restore the file, or use --force"
        )
    videos = videos or []

    near = osm.near(station.lat, station.lng, RADIUS_M)
    food = [(p, d) for p, d in near if p.tags.get("amenity") in KINDS]
    open_places = [(p, d) for p, d in food if not is_closed(p, osm.timestamp[:10])]
    for_eating = [(p, d) for p, d in open_places if not is_not_for_eating(p)]
    kept = [(p, d) for p, d in for_eating if p.tags["amenity"] != "bar" or p.tags.get("cuisine")]
    if not kept:
        raise ExportRefused(f"no food places around {spec['station']}")
    gsi = Gsi(cfg.gsi_cache_path, http, cfg.now_iso)
    checker, finder = LinkChecker(cfg, http), PlaceFinder(osm, gsi)
    branches = (dataset or {}).get("branches", [])
    places = {place_id(p): _place(p, d, _branch_id(p, branches, finder.names)) for p, d in kept}

    dropped, unmatched, matched = [], [], []
    usable: dict[str, dict] = {}  # video -> its published link
    attached: set[tuple[str, str]] = set()
    for video in videos:
        link, why = checker.check(video)
        if link is None:
            dropped.append({"url": video.url, "why": why})
            key = ""
        else:
            key, given = post_key(link["url"]), link["url"]
            link = usable.setdefault(key, link)
            if link["url"] != given:
                dropped.append({"url": given, "why": f"the same TikTok video as {link['url']}, which is used"})
        for wanted in video.places:
            poi, why = finder.find(wanted.name, wanted.address)
            place = places.get(place_id(poi)) if poi else None
            if poi and not place:
                why = f"{poi.ref} is left out of this list"
            if not place:
                unmatched.append({"url": video.url, "name": wanted.name, "address": wanted.address, "why": why})
                continue
            matched.append({"url": video.url, "name": wanted.name, "place": place["id"], "nameJa": place["nameJa"]})
            if link and (place["id"], key) not in attached:
                attached.add((place["id"], key))
                place["videos"].append(link)

    lost = [
        f"{url} ({places[place]['nameJa']})"
        for (place, key), url in (before or {}).items()
        if place in places and key in usable and (place, key) not in attached
    ]
    if gsi.error and lost and not force:
        raise ExportRefused(
            f"GSI address search failed ({gsi.error}), and these videos would disappear: {', '.join(lost)}. "
            f"The current {path.name} is kept. Try again later, or use --force"
        )

    for place in places.values():
        Place.model_validate(place)
    data = {
        "schemaVersion": 1, "id": area_id,
        "names": {"zh-Hant": spec["zh"], "en": spec["en"], "ja": spec["ja"]},
        "center": {"lat": station.lat, "lng": station.lng}, "radiusM": RADIUS_M,
        "generatedAt": cfg.now_iso(), "sourceDate": osm.timestamp, "places": list(places.values()),
    }  # fmt: skip
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n"
    _atomic_write(path, text)
    return {
        "file": str(path),
        "bytes": len(text.encode()),
        "gzipBytes": len(gzip.compress(text.encode(), mtime=0)),
        "counts": {
            "within radius": len(near),
            "not a food place": len(near) - len(food),
            "closed or disused": len(food) - len(open_places),
            "not for eating": len(open_places) - len(for_eating),
            "bars without cuisine": len(for_eating) - len(kept),
            "places": len(kept),
        },
        "filled": {
            key: sum(p[key] is not None for p in places.values())
            for key in ("category", "address", "openingHours", "website", "instagram", "facebook", "branchId")
        },
        "videos": {
            "links": len(videos),
            "namedPlaces": sum(len(v.places) for v in videos),
            "matched": len(matched),
            "placesWithVideos": sum(bool(p["videos"]) for p in places.values()),
        },
        "matched": matched,
        "dropped": dropped,
        "unmatched": unmatched,
        "unconfirmedShorts": [u for u in checker.unconfirmed if any(key == u for _, key in attached)],
    }
