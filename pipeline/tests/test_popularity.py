"""Views and likes: how they are fetched, how they order reels, and when they are forgotten."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
from conftest import candidate, post

from umamap import db as database
from umamap.export import build
from umamap.popularity import update
from umamap.run import run

ENV = {"YOUTUBE_API_KEY": "k", "INSTAGRAM_ACCESS_TOKEN": "secret-token", "INSTAGRAM_ACCOUNT_ID": "1"}


@pytest.fixture
def db(world):
    """Two Shorts, two Instagram reels and a TikTok about one place. The later number is the newer reel."""
    world.cfg = replace(world.cfg, env=ENV)
    here = [candidate()]
    insta = {"name": "someone", "url": "https://www.instagram.com/someone/"}
    world.seed(
        post(1, here, "tiktok", publishedAt="2026-12-09"),
        post(2, here, "youtube", publishedAt="2026-12-02", title="old"),
        post(3, here, "youtube", publishedAt="2026-12-03", title="old"),
        post(4, here, "instagram", publishedAt="2026-12-04", creator=insta),
        post(5, here, "instagram", publishedAt="2026-12-05", creator=insta),
    )

    def oembed(request):
        n = request.url.params["url"][-2:]
        return httpx.Response(200, json={
            "title": "old", "author_name": f"Channel {n}", "author_url": f"https://www.youtube.com/@c{n}",
            "width": 113, "height": 200,
        })  # fmt: skip

    world.routes["www.youtube.com"] = oembed
    assert run(world.cfg, world.http)["status"] == "ok"
    db = database.connect(world.cfg)
    yield db
    db.close()


def order(db, cfg):
    data = build(db, cfg)
    return [m["postId"] for m in data["branches"][0]["mentions"]], data


def youtube(views, left_out=()):
    def answer(request):
        assert request.headers["X-Goog-Api-Key"] == "k"
        ids = [i for i in request.url.params["id"].split(",") if i not in left_out]
        return httpx.Response(200, json={"items": [
            {"id": i, "snippet": {"title": f"new {i}", "channelTitle": "New name"}, "statistics": views.get(i, {})}
            for i in ids
        ]})  # fmt: skip

    return answer


def instagram(views, usage=1):
    def answer(request):
        assert "secret-token" not in str(request.url) and request.headers["Authorization"] == "Bearer secret-token"
        data = [{"permalink": f"https://www.instagram.com/reel/fixture-{n}/"} | v for n, v in views.items()]
        return httpx.Response(
            200, json={"business_discovery": {"media": {"data": data}}},
            headers={"x-app-usage": json.dumps({"call_count": usage})},
        )  # fmt: skip

    return answer


def shorts(db):
    return [
        r[0].rsplit("/", 1)[1]
        for r in db.execute("SELECT url FROM posts WHERE platform='youtube' ORDER BY published_at")
    ]


def test_each_platform_is_ordered_by_its_own_views(world, db):
    a, b = shorts(db)
    world.routes["www.googleapis.com"] = youtube(
        {a: {"viewCount": "900", "likeCount": "1"}, b: {"viewCount": "20", "likeCount": "19"}}
    )
    world.routes["graph.facebook.com"] = instagram(
        {4: {"view_count": 5_000, "like_count": 2}, 5: {"like_count": 9_999}}
    )
    newest_first, before = order(db, world.cfg)
    assert before["popularityCheckedAt"] is None
    out = update(db, world.cfg, world.http_once)
    assert out["status"] == "ok" and out["youtube"]["updated"] == 2 and out["instagram"]["updated"] == 2
    got, data = order(db, world.cfg)
    urls = {p["id"]: p["url"] for p in data["posts"]}
    assert [urls[i].rstrip("/")[-2:] for i in got] == ["02", "03", "-4", "-5", "/1"]
    assert sorted(got) == sorted(newest_first) and got != newest_first
    assert data["popularityCheckedAt"] == world.cfg.now_iso()
    assert "900" not in json.dumps(data["posts"]) and "viewCount" not in json.dumps(data)
    titles = {p["title"] for p in data["posts"] if p["platform"] == "youtube"}
    assert titles == {f"new {a}", f"new {b}"}
    assert {c["name"] for c in data["creators"] if c["platform"] == "youtube"} == {"New name"}


def test_numbers_are_forgotten_after_30_days_and_are_not_in_backups(world, db):
    world.routes["www.googleapis.com"] = youtube({})
    world.routes["graph.facebook.com"] = instagram({4: {"view_count": 1}})
    update(db, world.cfg, world.http_once)
    assert db.execute("SELECT COUNT(*) FROM reel_popularity").fetchone()[0] == 3
    copy = database.sqlite3.connect(database.backup(world.cfg, db))
    assert copy.execute("SELECT COUNT(*) FROM reel_popularity").fetchone()[0] == 0
    assert {r[0] for r in copy.execute("SELECT title FROM posts WHERE platform = 'youtube'")} == {None}
    assert {r[0] for r in copy.execute("SELECT name FROM creators WHERE platform = 'youtube'")} == {None}
    copy.close()
    later = world.cfg.now() + timedelta(days=31)
    world.cfg = replace(world.cfg, now=lambda: later)
    assert order(db, world.cfg)[1]["popularityCheckedAt"] is None
    run(world.cfg, world.http)
    assert db.execute("SELECT COUNT(*) FROM reel_popularity").fetchone()[0] == 0


def test_a_video_that_youtube_no_longer_lists_is_asked_about_again(world, db):
    a, _ = shorts(db)
    world.routes["www.googleapis.com"] = youtube({}, left_out=[a])
    world.routes["graph.facebook.com"] = instagram({})
    assert update(db, world.cfg, world.http_once)["youtube"]["missing"] == 1
    row = db.execute("SELECT * FROM posts WHERE url LIKE ?", (f"%{a}",)).fetchone()
    assert row["metadata_checked_at"] is None and row["title"] is None and row["available"] == 1


def test_it_stops_at_the_limits_and_works_without_keys(world, db):
    world.routes["www.googleapis.com"] = lambda r: httpx.Response(
        403, json={"error": {"errors": [{"reason": "quotaExceeded"}]}}
    )
    world.routes["graph.facebook.com"] = instagram({}, usage=80)
    out = update(db, world.cfg, world.http_once)
    assert out["status"] == "partial" and "quotaExceeded" in out["youtube"]["error"]
    assert "80%" in out["instagram"]["error"]
    world.cfg = replace(world.cfg, env={})
    out = update(db, world.cfg, world.http_once)
    assert "not set" in out["youtube"]["error"] and "not set" in out["instagram"]["error"]


def test_our_own_quota_cap_is_kept(world, db):
    world.cfg = replace(world.cfg, env=ENV | {"YOUTUBE_DAILY_QUOTA_CAP": "0"})
    world.routes["graph.facebook.com"] = instagram({})
    asked = len(world.requests)
    out = update(db, world.cfg, world.http_once)["youtube"]
    assert "quota cap" in out["error"] and out["updated"] == 0
    assert not [r for r in world.requests[asked:] if r.url.host == "www.googleapis.com"]


def test_a_reel_sent_in_by_a_visitor_is_ordered_by_its_link(world, db):
    world.routes["www.googleapis.com"] = youtube({})
    world.routes["graph.facebook.com"] = instagram({4: {"view_count": 1}, 5: {"view_count": 2}})
    db.execute("UPDATE posts SET platform = 'user' WHERE url LIKE '%fixture-5/'")
    assert update(db, world.cfg, world.http_once)["instagram"]["updated"] == 2
    got, data = order(db, world.cfg)
    urls = {p["id"]: p["url"] for p in data["posts"]}
    assert [urls[i].rstrip("/")[-2:] for i in got][2:] == ["-5", "-4", "/1"]


def test_numbers_older_than_20_days_do_not_order_an_export(world, db):
    world.routes["www.googleapis.com"] = youtube({})
    world.routes["graph.facebook.com"] = instagram({4: {"view_count": 1}})
    update(db, world.cfg, world.http_once)
    db.execute("UPDATE reel_popularity SET checked_at = '2026-11-28T00:00:00Z' WHERE url LIKE '%instagram%'")
    assert order(db, world.cfg)[1]["popularityCheckedAt"] == world.cfg.now_iso()


def test_instagram_reads_further_pages_and_starts_with_who_waited_longest(world, db):
    world.routes["www.googleapis.com"] = youtube({})
    other = {"id": "other", "name": "other", "url": "https://www.instagram.com/other/"}
    db.execute(
        "INSERT INTO creators(id, name, platform, url) VALUES ('other', 'other', 'instagram', ?)", (other["url"],)
    )
    db.execute("UPDATE posts SET creator_id = 'other' WHERE url LIKE '%fixture-5/'")
    asked = []

    def answer(request):
        fields = request.url.params["fields"]
        user = "other" if "(other)" in fields else "someone"
        asked.append((user, "after" in fields))
        n, more = (5, True) if user == "other" else (4, False)
        if more and "after" not in fields:
            media = {"data": ["junk"], "paging": {"cursors": {"after": "abc"}}}
        else:
            media = {"data": [{"permalink": f"https://www.instagram.com/reel/fixture-{n}/", "view_count": 1}]}
        return httpx.Response(200, json={"business_discovery": {"media": media}})

    world.routes["graph.facebook.com"] = answer
    db.execute("INSERT INTO instagram_tries VALUES ('someone', '2026-12-20T00:00:00Z')")
    assert update(db, world.cfg, world.http_once)["instagram"]["updated"] == 2
    assert asked == [("other", False), ("other", True), ("someone", False)]


@pytest.mark.parametrize(("code", "said"), [(10, "code 10"), (200, "code 200"), (100, "no creator"), (1, "code 1")])
def test_instagram_problems_are_reported(world, db, code, said):
    world.routes["www.googleapis.com"] = youtube({})
    world.routes["graph.facebook.com"] = lambda r: httpx.Response(400, json={"error": {"code": code}})
    out = update(db, world.cfg, world.http_once)
    assert out["status"] == "partial" and said in out["instagram"]["error"]


def test_accounts_that_fail_do_not_block_the_others(world, db):
    world.routes["www.googleapis.com"] = youtube({})
    for n in range(4):
        db.execute("INSERT INTO creators(id, name, platform, url) VALUES (?, 'x', 'instagram', ?)",
                   (f"bad{n}", f"https://www.instagram.com/bad{n}/"))  # fmt: skip
        db.execute("INSERT INTO posts SELECT ?, platform, ?, title, ?, language, published_at, checked_at, NULL, NULL,"
                   " 0, 1, adapter, content_hash, NULL FROM posts WHERE url LIKE '%fixture-4/'",
                   (f"bad-{n}", f"https://www.instagram.com/reel/bad-{n}/", f"bad{n}"))  # fmt: skip

    def answer(request):
        if "(bad" in request.url.params["fields"]:
            return httpx.Response(400, json={"error": {"code": 1}})
        return instagram({4: {"view_count": 1}, 5: {"view_count": 2}})(request)

    world.routes["graph.facebook.com"] = answer
    assert update(db, world.cfg, world.http_once)["instagram"]["updated"] == 0
    later = world.cfg.now() + timedelta(hours=1)
    world.cfg = replace(world.cfg, now=lambda: later)
    assert update(db, world.cfg, world.http_once)["instagram"]["updated"] == 2


def test_a_short_sent_in_by_a_visitor_keeps_its_creator(world, db):
    a, _ = shorts(db)
    world.routes["www.googleapis.com"] = youtube({a: {"viewCount": "7"}})
    world.routes["graph.facebook.com"] = instagram({})
    db.execute("INSERT INTO creators(id, name, platform) VALUES ('user-submissions', 'visitors', 'user')")
    db.execute(
        "UPDATE posts SET platform = 'user', title = NULL, creator_id = 'user-submissions' WHERE url LIKE ?", (f"%{a}",)
    )
    update(db, world.cfg, world.http_once)
    assert db.execute("SELECT name FROM creators WHERE id = 'user-submissions'").fetchone()[0] == "visitors"
    row = db.execute(
        "SELECT p.title, n.views FROM posts p JOIN reel_popularity n ON n.url = p.url WHERE p.url LIKE ?", (f"%{a}",)
    )
    assert tuple(row.fetchone()) == (None, 7)


def test_instagram_stops_behind_the_oldest_reel_that_is_needed(world, db):
    world.routes["www.googleapis.com"] = youtube({})
    asked = []

    def answer(request):
        asked.append(1)
        day = ("2026-12-05", "2026-12-04", "2026-12-01", "2026-11-01")[len(asked) - 1]
        item = {"permalink": "https://www.instagram.com/reel/another/", "timestamp": f"{day}T10:00:00+0000"}
        media = {"data": [item], "paging": {"cursors": {"after": "abc"}}}
        return httpx.Response(200, json={"business_discovery": {"media": media}})

    world.routes["graph.facebook.com"] = answer
    assert update(db, world.cfg, world.http_once)["instagram"]["updated"] == 0
    assert len(asked) == 3  # the needed reels are of 4 and 5 December
