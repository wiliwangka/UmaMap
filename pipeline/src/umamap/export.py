"""Builds, validates and atomically writes the public dataset."""

from __future__ import annotations

import json
import os
import sqlite3
from datetime import timedelta
from pathlib import Path

from .config import Config
from .geo import distance_m
from .models import Dataset
from .normalize import nfkc
from .oembed import EXPIRE_AFTER_DAYS
from .rank import rank
from .reels import is_reel, reel_platform
from .store import waits_for_youtube

ATTRIBUTIONS = [
    {"name": "UmaMap restaurant list", "url": "https://opendatacommons.org/licenses/odbl/1-0/", "license": "ODbL 1.0"},
    {"name": "© OpenStreetMap contributors", "url": "https://www.openstreetmap.org/copyright", "license": "ODbL 1.0"},
    {"name": "国土地理院 (GSI) address search", "url": "https://maps.gsi.go.jp/development/ichiran.html",
     "license": "GSI website terms of use"},
    {"name": "OpenFreeMap", "url": "https://openfreemap.org/", "license": "Map tiles"},
    {"name": "© OpenMapTiles", "url": "https://openmaptiles.org/", "license": "CC BY 4.0 (schema)"},
]  # fmt: skip
FIXTURE_PREFIX = "fixture-"
STATION_RADIUS_M = 30_000  # the app calls a visitor "near" up to this distance too (COVERED_M)
POPULARITY_DAYS = 20  # the site may use them until they are 30 days old, so every export is good for 10 days or more
PLATFORM_ORDER = ("youtube", "instagram", "tiktok", "facebook")
BLANK_CREATOR = "YouTube"  # shown when a channel name had to be removed (rule 6)

# Dataset field -> provenance field. Every non-null value must have a row.
PROVENANCE = {
    "nameJa": "name_ja", "nameZh": "name_zh", "nameEn": "name_en", "branchJa": "branch_ja",
    "category": "category", "address": "address", "lat": "location", "lng": "location",
    "areaId": "area_id", "nearestStation": "nearest_station", "price": "price",
    "openingHours": "opening_hours", "lastOrder": "last_order", "walkIn": "walk_in",
    "reservation": "reservation", "payment": "payment", "soloFriendly": "solo_friendly",
    "ticketMachine": "ticket_machine", "website": "website", "reservationUrl": "reservation_url",
}  # fmt: skip


class ExportRefused(Exception):
    pass


def _bool(value) -> bool | None:
    return None if value is None else bool(value)


def _is_near(lat: float, lng: float, spots: set[tuple[float, float]]) -> bool:
    """Japan has 9,000 stations. A phone only needs those around the places on the map."""
    return any(
        abs(y - lat) < 0.3 and abs(x - lng) < 0.4 and distance_m(lat, lng, y, x) <= STATION_RADIUS_M for y, x in spots
    )


def _creators_to_publish(db: sqlite3.Connection) -> dict[str, str]:
    """Creator id -> the id to publish instead, for Shorts whose channel YouTube has not told us.

    Only the name in our file is known, and after 30 days not even that. An equal name does not show that there is
    a second creator, so both are published as one. The database keeps them apart, because YouTube decides.
    """
    found = db.execute("SELECT * FROM creators WHERE platform = 'youtube' ORDER BY id").fetchall()
    found.sort(key=waits_for_youtube)  # a known channel comes first
    first: dict[tuple, str] = {}
    publish = {}
    for c in found:
        name = nfkc(c["name"] or "").casefold()
        if waits_for_youtube(c):
            publish[c["id"]] = first.setdefault((name, None if name else c["audience"]), c["id"])
        elif name:
            first.setdefault((name, None), c["id"])
    return publish


def _popular_first(mention: sqlite3.Row, numbers: sqlite3.Row | None) -> tuple[int, int, int]:
    """Platform by platform, each by its own views. Likes only decide between equal or unknown views."""
    views, likes = (numbers["views"], numbers["likes"]) if numbers else (None, None)
    return (
        PLATFORM_ORDER.index(reel_platform(mention["url"])),
        -(-1 if views is None else views),
        -(-1 if likes is None else likes),
    )


def build(db: sqlite3.Connection, cfg: Config) -> dict:
    now = cfg.now()
    expired_before = (now - timedelta(days=EXPIRE_AFTER_DAYS)).isoformat().replace("+00:00", "Z")

    def current(row: sqlite3.Row, value: str | None) -> str | None:
        """YouTube titles and channel names may be shown for 30 days after they were last checked."""
        if row["platform"] == "youtube" and (row["metadata_checked_at"] or "") < expired_before:
            return None
        return value

    gone = db.execute(
        """SELECT entity_id, field, source FROM provenance WHERE entity_type = 'branch' AND source LIKE 'post:%'
             AND substr(source, 6) NOT IN (SELECT id FROM posts) ORDER BY 1, 2"""
    ).fetchone()
    if gone:
        raise ExportRefused(
            f"{gone['entity_id']}: {gone['field']} comes from {gone['source']}, which is no longer stored. "
            "Run `umamap resolve` first, or `umamap run`"
        )
    numbers_from = (now - timedelta(days=POPULARITY_DAYS)).isoformat().replace("+00:00", "Z")
    publish = _creators_to_publish(db)
    popular = {r["url"]: r for r in db.execute("SELECT * FROM reel_popularity WHERE checked_at >= ?", (numbers_from,))}
    used_numbers: list[str] = []
    branches, used_posts, used_areas = [], set(), set()
    rows = db.execute(
        """SELECT b.*, h.osm AS hours, h.source AS hours_source, h.checked_at AS hours_checked, h.last_order,
                  r.walk_in, r.reservation, r.reservation_url
           FROM branches b LEFT JOIN opening_hours h ON h.branch_id = b.id
           LEFT JOIN reservation_policies r ON r.branch_id = b.id
           WHERE b.status = 'published' ORDER BY b.id"""
    ).fetchall()
    for b in rows:
        mentions = db.execute(
            """SELECT m.post_id, m.timestamp_seconds, p.creator_id, p.platform, p.published_at, p.url
               FROM mentions m JOIN posts p ON p.id = m.post_id
               WHERE m.branch_id = ? AND p.available = 1 ORDER BY p.published_at DESC, m.post_id, m.id""",
            (b["id"],),
        ).fetchall()
        if not mentions:
            continue
        if popular:
            mentions.sort(key=lambda m: _popular_first(m, popular.get(m["url"])))  # equal ones stay newest first
            used_numbers += [popular[m["url"]]["checked_at"] for m in mentions if m["url"] in popular]
        used_posts |= {m["post_id"] for m in mentions}
        used_areas.add(b["area_id"])
        score, reasons = rank(
            {publish.get(m["creator_id"], m["creator_id"]) for m in mentions}, {m["platform"] for m in mentions},
            [m["published_at"] for m in mentions], b["verified_at"], now,
        )  # fmt: skip
        dishes = db.execute(
            """SELECT d.* FROM branch_dishes bd JOIN dishes d ON d.id = bd.dish_id
               WHERE bd.branch_id = ? ORDER BY bd.position""",
            (b["id"],),
        ).fetchall()
        branch = {
            "id": b["id"], "restaurantId": b["restaurant_id"], "nameJa": b["name_ja"], "nameZh": b["name_zh"],
            "nameEn": b["name_en"], "branchJa": b["branch_ja"], "category": b["category"],
            "secondaryCategories": json.loads(b["secondary_categories"]), "address": b["address"],
            "lat": b["lat"], "lng": b["lng"], "areaId": b["area_id"],
            "nearestStation": b["station_id"]
            and {"stationId": b["station_id"], "distanceM": b["station_distance_m"]},
            "dishes": [{"nameJa": d["name_ja"], "nameZh": d["name_zh"], "nameEn": d["name_en"]} for d in dishes],
            "price": b["price_min"]
            and {"minJpy": b["price_min"], "maxJpy": b["price_max"], "note": b["price_note"],
                 "postId": b["price_post_id"]},
            "openingHours": b["hours"]
            and {"osm": b["hours"], "source": b["hours_source"], "checkedAt": b["hours_checked"]},
            "lastOrder": b["last_order"], "walkIn": _bool(b["walk_in"]), "reservation": b["reservation"],
            "payment": json.loads(b["payment"]) if b["payment"] else None,
            "soloFriendly": _bool(b["solo_friendly"]), "ticketMachine": _bool(b["ticket_machine"]),
            "website": b["website"], "reservationUrl": b["reservation_url"],
            "mentions": [{"postId": m["post_id"], "timestampSeconds": m["timestamp_seconds"]} for m in mentions],
            "verification": {
                "status": b["verification_status"], "checkedAt": b["verified_at"],
                "osmUrl": f"https://www.openstreetmap.org/{b['osm_type']}/{b['osm_id']}" if b["osm_id"] else None,
            },
            "addedAt": b["added_at"], "ranking": {"score": score, "reasons": reasons},
        }  # fmt: skip
        _require_provenance(db, branch)
        branches.append(branch)
    posts = [
        {"id": p["id"], "platform": p["platform"], "url": p["url"], "title": current(p, p["title"]),
         "creatorId": publish.get(p["creator_id"], p["creator_id"]), "language": p["language"],
         "publishedAt": p["published_at"], "checkedAt": p["metadata_checked_at"] or p["checked_at"],
         "embeddable": bool(p["embeddable"])}
        for p in db.execute("SELECT * FROM posts ORDER BY id") if p["id"] in used_posts
    ]  # fmt: skip
    used_creators = {p["creatorId"] for p in posts}
    used_stations = {b["nearestStation"]["stationId"] for b in branches if b["nearestStation"]}
    spots = {(round(b["lat"], 2), round(b["lng"], 2)) for b in branches}
    return {
        "schemaVersion": 1,
        "generatedAt": cfg.now_iso(),
        "popularityCheckedAt": min(used_numbers, default=None),
        "attributions": ATTRIBUTIONS,
        "areas": [
            {"id": a["id"], "names": {"zh-Hant": a["name_zh"], "en": a["name_en"], "ja": a["name_ja"]},
             "lat": a["lat"], "lng": a["lng"], "zoom": a["zoom"]}
            for a in db.execute("SELECT * FROM areas ORDER BY priority DESC, rowid")
            if a["priority"] or a["id"] in used_areas
        ],
        "stations": [
            {"id": s["id"], "nameJa": s["name_ja"], "nameEn": s["name_en"], "nameZh": s["name_zh"],
             "lat": s["lat"], "lng": s["lng"]}
            for s in db.execute("SELECT * FROM stations ORDER BY id")
            if s["id"] in used_stations or _is_near(s["lat"], s["lng"], spots)
        ],
        "creators": [
            {"id": c["id"], "name": current(c, c["name"]) or BLANK_CREATOR, "platform": c["platform"], "url": c["url"],
             "audience": c["audience"]}
            for c in db.execute("SELECT * FROM creators ORDER BY id") if c["id"] in used_creators
        ],
        "posts": posts,
        "branches": branches,
    }  # fmt: skip


def _require_provenance(db: sqlite3.Connection, branch: dict) -> None:
    have = {r[0] for r in db.execute(
        "SELECT field FROM provenance WHERE entity_type = 'branch' AND entity_id = ?", (branch["id"],))}  # fmt: skip
    needed = {f for key, f in PROVENANCE.items() if branch[key] is not None}
    needed |= {"dishes"} if branch["dishes"] else set()
    needed |= {"secondary_categories"} if branch["secondaryCategories"] else set()
    if missing := needed - have:
        raise ExportRefused(f"{branch['id']}: no provenance for {', '.join(sorted(missing))}")


def check(data: dict, allow_fixtures: bool = False) -> None:
    """Schema and cross-reference checks."""
    Dataset.model_validate(data)
    ids = {k: [x["id"] for x in data[k]] for k in ("areas", "stations", "creators", "posts", "branches")}
    for kind, values in ids.items():
        if len(values) != len(set(values)):
            raise ExportRefused(f"duplicate ids in {kind}")
    known = {k: set(v) for k, v in ids.items()}
    every = set().union(*known.values()) | {b["restaurantId"] for b in data["branches"]}
    fixtures = sorted(i for i in every if FIXTURE_PREFIX in i)
    if fixtures and not allow_fixtures:
        raise ExportRefused(f"test fixtures in the dataset: {', '.join(fixtures[:3])}")
    for p in data["posts"]:
        if p["creatorId"] not in known["creators"]:
            raise ExportRefused(f"{p['id']}: unknown creator")
        if not is_reel(p["platform"], p["url"]):
            raise ExportRefused(f"{p['id']}: not a reel: {p['url']}")
    for b in data["branches"]:
        posts = {m["postId"] for m in b["mentions"]} | ({b["price"]["postId"]} if b["price"] else set())
        station = b["nearestStation"]
        if (
            not posts <= known["posts"]
            or (b["areaId"] and b["areaId"] not in known["areas"])
            or (station and station["stationId"] not in known["stations"])
        ):
            raise ExportRefused(f"{b['id']}: broken reference")


def _atomic_write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def read_current(cfg: Config) -> dict | None:
    try:
        return json.loads(cfg.dataset_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return None


def export(db: sqlite3.Connection, cfg: Config, force: bool = False) -> dict:
    data = build(db, cfg)
    check(data, cfg.allow_fixtures)
    current = read_current(cfg)
    before = len(current.get("branches", [])) if current else 0
    after = len(data["branches"])
    if after * 2 < before and not force:
        raise ExportRefused(f"only {after} branches, the current dataset has {before}; use --force to replace it")
    schema = Dataset.model_json_schema(by_alias=True)
    _atomic_write(cfg.schema_path, json.dumps(schema, ensure_ascii=False, indent=2) + "\n")
    _atomic_write(cfg.dataset_path, json.dumps(data, ensure_ascii=False, separators=(",", ":")) + "\n")
    unconfirmed = [p["url"] for p in data["posts"] if reel_platform(p["url"]) == "youtube" and not p["embeddable"]]
    return {"branches": after, "previous": before, "posts": len(data["posts"]), "unconfirmedShorts": unconfirmed}
