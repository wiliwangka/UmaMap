"""Permitted metadata (title, channel name) from the public oEmbed endpoints, and its 30-day limit."""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from pydantic import TypeAdapter

from .config import Config
from .http import FetchError, Http, SourceBlocked
from .models import Url
from .store import set_channel, set_visible, tidy_creators

REFRESH_AFTER_DAYS = 25
EXPIRE_AFTER_DAYS = 30
RETRY_UNAVAILABLE_DAYS = 7
MAX_FAILURES_IN_A_ROW = 3
_URL = TypeAdapter(Url)
ENDPOINTS = {"youtube": "https://www.youtube.com/oembed", "tiktok": "https://www.tiktok.com/oembed"}


class Unavailable(Exception):
    """This one post was removed, is private, or may not be embedded."""

    def __init__(self, status: int):
        super().__init__(f"oEmbed answered {status}")
        self.refused = status in (401, 403)


class UnusableAnswer(FetchError):
    """An answer came, but it does not show whether the post exists."""


def fetch(http: Http, platform: str, url: str) -> dict:
    # oEmbed answers 401 or 403 about a single post. Only 429 is about us, and stops the source.
    response = http.get(ENDPOINTS[platform], params={"url": url, "format": "json"}, blocks=frozenset({429}))
    if response.status_code in (400, 401, 403, 404):
        raise Unavailable(response.status_code)
    if response.status_code != 200:
        raise UnusableAnswer(f"oEmbed answered {response.status_code}")
    try:
        body = response.json()
        title, author, author_url = body["title"], body["author_name"], body["author_url"]
        if not all(isinstance(v, str) and v.strip() for v in (title, author, author_url)):
            raise ValueError("empty field")
        _URL.validate_python(author_url)
    except (ValueError, KeyError, TypeError) as exc:
        raise UnusableAnswer("unexpected oEmbed answer") from exc
    return {"title": title[:500], "author": author[:300], "author_url": author_url, "portrait": _portrait(body)}


def _portrait(body: dict) -> bool | None:
    """Whether the player is higher than wide. YouTube answers 113x200 for a Short and 200x113 for other videos.

    This works only for a question with the /shorts/ link. None: no usable size, or a square one.
    """
    width, height = body.get("width"), body.get("height")
    if type(width) is not int or type(height) is not int or min(width, height) <= 0 or width == height:
        return None
    return height > width


class Asker:
    """Asks oEmbed about one link after another, and stops asking a platform that refuses or keeps failing."""

    def __init__(self, http: Http):
        self.http = http
        self.failures: dict[str, int] = {}
        self.stopped: dict[str, str] = {}

    def ask(self, platform: str, url: str) -> dict:
        if platform in self.stopped:
            raise FetchError(f"not asked, because {self.stopped[platform]}")
        try:
            answer = fetch(self.http, platform, url)
        except SourceBlocked:
            self.stopped[platform] = f"{platform} refused an earlier request"
            raise
        except (Unavailable, UnusableAnswer):  # about this link only: the platform did answer
            self.failures[platform] = 0
            raise
        except FetchError:
            self.failures[platform] = self.failures.get(platform, 0) + 1
            if self.failures[platform] == MAX_FAILURES_IN_A_ROW:
                self.stopped[platform] = f"{platform} failed {MAX_FAILURES_IN_A_ROW} times in a row"
            raise
        self.failures[platform] = 0
        return answer


def refresh_youtube(db: sqlite3.Connection, http: Http, cfg: Config) -> dict:
    """Refresh metadata before it is 30 days old and blank whatever could not be refreshed.

    A post that oEmbed calls unavailable is hidden only after a second such answer on another day, and is
    asked about again from time to time in case it comes back. Several refusals in a row are about us, not
    about the videos: then the refresh stops and that day does not count against them.

    Every Short is asked about at least once, even if our file has a title for it (`embeddable` is 1 only after
    an answer). A landscape video is not a Short, although its link says so. It is hidden at once and asked about again
    like the others.
    """

    def before(days: int) -> str:
        return (cfg.now() - timedelta(days=days)).isoformat().replace("+00:00", "Z")

    today = cfg.now().date().isoformat()
    due = db.execute(
        """SELECT * FROM posts WHERE platform = 'youtube' AND CASE
             WHEN available = 0 THEN COALESCE(metadata_attempted_at, '') < :retry
             WHEN unavailable_day IS NOT NULL THEN unavailable_day < :today
             WHEN embeddable = 0 THEN 1
             ELSE COALESCE(metadata_checked_at, '') < :old END
           ORDER BY COALESCE(metadata_attempted_at, ''), COALESCE(metadata_checked_at, ''), id""",
        {"old": before(REFRESH_AFTER_DAYS), "retry": before(RETRY_UNAVAILABLE_DAYS), "today": today},
    ).fetchall()
    counts = {"due": len(due), "refreshed": 0, "unavailable": 0, "hidden": 0, "landscape": 0, "unconfirmed": 0,
              "blanked": 0, "error": None}  # fmt: skip

    def mark(posts: list[sqlite3.Row]) -> None:
        """Count today against these posts."""
        for post in posts:
            counts["unavailable"] += 1
            if post["unavailable_day"] is None:
                db.execute("UPDATE posts SET unavailable_day = ? WHERE id = ?", (today, post["id"]))
            elif post["available"]:
                set_visible(db, post["url"], False)
                counts["hidden"] += 1

    failures = 0
    refusals: list[sqlite3.Row] = []  # since the last answer that was not a refusal
    for post in due:
        now = cfg.now_iso()
        db.execute("UPDATE posts SET metadata_attempted_at = ? WHERE id = ?", (now, post["id"]))
        try:
            meta = fetch(http, "youtube", post["url"])
        except Unavailable as exc:
            failures = 0
            if not exc.refused:
                mark(refusals)
                refusals = []
                mark([post])
                continue
            refusals.append(post)
            if len(refusals) == MAX_FAILURES_IN_A_ROW:
                counts["error"] = f"YouTube refused {len(refusals)} requests in a row"
                refusals = []
                break
            continue
        except SourceBlocked as exc:
            counts["error"] = str(exc)
            refusals = []
            break
        except FetchError as exc:
            counts["error"] = str(exc)
            failures += 1
            if failures == MAX_FAILURES_IN_A_ROW:  # the network is down; do not wait for every video
                break
            continue
        failures = 0
        mark(refusals)
        refusals = []
        if meta["portrait"] is False:
            set_visible(db, post["url"], False)
            db.execute("UPDATE posts SET unavailable_day = NULL WHERE id = ?", (post["id"],))
            counts["landscape"] += 1
            counts["hidden"] += post["available"]
            continue
        db.execute(
            """UPDATE posts SET title = ?, embeddable = 1, available = 1, unavailable_day = NULL,
               metadata_checked_at = ?, checked_at = ? WHERE id = ?""",
            (meta["title"], now, now, post["id"]),
        )
        set_channel(db, post, meta["author"], meta["author_url"], now)
        counts["refreshed"] += 1
    mark(refusals)
    tidy_creators(db)
    # Shorts that are shown although YouTube has not answered about them.
    counts["unconfirmed"] = db.execute(
        "SELECT COUNT(*) FROM posts WHERE platform = 'youtube' AND available = 1 AND embeddable = 0"
    ).fetchone()[0]
    limit = before(EXPIRE_AFTER_DAYS)
    counts["blanked"] = db.execute(
        "UPDATE posts SET title = NULL WHERE platform='youtube' AND title IS NOT NULL AND metadata_checked_at < ?",
        (limit,),
    ).rowcount
    db.execute("UPDATE creators SET name = NULL WHERE platform = 'youtube' AND metadata_checked_at < ?", (limit,))
    return counts
