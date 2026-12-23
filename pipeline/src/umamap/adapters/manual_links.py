"""Reels the owner adds by hand in data/inputs/manual_links.json.

YouTube and TikTok are asked through oEmbed. Instagram and Facebook cannot be asked without a key, and TikTok
often answers without a title or creator. For these three an entry can give `checkedAt`, when a person last
opened the link, and `creator` with name and url. That is used when the platform says nothing.

A reel that is taken out of the file is removed. A reel that could not be checked stays as it is stored.
"""

from __future__ import annotations

from datetime import timedelta

from pydantic import Field

from ..http import FetchError, SourceBlocked
from ..models import Audience, Candidate, Model, SourceCreator, SourcePost, Url
from ..oembed import ENDPOINTS, REFRESH_AFTER_DAYS, Asker, Unavailable
from ..reels import reel_platform, why_not_reel
from ..store import ADAPTER_PRIORITY, canonical_url, set_visible, stored_link
from . import Context, Result, also
from .files import split_names


class _Link(Model):
    url: Url
    language: str | None = None
    audience: Audience | None = None
    creator: SourceCreator | None = None
    checked_at: str | None = Field(default=None, pattern=r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
    candidates: list[Candidate] = []


class _Links(Model):
    links: list[_Link]


class ManualLinksAdapter:
    name = "manual_links"

    def collect(self, ctx: Context) -> Result:
        path = ctx.cfg.inputs_dir / "manual_links.json"
        if not path.exists():
            return Result("skipped", "no file")
        links = _Links.model_validate_json(path.read_text(encoding="utf-8")).links
        if not links:
            return Result("skipped", "no links", complete=True)
        old = (ctx.cfg.now() - timedelta(days=REFRESH_AFTER_DAYS)).isoformat().replace("+00:00", "Z")
        asker = Asker(ctx.http)
        posts, problems = [], []
        kept: set[str] = set()
        for link in links:
            platform = reel_platform(link.url)
            if not platform:
                problems.append(f"{why_not_reel(link.url)}: {link.url}")
                continue
            url, here = canonical_url(link.url), stored_link(ctx.db, link.url)
            stored = ctx.db.execute(
                """SELECT p.*, c.name, c.url AS home FROM posts p JOIN creators c ON c.id = p.creator_id
                   WHERE p.url = ?""",
                (here,),
            ).fetchone()
            if stored and ADAPTER_PRIORITY.get(stored["adapter"], 0) > ADAPTER_PRIORITY[self.name]:
                problems.append(f"already in {stored['adapter']}, so this entry is not used: {also(url, here)}")
                continue
            candidates, messages = split_names(link.candidates)
            problems += messages
            by_hand = link.checked_at and link.creator and link.creator.name and link.creator.url
            meta, reason = None, "cannot be asked without a key"
            if (
                stored and here == url and stored["title"] and stored["name"]
                and (platform == "youtube" or stored["metadata_checked_at"] >= old)  # YouTube has its own refresh
            ):  # fmt: skip
                meta = stored["title"], stored["name"], stored["home"], stored["metadata_checked_at"]
            elif platform != "youtube" and by_hand and stored and stored["checked_at"] == link.checked_at:
                if not stored["available"]:  # the platform said so after the person had opened it
                    problems.append(f"unavailable, open it again and change checkedAt if it is back: {url}")
                    kept.add(here)
                    continue
            elif platform in ENDPOINTS:
                try:
                    answer = asker.ask(platform, url)
                except Unavailable as exc:
                    problems.append(f"unavailable, {exc}: {url}")
                    kept.add(here)
                    # A refusal can be about us. A YouTube video is hidden by the refresh, on the second day.
                    if platform != "youtube" and not exc.refused:
                        set_visible(ctx.db, here, False)
                        if link.checked_at:  # this look came before TikTok's answer, so it does not undo it
                            ctx.db.execute("UPDATE posts SET checked_at = ? WHERE url = ?", (link.checked_at, here))
                    continue
                except (FetchError, SourceBlocked) as exc:
                    reason = str(exc)
                    kept.add(here)
                else:
                    if answer["portrait"] is False:
                        problems.append(f"a landscape video, not a reel: {url}")
                        continue
                    meta = answer["title"], answer["author"], answer["author_url"], ctx.cfg.now_iso()
                    set_visible(ctx.db, here, True)
            if meta:
                title, name, home, at = meta
                creator = SourceCreator(name=name, url=home, audience=link.audience)
            elif platform == "youtube":
                problems.append(f"{reason}: {url}")
                continue
            elif by_hand:
                title, at = None, link.checked_at
                creator = link.creator.model_copy(update={"audience": link.audience or link.creator.audience})
                set_visible(ctx.db, here, True)
            else:
                problems.append(f"{reason}; open it and add checkedAt and creator (name, url): {url}")
                continue
            posts.append(
                SourcePost(
                    platform=platform, url=url, title=title, language=link.language, checked_at=at, creator=creator,
                    embeddable=meta is not None, candidates=candidates,
                )
            )  # fmt: skip
        status = "partial" if problems else "ok"
        return Result(status, "; ".join(problems), posts, complete=True, kept=kept)
