"""Blog articles listed in data/inputs/blogs.json. Only facts are kept, never the article text."""

from __future__ import annotations

from datetime import timedelta
from html.parser import HTMLParser
from urllib.parse import urlsplit

from ..extract import Extractor
from ..extract.rules import RuleExtractor
from ..http import FetchError, RobotsDisallowed, SourceBlocked
from ..models import Candidate, Model, SourceCreator, SourcePost, Url
from ..store import canonical_url
from . import Context, Result

REFETCH_DAYS = 7


class _Blog(Model):
    url: Url
    creator: SourceCreator
    title: str | None = None
    language: str | None = None
    published_at: str | None = None


class _Blogs(Model):
    blogs: list[_Blog]


class _Text(HTMLParser):
    BLOCKS = {"p", "br", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"}
    HIDDEN = {"script", "style", "noscript", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.HIDDEN:
            self.hidden += 1
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.HIDDEN:
            self.hidden = max(0, self.hidden - 1)
        elif tag in self.BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data.replace("\n", " "))


def html_to_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    lines = (" ".join(line.split()) for line in "".join(parser.parts).split("\n"))
    return "\n".join(line for line in lines if line)


def extract_with_fallback(extractor: Extractor, text: str) -> tuple[list[Candidate], str]:
    try:
        return extractor.extract(text), extractor.name
    except (FetchError, SourceBlocked):
        rules = RuleExtractor()
        return rules.extract(text), rules.name


class BlogAdapter:
    name = "blog"

    def collect(self, ctx: Context) -> Result:
        path = ctx.cfg.inputs_dir / "blogs.json"
        blogs = _Blogs.model_validate_json(path.read_text(encoding="utf-8")).blogs if path.exists() else []
        if not blogs:
            return Result("skipped", "no blogs")
        fresh = (ctx.cfg.now() - timedelta(days=REFETCH_DAYS)).isoformat().replace("+00:00", "Z")
        posts, problems, used = [], [], "rules"
        refused: set[str] = set()
        for blog in blogs:
            known = ctx.db.execute(
                "SELECT adapter, checked_at FROM posts WHERE url = ?", (canonical_url(blog.url),)
            ).fetchone()
            if known and (known["adapter"] != self.name or known["checked_at"] > fresh):
                continue
            host = urlsplit(blog.url).netloc.lower()
            if host in refused:
                continue
            try:
                page = ctx.http.get_page(blog.url)
            except RobotsDisallowed as exc:
                problems.append(str(exc))  # about this page only
                continue
            except SourceBlocked as exc:
                problems.append(str(exc))
                refused.add(host)
                continue
            except FetchError as exc:
                problems.append(str(exc))
                continue
            candidates, used = extract_with_fallback(ctx.extractor, html_to_text(page.text))
            posts.append(
                SourcePost(
                    platform="blog", url=blog.url, title=blog.title, creator=blog.creator,
                    language=blog.language, published_at=blog.published_at, checked_at=ctx.cfg.now_iso(),
                    candidates=candidates,
                )
            )  # fmt: skip
        status = "ok" if not problems else "partial" if posts else "blocked"
        return Result(status, "; ".join(problems), posts, extractor=used)
