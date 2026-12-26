"""OpenStreetMap extracts: food places and stations. Data (c) OpenStreetMap contributors, ODbL."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .geo import distance_m
from .http import FetchError, Http
from .normalize import Address, name_key, parse_address, to_japanese

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
# All of Japan in rows of latitude: south, north, and from where to where there is land. Hand-drawn, so that South Korea
# and the islands that Russia holds stay out. Without a few far islands, such as Ogasawara and Daito.
ROWS = (
    (24.0, 25.0, 122.9, 125.5), (26.0, 27.0, 126.6, 128.4), (27.0, 28.0, 128.2, 129.1), (28.0, 29.0, 129.0, 130.1),
    (30.0, 31.0, 130.2, 131.2), (31.0, 32.0, 129.6, 131.6), (32.0, 33.0, 128.5, 133.1), (33.0, 34.0, 129.0, 136.5),
    (33.0, 34.0, 139.0, 139.9), (34.0, 34.75, 129.1, 129.6), (34.0, 35.0, 130.7, 140.1), (35.0, 36.0, 132.5, 141.0),
    (36.0, 37.0, 132.9, 133.5), (36.0, 37.0, 135.9, 140.9), (37.0, 38.0, 136.6, 137.5), (37.0, 38.0, 138.1, 141.1),
    (38.0, 39.0, 138.1, 141.7), (39.0, 40.0, 139.5, 142.1), (40.0, 41.0, 139.8, 142.0), (41.0, 42.0, 139.9, 143.4),
    (42.0, 43.0, 139.4, 145.0), (43.0, 43.45, 145.0, 145.9), (43.0, 44.0, 140.3, 145.35), (44.0, 45.0, 141.0, 145.35),
    (45.0, 45.6, 140.9, 142.2), (35.0, 35.25, 132.2, 132.5), (37.0, 37.3, 137.5, 138.1), (45.0, 45.3, 142.2, 142.6),
    (40.0, 40.1, 139.6, 139.8),
)  # fmt: skip
# The whole country in one question is more than the public server answers, and Tokyo and Osaka need smaller boxes.
DENSE = ((35.2, 36.0, 139.2, 140.2), (34.4, 35.1, 135.0, 135.9))
TILE_PAUSE_S = 10
TOKYO = (35.68, 139.77)
KEEP_TILES_S = 3 * 86_400  # a download that stopped goes on with what it has
FOOD_QUERY = """[out:json][timeout:180][bbox:{bbox}];
(
  nwr["amenity"~"^(restaurant|cafe|fast_food|pub|bar|ice_cream|food_court)$"]["name"];
  nwr["shop"~"^(bakery|confectionery|pastry|deli|tea|coffee|chocolate|seafood|butcher)$"]["name"];
);
out tags center;"""
STATION_QUERY = """[out:json][timeout:180];
area["ISO3166-1"="JP"]["admin_level"="2"]->.japan;
node["railway"="station"]["name"](area.japan);
out;"""
MAX_EXTRACT_BYTES = 100_000_000  # the food extract is the larger one
MIN_ELEMENTS = {"food.json": 120_000, "stations.json": 7_000}


def web_url(value: str | None, *hosts: str) -> str | None:
    """The value if it is one plain http(s) URL, on one of the hosts if any are given."""
    value = (value or "").strip()
    if not value.startswith(("https://", "http://")) or re.search(r"[\s\"'<>\\;]", value) or len(value) > 2000:
        return None
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        parts.port  # noqa: B018 - raises for a malformed port
    except ValueError:
        return None
    if "." not in host.strip(".") or "@" in parts.netloc:
        return None
    if hosts and not (any(host == h or host.endswith("." + h) for h in hosts) and parts.path.strip("/")):
        return None
    return value


@dataclass(frozen=True)
class Poi:
    type: str
    id: int
    lat: float
    lng: float
    tags: dict = field(hash=False, compare=False)

    @property
    def ref(self) -> str:
        return f"{self.type}/{self.id}"

    @property
    def url(self) -> str:
        return f"https://www.openstreetmap.org/{self.ref}"

    @property
    def names(self) -> list[str]:
        keys = ("name", "name:ja", "name:en", "official_name", "alt_name")
        return list(dict.fromkeys(self.tags[k] for k in keys if self.tags.get(k)))

    @property
    def branch(self) -> str | None:
        return self.tags.get("branch") or self.tags.get("branch:ja")

    def address_verdict(self, address: Address) -> str:
        """Compare with the address tags of the place itself.

        agree / conflict: it has a complete address. block_differs: it names only a block, another one.
        """
        number = to_japanese(self.tags.get("addr:housenumber", ""))
        block = to_japanese(self.tags.get("addr:block_number", ""))
        full = re.search(r"(\d+)-(\d+)-(\d+)", number)
        if full:
            mine: tuple[int, ...] = tuple(int(n) for n in full.groups())
        else:
            hood = to_japanese(self.tags.get("addr:neighbourhood") or self.tags.get("addr:quarter") or "")
            parsed = parse_address(
                f"東京都某区{hood if re.match(r'[^0-9一二三四五六七八九十]', hood) else '某' + hood}"
            )
            chome = parsed.numbers if parsed else ()
            tail = re.fullmatch(r"(\d+)(?:-(\d+))?", number)
            if not tail:
                differs = block.isdigit() and len(address.numbers) >= 2 and int(block) != address.numbers[-2]
                return "block_differs" if differs else "unknown"
            if block.isdigit():
                mine = (*chome, int(block), *(int(n) for n in tail.groups() if n))
            elif tail.group(2):
                mine = (*chome, int(tail.group(1)), int(tail.group(2)))
            else:
                return "unknown"
        size = min(len(mine), len(address.numbers))
        return "agree" if mine[-size:] == address.numbers[-size:] else "conflict"


@dataclass(frozen=True)
class Station:
    id: str
    name_ja: str
    name_en: str | None
    name_zh: str | None
    lat: float
    lng: float
    points: tuple[tuple[float, float], ...]
    osm_ids: tuple[int, ...]


class Osm:
    def __init__(self, pois: list[Poi], stations: list[Station], timestamp: str):
        self.pois = pois
        self.stations = stations
        self.timestamp = timestamp
        self._grid: dict[tuple[int, int], list[Poi]] = defaultdict(list)
        for p in pois:
            self._grid[self._cell(p.lat, p.lng)].append(p)
        lats, lngs = [p.lat for p in pois], [p.lng for p in pois]
        self.bounds = (min(lats), min(lngs), max(lats), max(lngs)) if pois else None

    @staticmethod
    def _cell(lat: float, lng: float) -> tuple[int, int]:
        return math.floor(lat / 0.002), math.floor(lng / 0.002)  # about 200 m

    def near(self, lat: float, lng: float, radius: float) -> list[tuple[Poi, float]]:
        cy, cx = self._cell(lat, lng)
        reach = math.ceil(radius / 180)
        found = [
            (p, d)
            for y in range(cy - reach, cy + reach + 1)
            for x in range(cx - reach, cx + reach + 1)
            for p in self._grid.get((y, x), ())
            if (d := distance_m(lat, lng, p.lat, p.lng)) <= radius
        ]
        return sorted(found, key=lambda t: (t[1], t[0].id))

    def covers(self, lat: float, lng: float) -> bool:
        if not self.bounds:
            return False
        south, west, north, east = self.bounds
        return south <= lat <= north and west <= lng <= east

    def station_named(self, name: str) -> Station | None:
        """The one nearest to Tokyo: there is also a 神田 in Nagasaki and a 中野 in Gunma."""
        same = (s for s in self.stations if s.name_ja == name)
        return min(same, key=lambda s: distance_m(*TOKYO, s.lat, s.lng), default=None)

    def nearest_station(self, lat: float, lng: float) -> tuple[Station, int] | None:
        # Within some 20 km nearly always. Far from the railway, all are compared.
        close = [s for s in self.stations if abs(s.lat - lat) < 0.2 and abs(s.lng - lng) < 0.2] or self.stations
        best = min(
            ((s, min(distance_m(lat, lng, *p) for p in s.points)) for s in close),
            key=lambda t: (t[1], t[0].id),
            default=None,
        )
        return (best[0], round(best[1])) if best else None


def _point(element: dict) -> tuple[float, float]:
    where = element if "lat" in element else element["center"]
    return float(where["lat"]), float(where["lon"])


def group_stations(elements: list[dict]) -> list[Station]:
    """One entry per station name and place: each railway line has its own node in OSM."""
    groups: list[list[dict]] = []
    same_name: dict[str, list[list[dict]]] = defaultdict(list)
    for e in sorted(elements, key=lambda e: e["id"]):
        for g in same_name[e["tags"]["name"]]:
            if any(distance_m(*_point(e), *_point(o)) < 400 for o in g):
                g.append(e)
                break
        else:
            groups.append([e])
            same_name[e["tags"]["name"]].append(groups[-1])
    out = []
    for g in groups:
        tags = [e["tags"] for e in g]
        first = lambda *keys: next((t[k] for k in keys for t in tags if t.get(k)), None)  # noqa: B023, E731
        points = tuple(_point(e) for e in g)
        out.append(
            Station(
                id=f"st-{g[0]['id']}",
                name_ja=g[0]["tags"]["name"],
                name_en=first("name:en"),
                # Plain name:zh is often Simplified or mixed, so only tags that say Traditional count.
                name_zh=first("name:zh-Hant", "name:zh-TW", "name:zh-HK"),
                lat=round(sum(p[0] for p in points) / len(points), 6),
                lng=round(sum(p[1] for p in points) / len(points), 6),
                points=points,
                osm_ids=tuple(e["id"] for e in g),
            )
        )
    return out


def load(folder: Path) -> Osm:
    paths = folder / "food.json", folder / "stations.json"
    if not all(p.exists() for p in paths):
        raise FileNotFoundError("OSM extracts are missing. Run: uv run umamap refresh-osm")
    food, stations = (json.loads(p.read_text(encoding="utf-8")) for p in paths)
    pois = [
        Poi(e["type"], e["id"], *_point(e), e["tags"])
        for e in food["elements"]
        if e.get("tags", {}).get("name") and name_key(e["tags"]["name"])
    ]
    elements = [e for e in stations["elements"] if e.get("tags", {}).get("name")]
    return Osm(pois, group_stations(elements), food["osm3s"]["timestamp_osm_base"])


def in_japan(lat: float, lng: float) -> bool:
    """Roughly: inside the boxes that are downloaded."""
    return any(south <= lat <= north and west <= lng <= east for south, north, west, east in ROWS)


def tiles() -> list[str]:
    """Japan cut into boxes of one degree or less, as Overpass writes them."""
    out = []
    for south, north, west, east in ROWS:
        steps = math.ceil(east - west)
        for i in range(steps):
            box = (south, west + i, north, min(west + i + 1, east))
            out += _quarters(*box) if any(_overlap(box, d) for d in DENSE) else [box]
    return [",".join(str(round(x, 6)) for x in box) for box in out]


def _overlap(box: tuple, dense: tuple) -> bool:
    south, west, north, east = box
    return south < dense[1] and north > dense[0] and west < dense[3] and east > dense[2]


def _quarters(south: float, west: float, north: float, east: float) -> list[tuple]:
    lat, lng = (south + north) / 2, (west + east) / 2
    return [(s, w, n, e) for s, n in ((south, lat), (lat, north)) for w, e in ((west, lng), (lng, east))]


def _ask(http: Http, query: str) -> dict:
    response = http.request("POST", OVERPASS_URL, data={"data": query}, timeout=240, max_bytes=MAX_EXTRACT_BYTES)
    if response.status_code != 200:
        raise FetchError(f"Overpass answered {response.status_code}")
    try:
        body = response.json()
        for e in body["elements"]:
            e["type"], e["id"]
        body["osm3s"]["timestamp_osm_base"]
    except (ValueError, KeyError, TypeError) as exc:
        raise FetchError("Overpass did not return usable JSON") from exc
    if body.get("remark"):
        raise FetchError("Overpass reported an incomplete answer")
    return body


def refresh(folder: Path, http: Http) -> dict[str, int]:
    """Download new extracts. The old files stay unless every answer is complete."""
    parts = folder / "parts"
    parts.mkdir(parents=True, exist_ok=True)
    asked = 0

    def part_of(query: str) -> Path:
        return parts / f"{hashlib.sha256(query.encode()).hexdigest()[:16]}.json"

    def get(query: str) -> dict:
        """The answer, or the one that a run which stopped has kept."""
        nonlocal asked
        part = part_of(query)
        if part.exists() and time.time() - part.stat().st_mtime < KEEP_TILES_S:
            return json.loads(part.read_text(encoding="utf-8"))
        if asked:
            time.sleep(TILE_PAUSE_S)
        asked += 1
        body = _ask(http, query)
        part.with_suffix(".tmp").write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
        os.replace(part.with_suffix(".tmp"), part)
        return body

    stations = get(STATION_QUERY)
    food = []
    for box in tiles():
        query = FOOD_QUERY.replace("{bbox}", box)
        body = get(query)
        # Some boxes are all sea. But where a train stops, there is something to eat.
        if not body["elements"] and _has_station(box, stations["elements"]):
            part_of(query).unlink()  # the others are good, and the next run asks only for this one
            raise FetchError(f"Overpass reported an incomplete answer: nothing in {box}")
        food.append(body)
    fresh: dict[str, bytes] = {}
    counts = {}
    for name, bodies in (("food.json", food), ("stations.json", [stations])):
        # A place on an edge comes twice.
        found = {(e["type"], e["id"]): e for body in bodies for e in body["elements"]}
        counts[name] = len(found)
        if counts[name] < MIN_ELEMENTS[name]:
            shutil.rmtree(parts, ignore_errors=True)
            raise FetchError(f"{name} has only {counts[name]} elements; keeping the old extract")
        stamp = min(body["osm3s"]["timestamp_osm_base"] for body in bodies)
        whole = {"osm3s": {"timestamp_osm_base": stamp}, "elements": [found[k] for k in sorted(found)]}
        fresh[name] = json.dumps(whole, ensure_ascii=False).encode()
    for name, content in fresh.items():
        (folder / f"{name}.tmp").write_bytes(content)
    for name in fresh:
        os.replace(folder / f"{name}.tmp", folder / name)
    shutil.rmtree(parts, ignore_errors=True)
    return counts


def _has_station(box: str, stations: list[dict]) -> bool:
    south, west, north, east = map(float, box.split(","))
    return any(south <= e["lat"] <= north and west <= e["lon"] <= east for e in stations if "lat" in e)
