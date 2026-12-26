"""Find food Shorts through the official YouTube Data API. They are only a list to choose from: nothing goes on the map.

Needs YOUTUBE_API_KEY. Results are kept in data/work/shorts.json (not in git) for at most 30 days, as YouTube's
API policy demands.
"""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from datetime import timedelta
from pathlib import Path

from . import db as database
from .adapters.youtube_api import reserve_quota
from .config import Config, json_files
from .export import _atomic_write
from .http import FetchError, Http
from .reels import reel_key

API = "https://www.googleapis.com/youtube/v3/"
MAX_SECONDS = 180  # the longest Short
KEEP_DAYS = 23  # a weekly run then removes everything within the 30 days that YouTube allows
_ID = re.compile(r"[\w-]{11}", re.ASCII)
_DURATION = re.compile(r"PT(?:(\d+)M)?(?:(\d+)S)?")
# Applied to NFKC text. A few harmless hits (自己PR) are better than an ad on the map.
_AD = re.compile(
    r"(?<![a-z0-9_])pr(?![a-z0-9_])|#(?:ad|sponsored|タイアップ|広告|宣伝|プロモーション|提供|招待|ご招待)(?![a-z0-9_])"
    r"|プロモーション[をが](?:含|行)|広告(?:[をが]含|です)|※\s*(?:広告(?!費[^\n。、※]{0,30}(?:場合|なし|おりません|いません))|宣伝|タイアップ|プロモーション|提供(?!日|時間))"
    r"|(?:企業|pr)案件|タイアップ(?:動画|企画|投稿)|[【\[]\s*(?:広告|宣伝|提供|タイアップ|プロモーション)\s*[】\]]"
    r"|提供\s*:|ご?招待(?:いただ|頂|され)|(?:商品|食事)を?ご?提供(?:いただ|頂|され|を受け)",
    re.IGNORECASE,
)
_ADDRESS = re.compile(r"[市区]\S{1,12}?\d")  # only a hint for choosing, so a few wrong hits do no harm


def purge(cfg: Config) -> dict[str, dict]:
    """Drop entries past KEEP_DAYS and write the file if any went. Returns the others."""
    path = _path(cfg)
    if not path.exists():
        return {}
    oldest = (cfg.now() - timedelta(days=KEEP_DAYS)).isoformat().replace("+00:00", "Z")
    entries, kept = _read(path, lambda body: (body, {k: v for k, v in body.items() if v["foundAt"] > oldest}))
    if len(kept) < len(entries):
        _write(path, kept)
    return kept


def find_shorts(db: sqlite3.Connection, cfg: Config, http: Http, query: str, language: str = "ja") -> dict:
    """One search: 50 videos at most. Returns counts; the Shorts themselves are written to the file.

    `language` is what YouTube should prefer, such as en or zh-Hant. It is a wish, not a filter.

    Give a client without retries: every attempt may count against the quota.
    """
    before = purge(cfg)
    known = {link for f in json_files(cfg.seeds_dir) for link in _read(f, _links)}
    key = cfg.env.get("YOUTUBE_API_KEY", "").strip()
    if not key:
        raise FetchError("YOUTUBE_API_KEY is not set. See .env.example")
    with database.transaction(db):  # one search, and one unit to read the videos it finds
        if not (reserve_quota(db, cfg, 1, "youtube_search") and reserve_quota(db, cfg, 1)):
            raise FetchError("the daily YouTube quota cap is reached")

    found = _ask(http, key, "search", {
        "part": "snippet", "fields": "items/id/videoId", "q": query, "type": "video", "videoDuration": "short",
        "regionCode": "JP", "relevanceLanguage": language, "maxResults": 50,
    })  # fmt: skip
    ids = [i for i in ((item.get("id") or {}).get("videoId") or "" for item in found) if _ID.fullmatch(i)]
    fresh = [i for i in ids if _link(i) not in known]
    videos = _ask(http, key, "videos", {
        "part": "snippet,contentDetails,paidProductPlacementDetails", "id": ",".join(fresh),
    }) if fresh else []  # fmt: skip

    skipped = {"known": len(ids) - len(fresh), "gone": len(fresh) - len(videos), "too long": 0, "paid": 0, "unclear": 0}
    # What was asked about is judged again: a saved Short may have become paid, or be gone.
    saved = {k: v for k, v in before.items() if k not in fresh and _link(k) not in known}
    for video in videos:
        try:
            why, entry = _judge(video, query, cfg)
        except (KeyError, TypeError, AttributeError):
            why, entry = "unclear", {}
        if why:
            skipped[why] += 1
        else:
            saved[video["id"]] = entry
    _write(_path(cfg), saved)
    return {
        "status": "ok", "query": query, "new": len(saved.keys() - before.keys()),
        "withAddress": sum(v.get("hasAddress", False) for v in saved.values()), "inFile": len(saved),
        "skipped": skipped, "file": str(_path(cfg)),
    }  # fmt: skip


def _judge(video: dict, query: str, cfg: Config) -> tuple[str, dict]:
    """(why it is left out, or "", its entry)"""
    s = video["snippet"]
    text = unicodedata.normalize("NFKC", f"{s['title']}\n{s.get('description', '')}")
    seconds = _seconds(video["contentDetails"]["duration"])
    if seconds is None or seconds > MAX_SECONDS:
        return "too long", {}
    if video.get("paidProductPlacementDetails", {}).get("hasPaidProductPlacement") or _AD.search(text):
        return "paid", {}
    return "", {
        "url": _link(video["id"]), "query": query, "foundAt": cfg.now_iso(), "seconds": seconds,
        "publishedAt": s["publishedAt"][:10], "title": s["title"], "description": s.get("description", ""),
        "spoken": s.get("defaultAudioLanguage"),
        "channelUrl": f"https://www.youtube.com/channel/{s['channelId']}", "hasAddress": bool(_ADDRESS.search(text)),
    }  # fmt: skip


def _ask(http: Http, key: str, method: str, params: dict) -> list[dict]:
    # The key goes in a header, so it never appears in a URL or log.
    response = http.get(API + method, params=params, headers={"X-Goog-Api-Key": key})
    if response.status_code != 200:
        raise FetchError(f"YouTube answered {response.status_code}")
    try:
        return [item for item in response.json().get("items") or [] if isinstance(item, dict)]
    except (ValueError, AttributeError, TypeError) as exc:
        raise FetchError("unexpected YouTube answer") from exc


def _path(cfg: Config) -> Path:
    return cfg.work_dir / "shorts.json"


def _write(path: Path, entries: dict[str, dict]) -> None:
    _atomic_write(path, json.dumps(entries, ensure_ascii=False, indent=1))


def _read(path: Path, take):
    """`take` picks what is needed from the file. A file broken by hand is named, not shown as a traceback."""
    try:
        return take(json.loads(path.read_text(encoding="utf-8")))
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise FetchError(f"{path.name} is damaged: {type(exc).__name__}") from exc


def _links(body: dict) -> set[str | None]:
    return {reel_key(p["url"]) for p in body["posts"]}


def _link(video_id: str) -> str:
    return f"https://www.youtube.com/shorts/{video_id}"


def _seconds(duration: str) -> int | None:
    """None for an hour or more, a live stream, or anything else that cannot be a Short."""
    match = _DURATION.fullmatch(duration)
    total = int(match[1] or 0) * 60 + int(match[2] or 0) if match else 0
    return total or None
