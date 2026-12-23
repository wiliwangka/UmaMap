"""Only reels are kept: short vertical videos with their own page (task T-9)."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from conftest import LAT, LNG, M, candidate, fake_poi, post
from test_adapters import VIDEO, collect, inputs
from test_findings import BOTH, plain, published, queue, submit
from test_review import SEEDS

from umamap import adapters
from umamap import db as database
from umamap.adapters import Result
from umamap.adapters.files import CreatorJsonAdapter, SeedsAdapter
from umamap.adapters.manual_links import ManualLinksAdapter
from umamap.export import ExportRefused, check
from umamap.models import Candidate, SourcePost
from umamap.oembed import fetch, refresh_youtube
from umamap.reels import is_reel
from umamap.run import resolve, run
from umamap.store import canonical_url, upsert_post

WATCH = "https://www.youtube.com/watch?v=fixture-vid"
TIKTOK = "https://www.tiktok.com/@fixture/video/{}"


class Given:
    def __init__(self, *posts, name="fixture", complete=False):
        self.name, self.posts, self.complete = name, posts, complete

    def collect(self, ctx):
        return Result(posts=[SourcePost.model_validate(p) for p in self.posts], complete=self.complete, detail="note")


def rows(db, sql):
    return [tuple(r) for r in db.execute(sql)]


def data(world):
    return json.loads(world.cfg.dataset_path.read_text())


# ---------------------------------------------------------------- 1. what a reel is


@pytest.mark.parametrize(
    ("platform", "url", "expected"),
    [
        ("tiktok", "https://www.tiktok.com/@a.b_c-d/video/7486023733363100935", True),
        ("tiktok", "https://m.tiktok.com/@a/video/123/?is_from_webapp=1&sender_device=pc", True),
        ("tiktok", "https://www.tiktok.com/@a/photo/123", False),
        ("tiktok", "https://www.tiktok.com/@a", False),
        ("tiktok", "https://www.tiktok.com/video/123", False),
        ("tiktok", "https://vm.tiktok.com/ZMabc12/", False),
        ("tiktok", "https://www.tiktok.com/@a/video/123/more", False),
        ("tiktok", "https://www.tiktok.com/@a/video/abc", False),
        ("youtube", "https://www.youtube.com/shorts/fixture-vid", True),
        ("youtube", "https://youtube.com/shorts/fixture-vid?si=abc&pp=q", True),
        ("youtube", "https://m.youtube.com/shorts/fixture-vid", True),
        ("youtube", WATCH, False),
        ("youtube", "https://youtu.be/fixture-vid", False),
        ("youtube", "https://www.youtube.com/embed/fixture-vid", False),
        ("youtube", "https://www.youtube.com/live/fixture-vid", False),
        ("youtube", "https://www.youtube.com/shorts/short", False),
        ("youtube", "https://www.youtube.com/@fixture/shorts", False),
        ("youtube", "https://www.youtube.com/watch?v=x#/shorts/fixture-vid", False),
        ("instagram", "https://www.instagram.com/reel/AbC-1_/?igsh=xyz", True),
        ("instagram", "https://instagram.com/reels/AbC-1_", True),
        ("instagram", "https://www.instagram.com/p/AbC-1_/", False),
        ("instagram", "https://www.instagram.com/reels/audio/123/", False),
        ("instagram", "https://www.instagram.com/kakutei/reels/", False),
        ("facebook", "https://www.facebook.com/reel/123?mibextid=z", True),
        ("facebook", "https://m.facebook.com/reel/123/", True),
        ("facebook", "https://www.facebook.com/share/r/1AbC/", True),
        ("facebook", "https://www.facebook.com/share/v/1AbC/", False),
        ("facebook", "https://www.facebook.com/share/p/1AbC/", False),
        ("facebook", "https://www.facebook.com/watch/?v=123", False),
        ("facebook", "https://www.facebook.com/kakutei/videos/123/", False),
        ("facebook", "https://www.facebook.com/reel/kakutei", False),
        # The platform must be the one of the link, and the host must be exactly that site.
        ("tiktok", "https://www.instagram.com/reel/AbC/", False),
        ("blog", "https://www.tiktok.com/@a/video/123", False),
        ("tiktok", "https://www.tiktok.com.evil.example/@a/video/123", False),
        ("tiktok", "https://eviltiktok.com/@a/video/123", False),
        ("tiktok", "https://user:pass@www.tiktok.com/@a/video/123", False),
        ("tiktok", "https://[broken/@a/video/123", False),
        ("blog", "https://blog.example/reel/123", False),
        ("official", "https://kakutei.example/", False),
        ("threads", "https://www.threads.net/@a/post/AbC", False),
        ("xiaohongshu", "https://www.xiaohongshu.com/explore/123", False),
        # A visitor's post is stored as "user"; what counts is the link.
        ("user", "https://www.instagram.com/reel/AbC/", True),
        ("user", "https://visitor.example/reel/1", False),
        ("user", WATCH, False),
    ],
)
def test_1_which_links_are_reels(platform, url, expected):
    assert is_reel(platform, url) is expected


# ---------------------------------------------------------------- 2. one link for each reel


@pytest.mark.parametrize(
    ("given", "stored"),
    [
        ("https://youtube.com/shorts/fixture-vid?si=abc", VIDEO),
        ("http://m.youtube.com/shorts/fixture-vid/?pp=q#x", VIDEO),
        ("https://youtu.be/fixture-vid?si=abc", WATCH),
        ("https://www.tiktok.com/@Fixture/video/12?is_from_webapp=1&sender_device=pc", TIKTOK.format(12)),
        ("https://m.tiktok.com/@fixture/video/12/", TIKTOK.format(12)),
        ("https://instagram.com/reels/AbC?igsh=x", "https://www.instagram.com/reel/AbC/"),
        ("https://www.instagram.com/reel/AbC/", "https://www.instagram.com/reel/AbC/"),
        ("https://m.facebook.com/reel/12/?fs=e", "https://www.facebook.com/reel/12"),
        ("https://www.facebook.com/share/r/1AbC?mibextid=z", "https://www.facebook.com/share/r/1AbC/"),
        ("https://Blog.example/Page?id=3#top", "https://blog.example/Page?id=3"),  # an article may need its query
    ],
)
def test_2_the_stored_link(given, stored):
    assert canonical_url(given) == stored
    assert canonical_url(stored) == stored


@pytest.mark.parametrize("urls", [(VIDEO, WATCH), (WATCH, VIDEO)])
def test_2_a_short_given_in_both_forms_is_one_post(world, urls):
    world.seed(*(post(n, [candidate()], platform="youtube", url=u) for n, u in enumerate(urls)))
    db, out = collect(world, SeedsAdapter())
    assert rows(db, "SELECT id, url FROM posts") == [("yt-fixture-vid", VIDEO)]
    assert rows(db, "SELECT COUNT(*) FROM mentions") == [(1,)]
    assert out["seeds"]["status"] == "partial" and f"not a reel: {WATCH}" in out["seeds"]["detail"]


@pytest.mark.parametrize("owner", ["seeds", "manual_links", "youtube_api"])
def test_2_a_stored_watch_link_becomes_the_short(world, owner):
    """Also when the adapter that stored it comes before the one that brings the Short."""
    db = database.connect(world.cfg)
    old = SourcePost.model_validate(post(1, [candidate()], platform="youtube", url=WATCH, title="Old"))
    upsert_post(db, old, owner, world.cfg.now_iso())
    db, _ = collect(world, Given(post(1, [candidate()], platform="youtube", url=VIDEO), name="manual_links"))
    assert rows(db, "SELECT id, url, adapter FROM posts") == [("yt-fixture-vid", VIDEO, "manual_links")]


# ---------------------------------------------------------------- 3. the gate


def test_3_posts_that_are_not_reels_are_counted_and_not_stored(world):
    others = [
        post(1, [candidate()], platform="blog"),
        post(2, [candidate()], platform="official"),
        post(3, [candidate()], platform="youtube", url=WATCH),
        post(4, [candidate()], url="https://www.tiktok.com/@fixture/photo/4"),
    ]
    kept = [post(n, [candidate()], platform=p) for n, p in enumerate(("tiktok", "youtube", "instagram", "facebook"), 5)]
    db, out = collect(world, Given(*others, *kept))
    row = out["fixture"]
    assert (row["posts"], row["changed"], row["notReels"]) == (4, 4, 4)
    assert row["status"] == "partial" and row["detail"].startswith("note; ")
    assert all(f"not a reel: {p['url']}" in row["detail"] for p in others)
    assert {u for (u,) in rows(db, "SELECT url FROM posts")} == {p["url"] for p in kept}
    assert rows(db, "SELECT COUNT(*) FROM mentions") == [(4,)]


def test_3_a_reel_only_source_reports_as_before(world):
    _, out = collect(world, Given(post(1, [candidate()])))
    assert (out["fixture"]["detail"], out["fixture"]["notReels"]) == ("note", 0)


def test_3_tracking_codes_are_not_stored(world):
    world.seed(
        post(1, [], url=TIKTOK.format(1) + "?is_from_webapp=1&sender_device=pc"),
        post(2, [], platform="instagram", url="https://www.instagram.com/reel/AbC/?igsh=xyz"),
        post(3, [], platform="youtube", url=VIDEO + "?si=abc&pp=q"),
    )
    db, _ = collect(world, SeedsAdapter())
    assert not [u for (u,) in rows(db, "SELECT url FROM posts") if "?" in u]
    _, out = collect(world, SeedsAdapter())  # the clean link is known, so nothing is stored or removed again
    assert out["seeds"]["changed"] == 0 and len(rows(db, "SELECT id FROM posts")) == 3


def test_3_a_stored_reel_link_with_codes_is_not_kept_twice(world):
    db = database.connect(world.cfg)
    given = post(1, [], url=TIKTOK.format(1)) | {"id": None}
    reel = SourcePost.model_validate(given)
    upsert_post(db, reel, "manual_links", world.cfg.now_iso())
    db.execute("UPDATE posts SET id = 'fixture-old', url = url || '?is_from_webapp=1'")
    db, _ = collect(world, Given(given, name="manual_links"))
    assert rows(db, "SELECT url FROM posts") == [(TIKTOK.format(1),)]


def test_3_a_visitor_can_send_a_reel_but_not_an_article(world):
    submit(world, 1)
    submit(world, 2)
    path = world.cfg.submissions_dir / "2.json"
    path.write_text(path.read_text().replace("https://www.tiktok.com/@visitor/video/902", "https://visitor.example/2"))
    run(world.cfg, world.http, only=BOTH)
    db = database.connect(world.cfg)
    assert rows(db, "SELECT platform, url FROM posts") == [("user", "https://www.tiktok.com/@visitor/video/901")]
    assert list(queue(world).values()) == [["user_submission_only"]]


@pytest.mark.parametrize(
    "bad",
    [
        {"platform": "blog", "url": "https://blog.example/1"},
        {"platform": "youtube", "url": WATCH},
        {"platform": "instagram", "url": "https://www.tiktok.com/@a/video/1"},
        {"url": "https://www.tiktok.com/@a/photo/1"},
    ],
)
def test_3_export_refuses_a_post_that_is_not_a_reel(world, bad):
    world.seed(post(1, [candidate()]))
    run(world.cfg, world.http, only=SEEDS)
    good = data(world)
    check(good, allow_fixtures=True)
    good["posts"][0] |= bad
    with pytest.raises(ExportRefused, match="fixture-post-1: not a reel"):
        check(good, allow_fixtures=True)


# ---------------------------------------------------------------- 4. which adapters run


def test_4_article_and_long_video_sources_do_not_run(world):
    names = {a.name for a in adapters.registry()}
    assert names == {"seeds", "creator_json", "manual_links", "user_submissions", "instagram", "tiktok"}
    creator = {"id": "fixture-c", "name": "C"}
    inputs(world, "blogs.json", {"blogs": [{"url": "https://blog.example/1", "creator": creator}]})
    inputs(world, "feeds.json", {"feeds": [{"url": "https://feed.example/rss", "creator": creator}]})
    inputs(world, "youtube_channels.json", {"channels": [{"id": "UC" + "a" * 22}]})
    world.cfg.env = {"YOUTUBE_API_KEY": "secret-key"}
    collect(world, *adapters.registry())
    assert world.requests == []


# ---------------------------------------------------------------- 5. portrait or landscape


def answer(width=113, height=200, title="Title", **extra):
    body = {"title": title, "author_name": "Channel", "author_url": "https://www.youtube.com/@fixture"}
    sizes = {k: v for k, v in (("width", width), ("height", height)) if v is not None}
    return lambda r: httpx.Response(200, json=body | sizes | extra)


@pytest.mark.parametrize(
    ("width", "height", "expected"),
    [
        (113, 200, True),
        (200, 113, False),
        (200, 200, None),  # a square Short exists, so this proves nothing
        (None, 200, None),
        (200, None, None),
        (None, None, None),
        ("100%", "100%", None),
        ("200", "113", None),
        (True, False, None),
        (0, 0, None),
        (200, 0, None),
    ],
)
def test_5_fetch_tells_whether_the_video_is_portrait(world, width, height, expected):
    world.routes["www.youtube.com"] = answer(width, height)
    assert fetch(world.http, "youtube", VIDEO)["portrait"] is expected


def refreshed(world, db, day, **sizes):
    world.cfg.now = lambda: datetime(2026, 12, day, tzinfo=UTC)
    world.routes["www.youtube.com"] = answer(**sizes)
    return refresh_youtube(db, world.http, world.cfg)


def test_5_a_landscape_video_is_hidden_and_asked_again_later(world):
    world.seed(post(1, [], platform="youtube", url=VIDEO))
    db, _ = collect(world, SeedsAdapter())
    state = "SELECT available, embeddable, title FROM posts"
    out = refreshed(world, db, 1, width=200, height=113)
    assert (out["hidden"], out["landscape"], out["refreshed"], out["error"]) == (1, 1, 0, None)
    assert rows(db, state) == [(0, 0, None)]
    assert [r.url.params["url"] for r in world.requests] == [VIDEO]  # a watch link would always be landscape
    collect(world, SeedsAdapter())  # the seed does not bring it back
    assert rows(db, state) == [(0, 0, None)]
    assert refreshed(world, db, 5)["due"] == 0
    out = refreshed(world, db, 9, width=200, height=113)
    assert (out["due"], out["hidden"], out["landscape"]) == (1, 0, 1) and rows(db, state) == [(0, 0, None)]
    assert refreshed(world, db, 20)["refreshed"] == 1 and rows(db, state) == [(1, 1, "Title")]


def test_5_hiding_a_landscape_video_clears_what_was_known(world):
    world.seed(
        post(1, [], platform="youtube", url=VIDEO, title="Old", embeddable=True, checkedAt="2026-10-01T00:00:00Z")
    )
    db, _ = collect(world, SeedsAdapter())
    db.execute("UPDATE posts SET unavailable_day = '2026-11-30'")
    refreshed(world, db, 1, width=200, height=113)
    sql = "SELECT available, embeddable, title, unavailable_day FROM posts"
    assert rows(db, sql) == [(0, 0, None, None)]


@pytest.mark.parametrize("sizes", [{"width": None}, {"height": None}, {"width": None, "height": None}, {"width": 200}])
def test_5_without_a_clear_answer_nothing_is_hidden(world, sizes):
    world.seed(post(1, [], platform="youtube", url=VIDEO))
    db, _ = collect(world, SeedsAdapter())
    out = refreshed(world, db, 1, **sizes)
    assert (out["refreshed"], out["hidden"]) == (1, 0)
    assert rows(db, "SELECT available, title FROM posts") == [(1, "Title")]


def test_5_a_place_known_only_from_a_landscape_video_is_not_published(world):
    world.seed(post(1, [candidate()], platform="youtube", url=VIDEO))
    world.routes["www.youtube.com"] = answer(200, 113)
    assert run(world.cfg, world.http, only=SEEDS)["status"] == "ok"
    assert published(world) == {}


# ---------------------------------------------------------------- 6. the date inside a TikTok id


def tiktok_id(year, month=1, day=1, hour=0, minute=0):
    return (int(datetime(year, month, day, hour, minute, tzinfo=UTC).timestamp()) << 32) + 12345


@pytest.mark.parametrize(
    ("video", "stated", "expected"),
    [
        (7486023733363100935, None, "2025-03-26"),
        (tiktok_id(2026, 5, 1, 23, 59), None, "2026-05-01"),  # UTC, not the date in Japan
        (tiktok_id(2016), None, "2016-01-01"),
        (tiktok_id(2016) - (1 << 32), None, None),  # one second before 2016
        (tiktok_id(2026, 12, 22, 12, 0), None, "2026-12-22"),
        (tiktok_id(2026, 12, 22, 12, 1), None, None),  # a minute from now
        (12345, None, None),
        (10**40, None, None),
        (tiktok_id(2026, 5, 1), "2026-04-30", "2026-04-30"),  # what the source says wins
    ],
)
def test_6_the_date_comes_from_the_id_when_none_is_given(world, video, stated, expected):
    world.seed(post(1, [], url=TIKTOK.format(video), publishedAt=stated))
    db, _ = collect(world, SeedsAdapter())
    assert rows(db, "SELECT published_at FROM posts") == [(expected,)]


def test_6_only_tiktok_ids_hold_a_date(world):
    number = tiktok_id(2026, 5, 1)
    world.seed(post(1, [], platform="facebook", url=f"https://www.facebook.com/reel/{number}"))
    db, _ = collect(world, SeedsAdapter())
    assert rows(db, "SELECT published_at FROM posts") == [(None,)]


def test_6_the_derived_date_is_published_and_counts_as_recent(world):
    world.seed(post(1, [candidate()], url=TIKTOK.format(tiktok_id(2026, 12, 1))))
    run(world.cfg, world.http, only=SEEDS)
    assert [p["publishedAt"] for p in data(world)["posts"]] == ["2026-12-01"]
    assert {"code": "recent", "value": 21} in published(world)["fixture-kakutei"]["ranking"]["reasons"]


# ---------------------------------------------------------------- 7. English names


@pytest.mark.parametrize(
    ("osm", "ours", "expected", "source"),
    [
        ({"name__en": "Kakutei OSM"}, "Kakutei", "Kakutei OSM", "osm:node/1"),
        ({}, "Kakutei", "Kakutei", "post:fixture-post-1"),
        ({"name__en": "Kakutei OSM"}, None, "Kakutei OSM", "osm:node/1"),
        ({}, None, None, None),
    ],
)
def test_7_english_name(world, osm, ours, expected, source):
    world.osm([fake_poi(1, "架空亭", **osm)])
    world.seed(post(1, [candidate(nameEn=ours)]))
    run(world.cfg, world.http, only=SEEDS)
    assert published(world)["fixture-kakutei"]["nameEn"] == expected
    found = rows(database.connect(world.cfg), "SELECT source FROM provenance WHERE field = 'name_en'")
    assert found == ([(source,)] if source else [])


def test_7_the_english_name_is_no_evidence_for_a_match(world):
    world.osm([fake_poi(1, "Kakutei", name__en="Kakutei")])
    world.seed(post(1, [candidate("別の亭", nameEn="Kakutei")]))
    run(world.cfg, world.http, only=SEEDS)
    assert published(world) == {} and list(queue(world).values()) == [["no_osm_match"]]


# ---------------------------------------------------------------- 8. the branch belongs in branchJa


def creator_file(world, *posts):
    inputs(world, "x.json", {})  # creates the folder
    folder = world.cfg.inputs_dir / "creators"
    folder.mkdir()
    (folder / "f.json").write_text(json.dumps({"collection": "c", "posts": list(posts)}, ensure_ascii=False))


@pytest.mark.parametrize("source", ["seeds", "creator_json", "manual_links"])
@pytest.mark.parametrize("name", ["架空亭 仮町店", "架空亭本店", "架空亭 支店", "架空亭分店", "架空商店"])
def test_8_a_branch_inside_the_name_is_refused(world, source, name):
    good, bad = candidate(), candidate(name, "4-5-6")
    if source == "seeds":
        world.seed(post(1, [bad, good]))
        adapter = SeedsAdapter()
    elif source == "creator_json":
        creator_file(world, post(1, [bad, good]))
        adapter = CreatorJsonAdapter()
    else:
        world.routes["www.youtube.com"] = answer()
        inputs(world, "manual_links.json", {"links": [{"url": VIDEO, "candidates": [bad, good]}]})
        adapter = ManualLinksAdapter()
    db, out = collect(world, adapter)
    assert out[source]["status"] == "partial"
    assert f"{name}: put the branch in branchJa" in out[source]["detail"]
    # Only that restaurant is left out; the rest of the file is used.
    assert [json.loads(x)["nameJa"] for (x,) in rows(db, "SELECT extracted_json FROM mentions")] == ["架空亭"]


@pytest.mark.parametrize(
    "fine",
    [
        {"name": "架空亭", "branchJa": "仮町店"},
        {"name": "架空亭 仮町店", "branchJa": "仮町店"},
        {"name": "架空商店", "singleBranch": True},
        {"name": "架空店舗"},
        {"name": None, "nameZh": "架空亭 仮町店"},
    ],
)
def test_8_other_names_are_accepted(world, fine):
    world.seed(post(1, [candidate(**fine)]))
    db, out = collect(world, SeedsAdapter())
    assert out["seeds"]["status"] == "ok" and rows(db, "SELECT COUNT(*) FROM mentions") == [(1,)]


def test_8_single_branch_must_be_true(world):
    world.seed(post(1, [candidate("架空商店", singleBranch=False)]))
    _, out = collect(world, SeedsAdapter())
    assert "branchJa" in out["seeds"]["detail"]


def test_8_a_refused_name_does_not_keep_removed_posts(world):
    """The file was read in full, so a post that is no longer in it still goes."""
    world.seed(post(1, [candidate()]), post(2, [candidate()]))
    collect(world, SeedsAdapter())
    world.seed(post(1, [candidate("架空亭 仮町店")]))
    db, _ = collect(world, SeedsAdapter())
    assert rows(db, "SELECT id FROM posts") == [("fixture-post-1",)]


def test_8_does_not_apply_to_visitors(world):
    submit(world, name="架空亭 仮町店")
    db, out = collect(world, *BOTH)
    assert out["user_submissions"]["status"] == "ok" and rows(db, "SELECT COUNT(*) FROM mentions") == [(1,)]


# ---------------------------------------------------------------- 11. reels that a person opened

BY_HAND = {
    "checkedAt": "2026-12-20T00:00:00Z",
    "creator": {"name": "Creator", "url": "https://www.instagram.com/fixture"},
}
INSTAGRAM, FACEBOOK = "https://www.instagram.com/reel/AbC/", "https://www.facebook.com/reel/12"


def link(world, url, **extra):
    inputs(world, "manual_links.json", {"links": [{"url": url, "candidates": [candidate()]} | extra]})
    db, out = collect(world, ManualLinksAdapter())
    return db, out["manual_links"]


@pytest.mark.parametrize("url", [INSTAGRAM, FACEBOOK, "https://www.facebook.com/share/r/1AbC/"])
def test_11_instagram_and_facebook_need_a_person(world, url):
    db, out = link(world, url + "?igsh=x", **BY_HAND)
    assert (out["status"], out["changed"], world.requests) == ("ok", 1, [])
    sql = "SELECT p.url, p.title, p.checked_at, p.embeddable, c.name, c.url FROM posts p JOIN creators c"
    assert rows(db, sql) == [(url, None, BY_HAND["checkedAt"], 0, "Creator", BY_HAND["creator"]["url"])]


@pytest.mark.parametrize(
    ("on_link", "on_creator", "stored"),
    [("japan", None, "japan"), (None, "taiwan", "taiwan"), ("japan", "taiwan", "japan"), (None, None, None)],
)
def test_11_the_audience_may_be_given_in_either_place(world, on_link, on_creator, stored):
    creator = BY_HAND["creator"] | {"audience": on_creator}
    db, _ = link(world, INSTAGRAM, **BY_HAND | {"audience": on_link, "creator": creator})
    assert rows(db, "SELECT audience FROM creators") == [(stored,)]


@pytest.mark.parametrize(
    "missing",
    [
        {"checkedAt": None},
        {"creator": None},
        {"creator": {"name": "Creator"}},
        {"creator": {"url": "https://www.instagram.com/fixture"}},
    ],
)
@pytest.mark.parametrize("url", [INSTAGRAM, FACEBOOK, TIKTOK.format(1)])
def test_11_without_date_or_creator_it_is_refused(world, url, missing):
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(200, json={"html": "<iframe></iframe>"})
    db, out = link(world, url, **BY_HAND | missing)
    assert out["status"] == "partial" and "checkedAt" in out["detail"] and "creator" in out["detail"]
    assert rows(db, "SELECT id FROM posts") == []


EMPTY = httpx.Response(200, json={"type": "video", "html": "<iframe></iframe>"})  # TikTok's current answer


@pytest.mark.parametrize("reply", [EMPTY, httpx.Response(429), httpx.Response(503)])
def test_11_tiktok_uses_the_person_when_oembed_says_nothing(world, reply):
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(reply.status_code, content=reply.content)
    db, out = link(world, TIKTOK.format(1), **BY_HAND)
    assert (out["status"], out["changed"]) == ("ok", 1)
    assert rows(db, "SELECT name FROM creators") == [("Creator",)]
    assert {r.url.host for r in world.requests} == {"www.tiktok.com"}


def test_11_tiktok_oembed_wins_when_it_answers(world):
    world.routes["www.tiktok.com"] = answer(None, None, author_url="https://www.tiktok.com/@fixture")
    db, _ = link(world, TIKTOK.format(1), **BY_HAND)
    assert rows(db, "SELECT p.title, c.name FROM posts p JOIN creators c") == [("Title", "Channel")]


def test_11_a_person_does_not_overrule_a_removed_video(world):
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(404)
    db, out = link(world, TIKTOK.format(1), **BY_HAND)
    assert out["status"] == "partial" and rows(db, "SELECT id FROM posts") == []


def test_11_youtube_is_always_checked_by_oembed(world):
    world.routes["www.youtube.com"] = lambda r: httpx.Response(200, json={})
    db, out = link(world, VIDEO, **BY_HAND)
    assert out["status"] == "partial" and rows(db, "SELECT id FROM posts") == []


def test_11_a_landscape_youtube_video_is_refused(world):
    world.routes["www.youtube.com"] = answer(200, 113)
    db, out = link(world, VIDEO)
    assert "landscape" in out["detail"] and rows(db, "SELECT id FROM posts") == []


@pytest.mark.parametrize("url", [WATCH, "https://blog.example/1", "https://www.instagram.com/p/AbC/"])
def test_11_other_links_are_refused_without_a_request(world, url):
    db, out = link(world, url, **BY_HAND)
    assert out["status"] == "partial" and "not a reel" in out["detail"] and url in out["detail"]
    assert world.requests == [] and rows(db, "SELECT id FROM posts") == []


def test_11_a_refusal_by_one_platform_does_not_stop_the_others(world):
    world.routes["www.youtube.com"] = lambda r: httpx.Response(429)
    urls = [VIDEO, "https://www.youtube.com/shorts/fixture-v01", INSTAGRAM, FACEBOOK]
    inputs(world, "manual_links.json", {"links": [{"url": u} | BY_HAND for u in urls]})
    db, out = collect(world, ManualLinksAdapter())
    assert {u for (u,) in rows(db, "SELECT url FROM posts")} == {INSTAGRAM, FACEBOOK}
    assert len(world.requests) == 1 and "429" in out["manual_links"]["detail"]


# ---------------------------------------------------------------- the change from articles to reels


def test_a_database_of_articles_and_long_videos_becomes_reels_only(world):
    """Three places are published from articles and watch links; then the seeds hold one reel about the first."""
    world.places |= {"4-5-6": (LAT + 600 * M, LNG), "7-8-9": (LAT - 600 * M, LNG)}
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本軒", 600), fake_poi(3, "仮名屋", -600)])
    facts = {"openingHours": "Mo-Su 11:00-22:00", "price": {"minJpy": 900}, "dishes": [{"nameJa": "架空麺"}],
             "website": "https://kakutei.example/", "nameZh": "架空亭拉麵"}  # fmt: skip
    second = candidate("見本軒", "4-5-6", restaurantSlug="fixture-mihonken")
    third = candidate("仮名屋", "7-8-9", restaurantSlug="fixture-kanaya")
    old = [
        ("seeds", post(1, [candidate(**facts), second], platform="blog")),
        ("blog", post(2, [candidate(**facts)], platform="blog")),
        ("rss", post(3, [second], platform="blog")),
        ("youtube_api", post(4, [candidate(**facts), third], platform="youtube", url=WATCH, title="Long")),
        ("seeds", post(5, [candidate()], platform="official")),
    ]
    db = database.connect(world.cfg)
    for owner, p in old:
        assert upsert_post(db, SourcePost.model_validate(p), owner, world.cfg.now_iso())
    resolve(db, world.cfg, world.http, lambda *a, **k: None)
    before = rows(db, "SELECT id, price_min FROM branches WHERE status = 'published' ORDER BY id")
    assert before == [("fixture-kakutei", 900), ("fixture-kanaya", None), ("fixture-mihonken", None)]
    db.close()

    # The id returns only to a place that is certainly the same: singleBranch or a branchSlug says so.
    world.seed(post(9, [candidate(singleBranch=True)]))
    out = run(world.cfg, world.http, only=adapters.registry())
    assert out["status"] == "ok" and out["export"]["branches"] == 1
    db = database.connect(world.cfg)
    assert rows(db, "SELECT id FROM posts") == [("fixture-post-9",)]
    assert rows(db, "SELECT DISTINCT post_id FROM mentions") == [("fixture-post-9",)]
    assert rows(db, "SELECT id FROM branches") == [("fixture-kakutei",)]
    assert rows(db, "SELECT * FROM branch_dishes") == []
    assert rows(db, "SELECT * FROM opening_hours WHERE osm IS NOT NULL OR last_order IS NOT NULL") == []
    sources = {s for (s,) in rows(db, "SELECT source FROM provenance") if s.startswith("post:")}
    assert sources == {"post:fixture-post-9"}
    (branch,) = data(world)["branches"]
    empty = ("price", "openingHours", "website", "nameZh")
    assert [branch[k] for k in empty] == [None] * 4 and branch["dishes"] == []
    assert [m["postId"] for m in branch["mentions"]] == ["fixture-post-9"]
    assert branch["ranking"]["reasons"][0] == {"code": "single_source", "value": 1}
    log = (world.cfg.logs_dir / "umamap-2026-12-22.jsonl").read_text()
    assert '"event": "not_reels_removed", "posts": 5' in log


def test_old_posts_go_even_when_the_new_file_is_broken(world):
    db = database.connect(world.cfg)
    upsert_post(db, SourcePost.model_validate(post(1, [plain()], platform="blog")), "seeds", world.cfg.now_iso())
    (world.cfg.seeds_dir / "bad.json").write_text("{")
    _, out = collect(world, SeedsAdapter())
    assert out["seeds"]["status"] == "failed" and rows(db, "SELECT id FROM posts") == []


def test_ids_stay_when_only_a_new_field_exists():
    """An unused name_en must not change what is stored, or every approval would need a new look."""
    c = Candidate(name_ja="架空亭")
    assert c.model_dump(by_alias=True, mode="json", exclude_defaults=True) == {"nameJa": "架空亭"}
