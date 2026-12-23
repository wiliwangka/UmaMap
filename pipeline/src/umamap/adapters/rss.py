"""RSS and Atom feeds listed in data/inputs/feeds.json. Used to discover posts, not to copy them."""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime
from email.utils import parsedate_to_datetime

from pydantic import ValidationError

from ..http import FetchError, SourceBlocked
from ..models import Model, SourceCreator, SourcePost, Url
from . import Context, Result
from .blog import extract_with_fallback, html_to_text

ATOM = "{http://www.w3.org/2005/Atom}"


class _Feed(Model):
    url: Url
    creator: SourceCreator
    language: str | None = None


class _Feeds(Model):
    feeds: list[_Feed]


def _date(text: str | None) -> str | None:
    if not text:
        return None
    try:
        return parsedate_to_datetime(text).date().isoformat()
    except (ValueError, TypeError):
        try:
            return datetime.fromisoformat(text.strip()).date().isoformat()
        except ValueError:
            return None


def parse_feed(xml: str) -> list[dict]:
    if "<!DOCTYPE" in xml or "<!ENTITY" in xml:
        raise FetchError("feed contains a DTD")  # protects against entity expansion
    try:
        root = ET.fromstring(xml)  # noqa: S314 - DTDs are rejected above
    except ET.ParseError as exc:
        raise FetchError("feed is not valid XML") from exc
    out = []
    for item in root.iter("item"):
        content = item.findtext("{http://purl.org/rss/1.0/modules/content/}encoded")
        out.append({"url": item.findtext("link"), "title": item.findtext("title"),
                    "date": _date(item.findtext("pubDate")),
                    "body": content or item.findtext("description")})  # fmt: skip
    for entry in root.iter(f"{ATOM}entry"):
        links = [x for x in entry.iter(f"{ATOM}link") if x.get("rel", "alternate") == "alternate"]
        out.append(
            {
                "url": links[0].get("href") if links else None,
                "title": entry.findtext(f"{ATOM}title"),
                "date": _date(entry.findtext(f"{ATOM}published")),
                "body": entry.findtext(f"{ATOM}content"),
            }
        )
    return out


class RssAdapter:
    name = "rss"

    def collect(self, ctx: Context) -> Result:
        path = ctx.cfg.inputs_dir / "feeds.json"
        feeds = _Feeds.model_validate_json(path.read_text(encoding="utf-8")).feeds if path.exists() else []
        if not feeds:
            return Result("skipped", "no feeds")
        posts, problems, used = [], [], "rules"
        for feed in feeds:
            try:
                entries = parse_feed(ctx.http.get_page(feed.url).text)
            except (FetchError, SourceBlocked) as exc:
                problems.append(str(exc))  # each feed is its own source
                continue
            for e in entries[:50]:
                candidates, used = extract_with_fallback(ctx.extractor, html_to_text(e["body"] or ""))
                try:
                    posts.append(
                        SourcePost(
                            platform="blog", url=(e["url"] or "").strip(), title=(e["title"] or "")[:500] or None,
                            creator=feed.creator, language=feed.language, published_at=e["date"],
                            checked_at=ctx.cfg.now_iso(), candidates=candidates,
                        )
                    )  # fmt: skip
                except ValidationError:
                    problems.append("skipped an entry without a usable link")
        return Result("partial" if problems else "ok", "; ".join(dict.fromkeys(problems)), posts, extractor=used)
