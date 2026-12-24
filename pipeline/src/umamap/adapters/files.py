"""Adapters that read local JSON files: seeds, creator-provided data and user submissions."""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import Field, ValidationError

from ..config import json_files
from ..models import Candidate, Model, SourceCollection, SourceCreator, SourcePost, Url
from ..normalize import TRADES
from ..store import canonical_url
from . import Context, Result


def split_names(candidates: list[Candidate]) -> tuple[list[Candidate], list[str]]:
    """The usable candidates, and a message for each one whose name seems to end in a branch.

    In a file written by hand the branch belongs in branchJa. Then nothing has to read it out of the name.
    singleBranch is for a name that only one shop has, like a 商店 without branches. 紫金飯店 does not need it, but
    焼肉店 only describes a shop, like 専門店.
    """
    good, refused = [], []
    for c in candidates:
        name = c.name_ja or ""
        whole = name.endswith(TRADES) and not name.endswith("焼肉店")
        if name.endswith("店") and not whole and not c.branch_ja and c.single_branch is not True:
            refused.append(
                f"{c.name_ja}: put the branch in branchJa. If there is only one shop of that name, "
                "give singleBranch true instead"
            )
        else:
            good.append(c)
    return good, refused


def _named_only(post: SourcePost) -> bool:
    """TikTok links name the creator and YouTube is asked. Nobody can say who is behind a name on the other two."""
    return post.platform in ("instagram", "facebook") and not (post.creator.url or post.creator.id)


def _read_collections(files: list[Path], empty: str) -> Result:
    if not files:
        return Result("skipped", empty)
    posts, unreadable, refused = [], [], []
    for path in files:
        try:
            found = SourceCollection.model_validate_json(path.read_text(encoding="utf-8")).posts
        except (ValidationError, UnicodeDecodeError) as exc:
            unreadable.append(f"{path.name}: {str(exc).splitlines()[0]}")
            continue
        for post in found:
            post.candidates, messages = split_names(post.candidates)
            refused += [f"{path.name}: {m}" for m in messages]
        refused += [
            f"{path.name}: give creator.url or creator.id, a name alone does not say who it is: {p.url}"
            for p in found
            if _named_only(p)
        ]
        posts += [p for p in found if not _named_only(p)]
    problems = unreadable + refused
    status = "ok" if not problems else "partial" if posts else "failed"
    return Result(status, "; ".join(problems) or f"{len(files)} files", posts, complete=not unreadable)


class SeedsAdapter:
    name = "seeds"

    def collect(self, ctx: Context) -> Result:
        return _read_collections(json_files(ctx.cfg.seeds_dir), "no seed files")


class CreatorJsonAdapter:
    """Files a creator gave us, in the same format as the seeds: data/inputs/creators/*.json."""

    name = "creator_json"

    def collect(self, ctx: Context) -> Result:
        return _read_collections(json_files(ctx.cfg.inputs_dir / "creators"), "no creator files")


class _Submission(Model):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,64}$")
    received_at: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}T[\d:]+Z$")
    url: Url
    restaurant: Candidate


class UserSubmissionsAdapter:
    """data/work/user_submissions/*.json. URLs are stored, never fetched, and always need review."""

    name = "user_submissions"

    def collect(self, ctx: Context) -> Result:
        files = json_files(ctx.cfg.submissions_dir)
        if not files:
            return Result("skipped", "no submissions")
        by_url: dict[str, SourcePost] = {}
        bad = 0
        for path in files:
            try:
                s = _Submission.model_validate_json(path.read_text(encoding="utf-8"))
            except (ValidationError, UnicodeDecodeError):
                bad += 1
                continue
            ctx.db.execute(
                "INSERT OR IGNORE INTO user_submissions VALUES (?,?,?,'received')",
                (s.id, s.received_at, json.dumps(s.model_dump(by_alias=True, mode="json"), ensure_ascii=False)),
            )
            # Slugs decide public ids, so a visitor may not choose them.
            restaurant = s.restaurant.model_copy(update={"restaurant_slug": None, "branch_slug": None})
            post = by_url.setdefault(
                canonical_url(s.url),
                SourcePost(
                    platform="user",
                    url=s.url,
                    creator=SourceCreator(id="user-submissions", name="使用者投稿"),
                    checked_at=s.received_at,
                ),
            )
            post.candidates.append(restaurant)
        posts = list(by_url.values())
        return Result("partial" if bad else "ok", f"{bad} invalid files" if bad else "", posts)
