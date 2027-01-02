"""Views and likes of the published reels, from YouTube's Data API and Instagram's Business Discovery.

They only decide the order of a place's reels, and each platform's reels are ordered by its own numbers. They are never
added up, compared between platforms, or published: YouTube's policy (III.E.4) forbids new metrics made from its data,
and lets us keep its numbers for 30 days. The same YouTube answer renews titles and channel names, which have that
limit too.
"""

from __future__ import annotations

import re
import sqlite3
from datetime import timedelta

from .channels import Scanner, _QuotaReached
from .config import Config
from .http import FetchError, Http, SourceBlocked
from .oembed import EXPIRE_AFTER_DAYS, MAX_FAILURES_IN_A_ROW
from .reels import reel_platform
from .store import waits_for_youtube

GRAPH = "https://graph.facebook.com/"
INSTAGRAM_PAGES = 30  # of 50 posts, for each creator
INSTAGRAM_STOP_AT = 75  # per cent of Meta's limit
_STOP = {4, 10, 17, 32, 190}  # too many requests, or no access. So are 200 to 299
_TEMPORARY = {1, 2}
_CODE = re.compile(r"/(?:reels?|p)/([\w-]+)", re.ASCII)
_USER = re.compile(r"instagram\.com/([A-Za-z0-9_.]{1,30})/?$")


def forget_old(db: sqlite3.Connection, cfg: Config) -> int:
    limit = (cfg.now() - timedelta(days=EXPIRE_AFTER_DAYS)).isoformat().replace("+00:00", "Z")
    return db.execute("DELETE FROM reel_popularity WHERE checked_at < ?", (limit,)).rowcount


def _count(value: object) -> int | None:
    """YouTube writes numbers as text. Hidden numbers are missing, which is not zero."""
    try:
        number = int(value)  # type: ignore[call-overload]
    except (TypeError, ValueError):
        return None
    return number if number >= 0 else None


def _keep(db: sqlite3.Connection, url: str, views: int | None, likes: int | None, now: str) -> None:
    db.execute("INSERT OR REPLACE INTO reel_popularity VALUES (?,?,?,?)", (url, views, likes, now))


def _shown(db: sqlite3.Connection, platform: str) -> list[sqlite3.Row]:
    """Chosen by link, because reels that visitors sent in are stored under another platform."""
    rows = db.execute(
        """SELECT p.*, c.url AS creator_url FROM posts p JOIN creators c ON c.id = p.creator_id
           WHERE p.available = 1 ORDER BY p.id"""
    )
    return [r for r in rows if reel_platform(r["url"]) == platform]


def _youtube(db: sqlite3.Connection, cfg: Config, http: Http) -> dict:
    out = {"reels": 0, "updated": 0, "missing": 0, "error": None}
    if not cfg.env.get("YOUTUBE_API_KEY", "").strip():
        return out | {"error": "YOUTUBE_API_KEY is not set"}
    scanner = Scanner(db, cfg, http, None)  # type: ignore[arg-type]  # the finder is not needed to ask
    posts = {p["url"].rstrip("/").rsplit("/", 1)[1]: p for p in _shown(db, "youtube")}
    out["reels"], ids = len(posts), list(posts)
    for i in range(0, len(ids), 50):
        part = ids[i : i + 50]
        try:
            videos = scanner.ask("videos", {
                "part": "snippet,statistics", "id": ",".join(part), "maxResults": 50,
                "fields": "items(id,snippet(title,channelTitle),statistics(viewCount,likeCount))",
            })["items"]  # fmt: skip
        except _QuotaReached:
            out["error"] = "the daily quota cap is reached"
            break
        except SourceBlocked as exc:
            out["error"] = str(exc)
            break
        except FetchError as exc:
            out["error"] = str(exc)
            continue
        found = {v["id"]: v for v in videos if v.get("id") in posts}
        now = cfg.now_iso()
        for vid in part:
            post, video = posts[vid], found.get(vid)
            if video is None:
                # Gone, perhaps. `umamap run` asks about it again at once and decides whether to hide it.
                db.execute("DELETE FROM reel_popularity WHERE url = ?", (post["url"],))
                if post["platform"] == "youtube":
                    db.execute("UPDATE posts SET title = NULL, metadata_checked_at = NULL WHERE id = ?", (post["id"],))
                out["missing"] += 1
                continue
            numbers, about = video.get("statistics") or {}, video.get("snippet") or {}
            _keep(db, post["url"], _count(numbers.get("viewCount")), _count(numbers.get("likeCount")), now)
            out["updated"] += 1
            if post["platform"] != "youtube":
                continue  # sent in by a visitor: all of those share one creator, and have no title of their own
            if title := (about.get("title") or "").strip():
                db.execute(
                    "UPDATE posts SET title = ?, metadata_checked_at = ? WHERE id = ?", (title[:500], now, post["id"])
                )
            creator = db.execute("SELECT * FROM creators WHERE id = ?", (post["creator_id"],)).fetchone()
            if (name := (about.get("channelTitle") or "").strip()) and not waits_for_youtube(creator):
                db.execute(
                    "UPDATE creators SET name = ?, metadata_checked_at = ? WHERE id = ?",
                    (name[:300], now, creator["id"]),
                )
    return out


def _instagram(db: sqlite3.Connection, cfg: Config, http: Http) -> dict:
    out = {"reels": 0, "updated": 0, "creators": 0, "unreadable": 0, "error": None}
    token = cfg.env.get("INSTAGRAM_ACCESS_TOKEN", "").strip()
    account = cfg.env.get("INSTAGRAM_ACCOUNT_ID", "").strip()
    if not token or not account:
        return out | {"error": "INSTAGRAM_ACCESS_TOKEN or INSTAGRAM_ACCOUNT_ID is not set"}
    wanted: dict[str, dict[str, str]] = {}
    oldest: dict[str, str] = {}  # the day of the first reel that we need from each
    last = {r["username"]: r["tried_at"] for r in db.execute("SELECT * FROM instagram_tries")}
    for post in _shown(db, "instagram"):
        user, code = _USER.search(post["creator_url"] or ""), _CODE.search(post["url"])
        if user and code:
            name = user[1].lower()
            wanted.setdefault(name, {})[code[1]] = post["url"]
            oldest[name] = min(oldest.get(name, "9999"), (post["published_at"] or "")[:10])
            out["reels"] += 1
    failures = 0
    # Whoever waited longest comes first, so a run that stops at the limit is continued by the next one.
    for user in sorted(wanted, key=lambda u: last.get(u, "")):
        db.execute("INSERT OR REPLACE INTO instagram_tries VALUES (?, ?)", (user, cfg.now_iso()))
        try:
            used = _read_creator(db, cfg, http, token, account, user, wanted[user], oldest[user], out)
        except SourceBlocked as exc:
            return out | {"error": str(exc)}
        except FetchError as exc:
            failures += 1
            out["error"] = str(exc)
            if failures == MAX_FAILURES_IN_A_ROW:
                break
            continue
        failures = 0
        if used >= INSTAGRAM_STOP_AT:
            return out | {"error": f"stopped at {used}% of Instagram's limit. The next run goes on from here"}
    if wanted and not out["creators"] and not out["error"]:
        out["error"] = "no creator could be read"
    return out


def _read_creator(
    db: sqlite3.Connection,
    cfg: Config,
    http: Http,
    token: str,
    account: str,
    user: str,
    left: dict[str, str],
    oldest: str,
    out: dict,
) -> int:
    """Counts the reels in `left`. Returns how much of Meta's limit is used, in per cent."""
    after, used = "", 0
    for _ in range(INSTAGRAM_PAGES):
        media_fields = "permalink,timestamp,view_count,like_count"
        fields = f"business_discovery.username({user}){{media.limit(50){after}{{{media_fields}}}}}"
        # The token goes in a header, so it never appears in a URL or log.
        answer = http.get(
            GRAPH + account, params={"fields": fields}, headers={"Authorization": f"Bearer {token}"}, blocks=frozenset()
        )
        try:
            body = answer.json()
            problem = (body.get("error") or {}).get("code")
            media = {} if body.get("error") else body["business_discovery"].get("media") or {}
            items = [i for i in media.get("data") or [] if isinstance(i, dict)]
            cursor = ((media.get("paging") or {}).get("cursors") or {}).get("after")
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise FetchError("unexpected answer from Instagram") from exc
        used = max(_usage(answer.headers.get("x-app-usage")), default=0)
        if problem in _STOP or (isinstance(problem, int) and 200 <= problem < 300):
            raise SourceBlocked(f"Instagram answered with code {problem}")
        if problem in _TEMPORARY:
            raise FetchError(f"Instagram answered with code {problem}")
        if body.get("error"):
            out["unreadable"] += 1  # renamed, or no longer a professional account
            return used
        for item in items:
            code = _CODE.search(str(item.get("permalink") or ""))
            if code and (url := left.pop(code[1], None)):
                _keep(db, url, _count(item.get("view_count")), _count(item.get("like_count")), cfg.now_iso())
                out["updated"] += 1
        # The newest come first, so what is still missing behind the oldest one is gone.
        passed = bool(items) and str(items[-1].get("timestamp") or "9999")[:10] < oldest
        if not left or passed or not cursor or used >= INSTAGRAM_STOP_AT:
            break
        after = f".after({cursor})"
    out["creators"] += 1
    return used


def _usage(header: str | None) -> list[int]:
    return [int(n) for n in re.findall(r":\s*(\d+)", header or "")]


def update(db: sqlite3.Connection, cfg: Config, http: Http) -> dict:
    """Give a `http` without retries: every YouTube attempt may count against the quota."""
    out = {"forgotten": forget_old(db, cfg), "youtube": _youtube(db, cfg, http), "instagram": _instagram(db, cfg, http)}
    troubled = out["youtube"]["error"] or out["instagram"]["error"]
    return {"status": "partial" if troubled else "ok"} | out
