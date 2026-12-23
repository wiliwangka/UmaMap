"""Writes source items (creators, posts, mentions) to SQLite."""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from urllib.parse import parse_qs, urlsplit, urlunsplit

from .models import Candidate, SourcePost
from .normalize import name_key, parse_address
from .reels import reel_key, reel_link, reel_platform, tiktok_date

# Who may replace a post that another adapter already stored. Hand-checked data wins.
ADAPTER_PRIORITY = {"seeds": 5, "creator_json": 4, "manual_links": 3, "blog": 2, "youtube_api": 1, "rss": 1}
ASKS_OEMBED = {"manual_links"}  # adapters that store a Short only after YouTube has answered about it
_HANDLES = {  # the part of a creator link that names the creator. Anything else, such as a code, stays as it is
    "tiktok.com": r"/(@[\w.-]+)(?:/.*)?",
    "instagram.com": r"/(?!share/)([\w.]+)(?:/(?:reels|tagged|reel/[\w-]+))?",
    "facebook.com": r"/([\w.-]+)(?:/reels)?",
}
_MADE_ID = re.compile(r"[a-z]+-[0-9a-f]{12}")  # an id from creator_id(), not one chosen by a person


def short_hash(*parts: str) -> str:
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()[:12]


def youtube_id(url: str) -> str | None:
    parts = urlsplit(url)
    host = parts.netloc.lower().removeprefix("www.").removeprefix("m.")
    video = None
    if host == "youtu.be":
        video = parts.path.strip("/").split("/")[0]
    elif host == "youtube.com":
        if parts.path == "/watch":
            video = parse_qs(parts.query).get("v", [None])[0]
        elif parts.path.startswith(("/shorts/", "/embed/", "/live/")):
            video = parts.path.split("/")[2]
    ok = video and len(video) == 11 and video.replace("-", "").replace("_", "").isalnum()
    return video if ok else None


def canonical_url(url: str) -> str:
    """One URL per post, so the same video found twice is stored once. A Short keeps its /shorts/ form."""
    reel = reel_link(url)
    if reel:
        return reel
    video = youtube_id(url)
    if video:
        return f"https://www.youtube.com/watch?v={video}"
    parts = urlsplit(url)
    return parts._replace(netloc=parts.netloc.lower(), fragment="").geturl()


def post_key(url: str) -> str:
    """The same for every link to one post."""
    return reel_key(url) or canonical_url(url)


def post_id(post: SourcePost) -> str:
    video = youtube_id(post.url)
    if video:
        return f"yt-{video}"
    number = post_key(post.url) if reel_platform(post.url) == "tiktok" else None
    return post.id or number or f"{post.platform}-{short_hash(canonical_url(post.url))}"


def creator_url(url: str) -> str:
    """One link per creator, however it was typed. It decides who is who, so it is what gets stored."""
    parts = urlsplit(url)
    host, path, query = parts.netloc.lower(), parts.path.rstrip("/"), parts.query
    site = host.removeprefix("www.").removeprefix("m.")
    if site in ("tiktok.com", "youtube.com", "instagram.com", "facebook.com"):
        host = f"www.{site}"
        handle = re.fullmatch(_HANDLES[site], path, re.ASCII) if site in _HANDLES else None
        if handle:
            path = f"/{handle[1].lower()}"
        # A Facebook profile without a name is known only by its number.
        number = parse_qs(query).get("id") if site == "facebook.com" and path == "/profile.php" else None
        query = f"id={number[0]}" if number else ""
    return urlunsplit(("https", host, path, query, ""))


def _creator_link(post: SourcePost) -> str | None:
    if post.creator.url:
        return creator_url(post.creator.url)
    reel = reel_link(post.url) if post.platform == "tiktok" else None
    return reel.split("/video/")[0] if reel else None  # a TikTok link names its creator


def made_id(platform: str, key: str) -> str:
    return f"{platform}-{short_hash(key)}"


def creator_id(post: SourcePost) -> str:
    """A name alone does not say who it is: two channels can have the same one. Then every post stands alone."""
    return post.creator.id or made_id(post.platform, _creator_link(post) or post_id(post))


def candidate_key(c: Candidate) -> str:
    address = parse_address(c.address) if c.address else None
    names = "|".join(name_key(n) for n in c.names()[:1])
    return short_hash(names, name_key(c.branch_ja or ""), address.key if address else c.address or "")


def stored_link(db: sqlite3.Connection, url: str) -> str:
    """The link under which this post is stored. A TikTok video may be there with another handle."""
    url = canonical_url(url)
    if reel_platform(url) == "tiktok" and not db.execute("SELECT 1 FROM posts WHERE url = ?", (url,)).fetchone():
        number = url.rsplit("/", 1)[1]
        found = db.execute(
            "SELECT url FROM posts WHERE url LIKE 'https://www.tiktok.com/@%/video/' || ?", (number,)
        ).fetchone()
        return found["url"] if found else url
    return url


def _stored(db: sqlite3.Connection, post: SourcePost) -> sqlite3.Row | None:
    found = db.execute("SELECT * FROM posts WHERE url = ?", (stored_link(db, post.url),)).fetchone()
    return found or db.execute("SELECT * FROM posts WHERE id = ?", (post_id(post),)).fetchone()


def owner_above(db: sqlite3.Connection, post: SourcePost, adapter: str) -> str | None:
    """The other adapter whose entry for this post is used instead."""
    found = _stored(db, post)
    if found is None or found["adapter"] == adapter:
        return None
    rank, owner_rank = (ADAPTER_PRIORITY.get(a, 0) for a in (adapter, found["adapter"]))
    return found["adapter"] if rank <= owner_rank else None


def set_visible(db: sqlite3.Connection, url: str, visible: bool) -> None:
    """Hide a post that the platform says is gone, or show it again."""
    if visible:
        db.execute("UPDATE posts SET available = 1, unavailable_day = NULL WHERE url = ?", (url,))
    else:
        db.execute("UPDATE posts SET available = 0, embeddable = 0, title = NULL WHERE url = ?", (url,))


def set_channel(db: sqlite3.Connection, post: sqlite3.Row, name: str, author_url: str, now_iso: str) -> None:
    """Store what YouTube says about whose video this is. Its link decides, not the name or link in our file.

    An id that a person chose stays, and `tidy_creators` joins the other rows with the same link to it.
    """
    link = creator_url(author_url)
    old = db.execute("SELECT * FROM creators WHERE id = ?", (post["creator_id"],)).fetchone()
    cid = made_id("youtube", link) if _MADE_ID.fullmatch(old["id"]) else old["id"]
    db.execute(
        """INSERT INTO creators(id, name, platform, url, audience, metadata_checked_at)
           VALUES (?,?,'youtube',?,?,?) ON CONFLICT(id) DO UPDATE SET
             name = excluded.name, url = excluded.url, audience = COALESCE(audience, excluded.audience),
             metadata_checked_at = excluded.metadata_checked_at WHERE platform = 'youtube'""",
        (cid, name, link, old["audience"], now_iso),
    )
    db.execute("UPDATE posts SET creator_id = ? WHERE id = ?", (cid, post["id"]))


def waits_for_youtube(creator: sqlite3.Row) -> bool:
    """Whether only our file says whose Short it is. YouTube's answer gives the row a link."""
    return creator["platform"] == "youtube" and not creator["url"] and bool(_MADE_ID.fullmatch(creator["id"]))


def tidy_creators(db: sqlite3.Connection) -> None:
    """One row for each creator: rows of a platform with the same link are joined, and rows without posts go."""
    twins = db.execute(
        "SELECT platform, url FROM creators WHERE url IS NOT NULL GROUP BY platform, url HAVING COUNT(*) > 1"
    ).fetchall()
    for twin in twins:
        found = db.execute(
            """SELECT id, id IN (SELECT creator_id FROM posts) AS used FROM creators
               WHERE platform = ? AND url = ?""",
            tuple(twin),
        ).fetchall()
        # An id that is in use comes first, then one that a person chose.
        found.sort(key=lambda r: (not r["used"], _MADE_ID.fullmatch(r["id"]) is not None, r["id"]))
        keep, *others = [r["id"] for r in found]
        for other in others:
            pair = {"keep": keep, "other": other}
            db.execute(
                """UPDATE creators SET (name, metadata_checked_at) =
                     (SELECT name, metadata_checked_at FROM creators WHERE id = :other)
                   WHERE id = :keep AND COALESCE(metadata_checked_at, '') <
                     (SELECT COALESCE(metadata_checked_at, '') FROM creators WHERE id = :other)""",
                pair,
            )
            db.execute(
                """UPDATE creators SET audience = COALESCE(audience, (SELECT audience FROM creators WHERE id = :other))
                   WHERE id = :keep""",
                pair,
            )
            db.execute("UPDATE posts SET creator_id = :keep WHERE creator_id = :other", pair)
            db.execute("DELETE FROM creators WHERE id = ?", (other,))
    db.execute("DELETE FROM creators WHERE id NOT IN (SELECT creator_id FROM posts)")


def upsert_post(
    db: sqlite3.Connection, post: SourcePost, adapter: str, now_iso: str, extractor: str = "manual"
) -> bool:
    """Store one post with all its candidates. Returns False when nothing changed."""
    url = canonical_url(post.url)
    checked = post.checked_at or now_iso
    body = json.dumps(post.model_dump(by_alias=True, mode="json", exclude={"checked_at"}), ensure_ascii=False)
    digest = hashlib.sha256(body.encode()).hexdigest()
    if owner_above(db, post, adapter):
        return False
    existing = _stored(db, post)
    pid = existing["id"] if existing else post_id(post)
    same_owner = existing is not None and existing["adapter"] == adapter
    if same_owner and existing["content_hash"] == digest and existing["checked_at"] >= checked:
        return False
    cid, home = creator_id(post), _creator_link(post)
    embeddable = post.embeddable
    if post.platform == "youtube":
        # Only YouTube's own answer makes a Short embeddable. Until then the refresh asks, so that a landscape
        # video is found even if our file has a title for it.
        embeddable = embeddable and adapter in ASKS_OEMBED
        if existing and existing["embeddable"]:  # YouTube has already said whose video this is
            cid = post.creator.id or existing["creator_id"]
            home = db.execute("SELECT url FROM creators WHERE id = ?", (existing["creator_id"],)).fetchone()["url"]
    # Without a title or name there is no metadata yet, and the next oEmbed refresh fetches it.
    waits = post.platform == "youtube"
    creator_checked = None if waits and not post.creator.name else checked
    post_checked = None if waits and not post.title else checked
    published = post.published_at or tiktok_date(url, now_iso)  # derived from the id when the source gives no date
    newer = "excluded.metadata_checked_at > COALESCE({t}.metadata_checked_at, '')"
    latest = "NULLIF(MAX(COALESCE(excluded.metadata_checked_at, ''), COALESCE({t}.metadata_checked_at, '')), '')"
    db.execute(
        f"""INSERT INTO creators(id, name, platform, url, audience, metadata_checked_at)
            VALUES (?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
              name = CASE WHEN {newer.format(t="creators")} THEN excluded.name ELSE name END,
              url = COALESCE(excluded.url, url), audience = COALESCE(excluded.audience, audience),
              metadata_checked_at = {latest.format(t="creators")}""",  # noqa: S608 - constants only
        (cid, post.creator.name, post.platform, home, post.creator.audience, creator_checked),
    )
    db.execute(
        f"""INSERT INTO posts(id, platform, url, title, creator_id, language, published_at, checked_at,
                              metadata_checked_at, embeddable, adapter, content_hash)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
              title = CASE WHEN {newer.format(t="posts")} THEN excluded.title ELSE title END,
              embeddable = CASE WHEN {newer.format(t="posts")} THEN excluded.embeddable ELSE embeddable END,
              url = excluded.url, creator_id = excluded.creator_id,
              language = COALESCE(excluded.language, language),
              published_at = COALESCE(excluded.published_at, published_at),
              checked_at = MAX(excluded.checked_at, checked_at),
              metadata_checked_at = {latest.format(t="posts")},
              platform = excluded.platform, adapter = excluded.adapter,
              content_hash = excluded.content_hash""",  # noqa: S608 - constants only
        (pid, post.platform, url, post.title, cid, post.language, published, checked, post_checked,
         int(embeddable), adapter, digest),
    )  # fmt: skip
    keep = []
    for candidate in post.candidates:
        key = candidate_key(candidate)
        keep.append(key)
        extracted = json.dumps(candidate.model_dump(by_alias=True, mode="json", exclude_defaults=True),
                               ensure_ascii=False, sort_keys=True)  # fmt: skip
        db.execute(
            """INSERT INTO mentions(id, post_id, candidate_key, timestamp_seconds, extracted_json, extractor)
               VALUES (?,?,?,?,?,?) ON CONFLICT(post_id, candidate_key) DO UPDATE SET
                 timestamp_seconds = excluded.timestamp_seconds, extracted_json = excluded.extracted_json,
                 extractor = excluded.extractor""",
            (f"{pid}-{key}", pid, key, candidate.timestamp_seconds, extracted, extractor),
        )
    marks = ",".join("?" * len(keep))
    db.execute(
        f"DELETE FROM mentions WHERE post_id = ? AND candidate_key NOT IN ({marks})"  # noqa: S608
        if keep else "DELETE FROM mentions WHERE post_id = ?",
        (pid, *keep),
    )  # fmt: skip
    return True
