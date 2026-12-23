"""What counts as a reel: a short vertical video with its own page. Nothing else is stored or published."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from urllib.parse import urlsplit

# platform, host, path, and the one form in which the link is stored: without tracking codes.
_REELS = [
    ("tiktok", "tiktok.com", r"/(@[\w.-]+/video/\d+)/?", "https://www.tiktok.com/{}"),
    ("youtube", "youtube.com", r"/(shorts/[\w-]{11})/?", "https://www.youtube.com/{}"),
    ("instagram", "instagram.com", r"/reels?/([\w-]+)/?", "https://www.instagram.com/reel/{}/"),
    # /share/reel/ is a short link: its code is not the one of the reel.
    ("instagram", "instagram.com", r"/(?!share/)[\w.]+/reel/([\w-]+)/?", "https://www.instagram.com/reel/{}/"),
    ("facebook", "facebook.com", r"/(reel/\d+)/?", "https://www.facebook.com/{}"),
    ("facebook", "facebook.com", r"/(share/r/[\w-]+)/?", "https://www.facebook.com/{}/"),
]
_SHORT_LINK = re.compile(r"(?:v[mt]\.tiktok\.com|tiktok\.com/t|fb\.watch|instagram\.com/share)/.+", re.IGNORECASE)
TIKTOK_IDS_FROM = datetime(2016, 1, 1, tzinfo=UTC)  # TikTok started in 2016, so an older date is not a date


def _read(url: str) -> tuple[str, str] | None:
    """(platform, stored link) of a reel, or None."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return None
    host = parts.netloc.lower().removeprefix("www.").removeprefix("m.")
    for platform, site, path, stored in _REELS:
        found = re.fullmatch(path, parts.path, re.ASCII) if host == site else None
        if found:
            # TikTok handles are not case-sensitive. The codes of the other platforms are.
            return platform, stored.format(found[1].lower() if platform == "tiktok" else found[1])
    return None


def reel_platform(url: str) -> str | None:
    found = _read(url)
    return found[0] if found else None


def reel_link(url: str) -> str | None:
    found = _read(url)
    return found[1] if found else None


def reel_key(url: str) -> str | None:
    """What identifies a reel. TikTok finds a video by its number, whatever handle the link has."""
    link = reel_link(url)
    return f"tiktok-{link.rsplit('/', 1)[1]}" if link and reel_platform(url) == "tiktok" else link


def is_reel(platform: str, url: str) -> bool:
    """Posts sent in by visitors have the platform "user". There the link alone decides."""
    found = reel_platform(url)
    return found is not None and platform in (found, "user")


def why_not_reel(url: str, platform: str | None = None) -> str:
    """The reason to show next to a link that `is_reel` refuses."""
    if _SHORT_LINK.match(re.sub(r"^https?://(?:www\.|m\.)?", "", url, flags=re.IGNORECASE)):
        return "a short link, open it and paste the full link"
    found = reel_platform(url)
    return f"a link to {found}, not to {platform}" if found and platform else "not a reel"


def tiktok_date(url: str, now_iso: str) -> str | None:
    """The upload date (UTC) of a TikTok video, derived from its id. TikTok does not state it.

    The upper 32 bits of the id are the time of creation in Unix seconds. This is an observation, not a
    documented rule, so a date that cannot be true is ignored.
    """
    if reel_platform(url) != "tiktok":
        return None
    seconds = int(reel_link(url).rsplit("/", 1)[1]) >> 32
    if not TIKTOK_IDS_FROM.timestamp() <= seconds <= datetime.fromisoformat(now_iso).timestamp():
        return None
    return datetime.fromtimestamp(seconds, UTC).date().isoformat()
