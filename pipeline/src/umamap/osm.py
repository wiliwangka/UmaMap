"""OpenStreetMap extracts: food places and stations. Data (c) OpenStreetMap contributors, ODbL."""

from __future__ import annotations

import json
import math
import os
import re
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

from .geo import distance_m
from .http import FetchError, Http
from .normalize import Address, name_key, parse_address, to_japanese

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
# Tokyo without its western mountains, Yokohama, Kawasaki, Kamakura, Yokosuka, Saitama, Kawagoe, Chiba and Kashiwa.
BBOX = (35.24, 139.28, 35.96, 140.16)  # south, west, north, east
TILES = 3  # per side. The whole region in one question is more than the public server answers.
TILE_PAUSE_S = 10
FOOD_QUERY = """[out:json][timeout:180][bbox:{bbox}];
(
  nwr["amenity"~"^(restaurant|cafe|fast_food|pub|bar|ice_cream|food_court)$"]["name"];
  nwr["shop"~"^(bakery|confectionery|pastry|deli|tea|coffee|chocolate|seafood|butcher)$"]["name"];
);
out tags center;"""
STATION_QUERY = """[out:json][timeout:120][bbox:{bbox}];
node["railway"="station"]["name"];
out;"""
MAX_EXTRACT_BYTES = 100_000_000  # the food extract is the larger one
MIN_ELEMENTS = {"food.json": 30_000, "stations.json": 800}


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

    def nearest_station(self, lat: float, lng: float) -> tuple[Station, int] | None:
        best = min(
            ((s, min(distance_m(lat, lng, *p) for p in s.points)) for s in self.stations),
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
    for e in sorted(elements, key=lambda e: e["id"]):
        for g in groups:
            if e["tags"]["name"] == g[0]["tags"]["name"] and any(distance_m(*_point(e), *_point(o)) < 400 for o in g):
                g.append(e)
                break
        else:
            groups.append([e])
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


def tiles(n: int) -> list[str]:
    """The region cut into n by n boxes, as Overpass writes them."""
    south, west, north, east = BBOX
    lats = [round(south + (north - south) * i / n, 6) for i in range(n + 1)]
    lngs = [round(west + (east - west) * i / n, 6) for i in range(n + 1)]
    return [f"{lats[y]},{lngs[x]},{lats[y + 1]},{lngs[x + 1]}" for y in range(n) for x in range(n)]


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
    # Every box holds towns, so an empty answer is a failure too.
    if body.get("remark") or not body["elements"]:
        raise FetchError("Overpass reported an incomplete answer")
    return body


def refresh(folder: Path, http: Http) -> dict[str, int]:
    """Download new extracts. The old files stay unless every answer is complete."""
    fresh: dict[str, bytes] = {}
    counts = {}
    for name, query, n in (("food.json", FOOD_QUERY, TILES), ("stations.json", STATION_QUERY, 1)):
        found: dict[tuple[str, int], dict] = {}
        stamps = []
        for i, box in enumerate(tiles(n)):
            if i:
                time.sleep(TILE_PAUSE_S)
            body = _ask(http, query.replace("{bbox}", box))
            stamps.append(body["osm3s"]["timestamp_osm_base"])
            found |= {(e["type"], e["id"]): e for e in body["elements"]}  # a place on an edge comes twice
        counts[name] = len(found)
        if counts[name] < MIN_ELEMENTS[name]:
            raise FetchError(f"{name} has only {counts[name]} elements; keeping the old extract")
        whole = {"osm3s": {"timestamp_osm_base": min(stamps)}, "elements": [found[k] for k in sorted(found)]}
        fresh[name] = json.dumps(whole, ensure_ascii=False).encode()
    folder.mkdir(parents=True, exist_ok=True)
    for name, content in fresh.items():
        (folder / f"{name}.tmp").write_bytes(content)
    for name in fresh:
        os.replace(folder / f"{name}.tmp", folder / name)
    return counts
