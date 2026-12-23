"""Source adapters. Each returns posts through one interface and cannot break the others."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Protocol

from ..config import Config
from ..db import BEFORE_REELS, backup, transaction
from ..extract import Extractor
from ..http import Http, SourceBlocked
from ..models import Candidate, SourcePost
from ..reels import is_reel, why_not_reel
from ..store import (
    candidate_key,
    canonical_url,
    owner_above,
    post_id,
    post_key,
    stored_link,
    tidy_creators,
    upsert_post,
)  # fmt: skip


@dataclass
class Context:
    cfg: Config
    db: sqlite3.Connection
    http: Http
    extractor: Extractor


@dataclass
class Result:
    """status: ok, skipped, blocked, failed or partial."""

    status: str = "ok"
    detail: str = ""
    posts: list[SourcePost] = field(default_factory=list)
    complete: bool = False  # True: posts of this adapter that are missing here were removed
    kept: set[str] = field(default_factory=set)  # links that could not be checked now, so they stay as they are
    extractor: str = "manual"


class Adapter(Protocol):
    name: str

    def collect(self, ctx: Context) -> Result: ...


def registry() -> list[Adapter]:
    """The sources of a run.

    blog.py, rss.py and youtube_api.py are not listed on purpose: they bring articles and full-length videos,
    and UmaMap shows only reels. Their code stays for the day they are wanted again.
    """
    from .files import CreatorJsonAdapter, SeedsAdapter, UserSubmissionsAdapter
    from .manual_links import ManualLinksAdapter
    from .not_configured import InstagramAdapter, TikTokAdapter

    return [
        SeedsAdapter(), CreatorJsonAdapter(), ManualLinksAdapter(), UserSubmissionsAdapter(),
        InstagramAdapter(), TikTokAdapter(),
    ]  # fmt: skip


def run_all(ctx: Context, adapters: list[Adapter], log: Callable[..., None]) -> list[dict]:
    """Run every adapter. A refusal, crash or bad item in one never stops the others.

    Every post passes here, so this is where anything that is not a reel is left out.
    """
    _remove_not_reels(ctx, log)
    out = []
    for adapter in adapters:
        changed = not_reels = 0
        try:
            found = adapter.collect(ctx)
            reels = [p for p in found.posts if is_reel(p.platform, p.url)]
            not_reels = len(found.posts) - len(reels)
            notes = [f"{why_not_reel(p.url, p.platform)}: {p.url}" for p in found.posts if p not in reels]
            posts, more = _one_entry_each(reels)
            notes += more
            with transaction(ctx.db):
                for post in posts:
                    url, before = canonical_url(post.url), stored_link(ctx.db, post.url)
                    if owner := owner_above(ctx.db, post, adapter.name):
                        notes.append(f"already in {owner}, so this entry is not used: {also(url, before)}")
                    else:
                        if url != before:
                            notes.append(f"the TikTok handle has changed, the new link is used: {also(url, before)}")
                        changed += upsert_post(ctx.db, post, adapter.name, ctx.cfg.now_iso(), found.extractor)
                if found.complete:
                    _remove_missing(ctx.db, adapter.name, {canonical_url(p.url) for p in posts} | found.kept)
            status = "partial" if notes and found.status == "ok" else found.status
            result = replace(
                found, status=status, posts=posts, detail="; ".join(x for x in (found.detail, *notes) if x)
            )
        except SourceBlocked as exc:
            result = Result("blocked", str(exc))
        except Exception as exc:  # noqa: BLE001 - isolation between sources is the point
            result, changed, not_reels = Result("failed", f"{type(exc).__name__}: {str(exc)[:300]}"), 0, 0
        row = {"adapter": adapter.name, "status": result.status, "detail": result.detail,
               "posts": len(result.posts), "changed": changed, "notReels": not_reels}  # fmt: skip
        log("adapter", **row)
        out.append(row)
    with transaction(ctx.db):
        tidy_creators(ctx.db)
    return out


def also(url: str, other: str) -> str:
    """The link, and the other link to the same TikTok video if there is one."""
    return url if url == other else f"{url} (the same video as {other})"


def _one_entry_each(posts: list[SourcePost]) -> tuple[list[SourcePost], list[str]]:
    """One entry for each reel, and a message for everything that is left out.

    A file may list a reel again for each restaurant in it. Those entries are joined.
    """
    first_entry: dict[str, SourcePost] = {}
    restaurants: dict[str, dict[str, Candidate]] = {}
    ids: dict[str, SourcePost] = {}
    notes = []
    for post in posts:
        url, key = canonical_url(post.url), post_key(post.url)
        if post_key((other := ids.setdefault(post_id(post), post)).url) != key:
            owner = canonical_url(other.url)
            notes.append(f"the id {post_id(post)} already belongs to {owner}, so this entry is not used: {url}")
            continue
        first, known = first_entry.setdefault(key, post), restaurants.setdefault(key, {})
        if canonical_url(first.url) != url:
            notes.append(
                f"listed with two TikTok handles, the first link is used: {also(url, canonical_url(first.url))}"
            )
        same = {"url", "candidates", "checked_at"}
        ours, theirs = (p.model_dump(exclude=same, exclude_defaults=True) for p in (first, post))
        differs = [k for k, v in theirs.items() if ours.get(k) != v]
        for c in post.candidates:
            if not c.names():
                what = f"{c.name_en}: nameEn alone is not enough" if c.name_en else "a restaurant without a name"
                notes.append(f"{what}, give nameJa, nameZh or an alias: {url}")
            elif known.setdefault(candidate_key(c), c) != c:
                differs.append(c.names()[0])
        if differs:
            notes.append(f"listed twice with a different {', '.join(differs)}, the first entry is used: {url}")
    joined = [p.model_copy(update={"candidates": list(restaurants[k].values())}) for k, p in first_entry.items()]
    return joined, notes


def _remove_not_reels(ctx: Context, log: Callable[..., None]) -> None:
    """Delete stored articles and full-length videos, also those of adapters that do not run any more.

    Their mentions go with them, and the next resolve step works out every place again without them. Links
    stored with tracking codes go too: the adapter adds the reel again under its clean link. A copy of the
    database is made first and is never rotated away. Without that copy nothing is deleted.
    """
    old = [(r["id"],) for r in ctx.db.execute("SELECT id, platform, url FROM posts").fetchall()
           if not is_reel(r["platform"], r["url"]) or canonical_url(r["url"]) != r["url"]]  # fmt: skip
    if old:
        copy = backup(ctx.cfg, ctx.db, BEFORE_REELS)
        with transaction(ctx.db):
            ctx.db.executemany("DELETE FROM posts WHERE id = ?", old)
        log("not_reels_removed", posts=len(old), backup=copy.name)


def _remove_missing(db: sqlite3.Connection, adapter: str, keep: set[str]) -> None:
    for row in db.execute("SELECT id, url FROM posts WHERE adapter = ?", (adapter,)).fetchall():
        if row["url"] not in keep:
            db.execute("DELETE FROM posts WHERE id = ?", (row["id"],))
