"""New uploads of chosen channels through the official YouTube Data API.

Needs YOUTUBE_API_KEY. Channels are listed in data/inputs/youtube_channels.json.
"""

from __future__ import annotations

import sqlite3
from zoneinfo import ZoneInfo

from pydantic import Field

from ..config import Config
from ..http import FetchError, SourceBlocked
from ..models import Audience, Model, SourceCreator, SourcePost
from . import Context, Result
from .blog import extract_with_fallback

URL = "https://www.googleapis.com/youtube/v3/playlistItems"
UNITS = 1  # cost of one playlistItems.list call
# The free quota for one day. Searches have one of their own: https://developers.google.com/youtube/data/getting-started
CAPS = {
    "youtube": ("YOUTUBE_DAILY_QUOTA_CAP", 5000),  # of 10,000 units, for everything but searches
    "youtube_search": ("YOUTUBE_DAILY_SEARCH_CAP", 90),  # of 100 searches
}


class _Channel(Model):
    id: str = Field(pattern=r"^UC[A-Za-z0-9_-]{22}$")
    language: str | None = None
    audience: Audience | None = None


class _Channels(Model):
    channels: list[_Channel]


def reserve_quota(db: sqlite3.Connection, cfg: Config, units: int, provider: str = "youtube") -> bool:
    """Count units before the call. Quota days follow Pacific time."""
    day = cfg.now().astimezone(ZoneInfo("America/Los_Angeles")).date().isoformat()
    cap = cfg.int_env(*CAPS[provider])
    row = db.execute("SELECT units FROM api_quota WHERE provider = ? AND day = ?", (provider, day)).fetchone()
    if (row["units"] if row else 0) + units > cap:
        return False
    db.execute(
        """INSERT INTO api_quota VALUES (?, ?, ?)
           ON CONFLICT(provider, day) DO UPDATE SET units = units + excluded.units""",
        (provider, day, units),
    )
    return True


class YouTubeApiAdapter:
    name = "youtube_api"

    def collect(self, ctx: Context) -> Result:
        key = ctx.cfg.env.get("YOUTUBE_API_KEY", "").strip()
        if not key:
            return Result("skipped", "no key")
        path = ctx.cfg.inputs_dir / "youtube_channels.json"
        channels = _Channels.model_validate_json(path.read_text(encoding="utf-8")).channels if path.exists() else []
        if not channels:
            return Result("skipped", "no channels")
        posts, problems = [], []
        for channel in channels:
            if not reserve_quota(ctx.db, ctx.cfg, UNITS):
                return Result("partial", "daily quota cap reached", posts, extractor=ctx.extractor.name)
            try:
                response = ctx.http.get(
                    URL,
                    params={"part": "snippet", "playlistId": "UU" + channel.id[2:], "maxResults": 50},
                    headers={"X-Goog-Api-Key": key},  # a header, so the key never appears in a URL or log
                )
                if response.status_code != 200:
                    raise FetchError(f"YouTube answered {response.status_code}")
            except SourceBlocked as exc:
                return Result("partial" if posts else "blocked", str(exc), posts, extractor=ctx.extractor.name)
            except FetchError as exc:
                problems.append(str(exc))
                continue
            for item in response.json().get("items", []):
                s = item["snippet"]
                # The same channel may already be known under its @handle from oEmbed.
                known = ctx.db.execute(
                    "SELECT id, url FROM creators WHERE platform = 'youtube' AND name = ?", (s["channelTitle"],)
                ).fetchone()
                home = known["url"] if known else f"https://www.youtube.com/channel/{channel.id}"
                candidates, _ = extract_with_fallback(ctx.extractor, s.get("description", ""))
                posts.append(
                    SourcePost(
                        platform="youtube",
                        url=f"https://www.youtube.com/watch?v={s['resourceId']['videoId']}",
                        title=s["title"][:500],
                        creator=SourceCreator(
                            id=known["id"] if known else None, name=s["channelTitle"], url=home,
                            audience=channel.audience,
                        ),
                        language=channel.language, published_at=s["publishedAt"], checked_at=ctx.cfg.now_iso(),
                        candidates=candidates,
                    )
                )  # fmt: skip
        status = "ok" if not problems else "partial" if posts else "failed"
        return Result(status, "; ".join(problems), posts, extractor=ctx.extractor.name)
