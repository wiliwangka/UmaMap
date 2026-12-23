"""Regression tests for the minor findings of the last review of the change to reels (items 1 to 7)."""

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from conftest import candidate, fake_poi, post
from test_adapters import collect
from test_area import HERE, answers, fictional_area, video  # noqa: F401 - this fixture applies here too
from test_area import go as area_go
from test_findings import plain, published
from test_findings2 import approve
from test_findings3 import CHANNEL, SHORT, by, command, manual, names, youtube  # noqa: F401 - a fixture too
from test_reels import BY_HAND, FACEBOOK, INSTAGRAM, creator_file, data, rows
from test_review import FIELDS, SEEDS, Page

from umamap import area
from umamap import db as database
from umamap.adapters.files import CreatorJsonAdapter, SeedsAdapter, UserSubmissionsAdapter
from umamap.models import SourcePost
from umamap.run import run
from umamap.store import creator_url, tidy_creators, upsert_post

OLD, NEW = (f"https://www.tiktok.com/@{name}/video/7000000000000000001" for name in ("fixture.old", "fixture.new"))
NUMBER = "tiktok-7000000000000000001"


def down(request):
    return httpx.Response(503)


def tiktok(url, **extra):
    """A TikTok seed as the owner writes it: no id, and the creator with the link of the profile."""
    creator = {"name": "Fixture", "url": url.split("/video/")[0]}
    return post(1, [candidate()], url=url, id=None, creator=creator) | extra


def store(world, body, adapter="seeds", **columns):
    """Put a post in the database as an earlier version did."""
    db = database.connect(world.cfg)
    upsert_post(db, SourcePost.model_validate(body), adapter, world.cfg.now_iso())
    db.close()


def visitor(world, url):
    """A visitor sends in this link."""
    folder = world.cfg.submissions_dir
    folder.mkdir(parents=True, exist_ok=True)
    body = {"id": "fixture-1", "receivedAt": "2026-12-20T00:00:00Z", "url": url, "restaurant": plain()}
    (folder / "1.json").write_text(json.dumps(body, ensure_ascii=False))


# ---------------------------------------------------------------- 1. a TikTok video is its number


@pytest.mark.parametrize("first", [OLD, NEW])
def test_1_one_video_under_two_handles_in_one_file(world, first):
    second = NEW if first == OLD else OLD
    other = candidate("見本軒", "4-5-6", restaurantSlug="fixture-mihonken")
    world.seed(tiktok(first), tiktok(second) | {"candidates": [other]})
    db, out = collect(world, SeedsAdapter())
    assert rows(db, "SELECT id, url FROM posts") == [(NUMBER, first)]
    assert rows(db, "SELECT url FROM creators") == [(first.split("/video/")[0],)]
    assert len(rows(db, "SELECT id FROM mentions")) == 2
    assert out["seeds"]["status"] == "partial" and first in out["seeds"]["detail"] and second in out["seeds"]["detail"]


def test_1_a_renamed_creator_keeps_the_post_and_the_new_link_is_published(world):
    world.seed(tiktok(OLD))
    run(world.cfg, world.http, only=SEEDS)
    world.seed(tiktok(NEW))
    out = run(world.cfg, world.http, only=SEEDS)
    assert [(p["id"], p["url"]) for p in data(world)["posts"]] == [(NUMBER, NEW)]
    assert [c["url"] for c in data(world)["creators"]] == [NEW.split("/video/")[0]]
    assert OLD in out["adapters"][0]["detail"] and NEW in out["adapters"][0]["detail"]
    assert run(world.cfg, world.http, only=SEEDS)["adapters"][0]["status"] == "ok"  # said once


@pytest.mark.parametrize("url", [OLD, NEW])
def test_1_a_decision_about_a_post_with_an_old_id_is_kept(world, url):
    """Earlier versions made the id from the whole link."""
    world.osm([])
    store(world, tiktok(OLD, candidates=[candidate(numbers=None)]) | {"id": "tiktok-0123456789ab"})
    world.seed(tiktok(OLD, candidates=[candidate(numbers=None)]))
    run(world.cfg, world.http, only=SEEDS)
    approve(world, "mention:tiktok-0123456789ab-", **FIELDS)
    world.seed(tiktok(url, candidates=[candidate(numbers=None)]))
    run(world.cfg, world.http, only=SEEDS)
    assert [p["id"] for p in data(world)["posts"]] == ["tiktok-0123456789ab"]
    assert [p["url"] for p in data(world)["posts"]] == [url]
    assert [b["verification"]["status"] for b in published(world).values()] == ["human_reviewed"]


@pytest.mark.parametrize("url", [OLD, NEW])
def test_1_a_database_that_has_the_video_twice_is_cleaned(world, url):
    """Earlier versions stored it once for each handle."""
    store(world, tiktok(OLD))
    db = database.connect(world.cfg)
    db.execute(
        """INSERT INTO posts(id, platform, url, creator_id, checked_at, adapter, content_hash)
           SELECT 'fixture-twin', platform, ?, creator_id, checked_at, adapter, '' FROM posts""",
        (NEW,),
    )
    db.close()
    world.seed(tiktok(url))
    db, out = collect(world, SeedsAdapter())
    assert out["seeds"]["status"] == "ok" and rows(db, "SELECT url FROM posts") == [(url,)]


def test_1_two_sources_with_two_handles_are_one_post(world):
    world.seed(tiktok(OLD))
    creator_file(world, tiktok(NEW))
    visitor(world, NEW)
    db, out = collect(world, SeedsAdapter(), CreatorJsonAdapter(), UserSubmissionsAdapter())
    assert rows(db, "SELECT adapter, url FROM posts") == [("seeds", OLD)]
    for name in ("creator_json", "user_submissions"):
        assert "already in seeds" in out[name]["detail"] and OLD in out[name]["detail"] and NEW in out[name]["detail"]


def test_1_a_link_by_hand_finds_the_seed_with_another_handle(world):
    world.seed(tiktok(OLD))
    collect(world, SeedsAdapter())
    db, out = manual(world, {"url": NEW} | BY_HAND)
    assert "already in seeds" in out["detail"] and OLD in out["detail"]
    assert rows(db, "SELECT url FROM posts") == [(OLD,)] and world.requests == []


def test_1_a_link_by_hand_with_a_new_handle(world):
    world.routes["www.tiktok.com"] = down
    entry = BY_HAND | {"candidates": [candidate()]}
    manual(world, {"url": OLD} | entry)
    db, _ = manual(world, {"url": NEW, "candidates": [candidate()]})
    assert rows(db, "SELECT id, url FROM posts") == [(NUMBER, OLD)]  # not checked, so it stays as it was
    db, _ = manual(world, {"url": NEW} | entry)
    assert rows(db, "SELECT id, url FROM posts") == [(NUMBER, NEW)]
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(404)
    db, _ = manual(world, {"url": OLD} | entry | {"checkedAt": "2026-12-22T00:00:00Z"})
    assert rows(db, "SELECT url, available FROM posts") == [(NEW, 0)]


def test_1_a_hidden_video_stays_hidden_under_another_handle_until_somebody_opens_it(world):
    def entry(url, day):
        return {"url": url, "candidates": [candidate()]} | BY_HAND | {"checkedAt": f"2026-12-{day}T00:00:00Z"}

    def stored(url, day):
        return rows(manual(world, entry(url, day))[0], "SELECT url, available FROM posts")

    world.routes["www.tiktok.com"] = down
    assert stored(OLD, 19) == [(OLD, 1)]
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(404)
    assert stored(NEW, 20) == [(OLD, 0)]
    world.routes["www.tiktok.com"] = down
    assert stored(NEW, 20) == [(OLD, 0)]
    assert stored(NEW, 21) == [(NEW, 1)]


def test_1_a_hidden_video_comes_back_when_tiktok_answers_for_the_new_handle(world):
    answers(world)
    manual(world, {"url": OLD, "candidates": [candidate()]})
    db = database.connect(world.cfg)
    db.execute("UPDATE posts SET available = 0")
    db.close()
    db, _ = manual(world, {"url": NEW, "candidates": [candidate()]})
    assert rows(db, "SELECT url, available FROM posts") == [(NEW, 1)]


def test_1_a_title_that_belongs_to_the_old_handle_is_not_used_for_the_new_one(world):
    answers(world)
    manual(world, {"url": OLD, "candidates": [candidate()]})
    manual(world, {"url": NEW, "candidates": [candidate()]})
    assert [r.url.params["url"] for r in world.requests] == [OLD, NEW]


def test_1_the_area_list_shows_a_video_once(world):
    answers(world)
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本軒")])
    places = [[{"name": n, "address": HERE} for n in shops] for shops in (["架空亭"], ["架空亭", "見本軒"])]
    result, out = area_go(world, {"url": OLD, "places": places[0]}, {"url": NEW, "places": places[1]})
    assert {p["id"]: [v["url"] for v in p["videos"]] for p in result["places"]} == {"osm-n1": [OLD], "osm-n2": [OLD]}
    assert [d["url"] for d in out["dropped"]] == [NEW] and OLD in out["dropped"][0]["why"]


def test_1_a_new_handle_does_not_hide_that_a_video_would_be_lost(world):
    answers(world)
    here = [{"name": "架空亭", "address": HERE}]
    area_go(world, {"url": OLD, "places": here})
    world.cfg.gsi_cache_path.unlink()
    world.routes["msearch.gsi.go.jp"] = down
    with pytest.raises(area.ExportRefused, match="GSI address search failed"):
        area_go(world, {"url": NEW, "places": here})


# ---------------------------------------------------------------- 2. creator links


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("https://www.facebook.com/Fixture.Food", "https://www.facebook.com/fixture.food"),
        ("https://m.facebook.com/Fixture-Food-123/reels/?ref=x", "https://www.facebook.com/fixture-food-123"),
        ("https://www.instagram.com/Fixture_1/reel/AbC-1_/?igsh=x", "https://www.instagram.com/fixture_1"),
        ("https://www.instagram.com/Fixture_1/reels", "https://www.instagram.com/fixture_1"),
        # A code or a name with a number after it stays as it is.
        ("https://facebook.com/profile.php?id=9&sk=reels", "https://www.facebook.com/profile.php?id=9"),
        ("https://facebook.com/people/Fixture-Food/61550000000001/", "https://www.facebook.com/people/Fixture-Food/61550000000001"),
        ("https://www.facebook.com/share/1AbCdEf/", "https://www.facebook.com/share/1AbCdEf"),
        ("https://www.instagram.com/share/reel/AbC/", "https://www.instagram.com/share/reel/AbC"),
        ("https://www.instagram.com/reel/AbC/", "https://www.instagram.com/reel/AbC"),
        ("https://www.youtube.com/channel/UCabC", "https://www.youtube.com/channel/UCabC"),
    ],
)  # fmt: skip
def test_2_creator_links(typed, stored):
    assert creator_url(typed) == stored
    assert creator_url(stored) == stored


@pytest.mark.parametrize(
    ("platform", "ways"),
    [
        ("facebook", ["https://www.facebook.com/Fixture.Food", "https://facebook.com/fixture.food/reels/"]),
        ("instagram", ["https://www.instagram.com/fixture/reel/AbC/", "https://www.instagram.com/Fixture/"]),
    ],
)
def test_2_one_creator_is_counted_once(world, platform, ways):
    names(world, *(by({"name": "Fixture", "url": u}, n, platform) for n, u in enumerate(ways, 1)))
    assert published(world)["fixture-kakutei"]["ranking"]["reasons"][0] == {"code": "single_source", "value": 1}


# ---------------------------------------------------------------- 3. a name alone is not a creator


@pytest.mark.parametrize("platform", ["instagram", "facebook"])
@pytest.mark.parametrize("adapter", [SeedsAdapter, CreatorJsonAdapter])
def test_3_a_name_alone_is_refused(world, platform, adapter):
    link = {"instagram": INSTAGRAM, "facebook": FACEBOOK}[platform]
    posts = [
        by({"name": "A"}, 1, platform, url=link),
        by({"name": "A", "url": f"https://www.{platform}.com/fixture"}, 2, platform),
        by({"name": "A", "id": "fixture-id"}, 3, platform),
    ]
    (world.seed if adapter is SeedsAdapter else lambda *p: creator_file(world, *p))(*posts)
    db, out = collect(world, adapter())
    (row,) = out.values()
    assert row["status"] == "partial" and link in row["detail"] and "creator.url or creator.id" in row["detail"]
    assert len(rows(db, "SELECT id FROM posts")) == 2


def count(world):
    """What the ranking says, and what the website counts from the posts of the branch."""
    branch, posts = published(world)["fixture-kakutei"], {p["id"]: p for p in data(world)["posts"]}
    known = {c["id"] for c in data(world)["creators"]}
    shown = {posts[m["postId"]]["creatorId"] for m in branch["mentions"]}
    assert shown <= known
    return branch["ranking"]["reasons"][0]["value"], len(shown)


@pytest.mark.parametrize(
    ("creators", "expected"),
    [
        (["グルメ", "グルメ"], (1, 1)),
        (["Gourmet", "ＧＯＵＲＭＥＴ"], (1, 1)),
        (["グルメ", "見本"], (2, 2)),
    ],
)
def test_3_shorts_that_youtube_did_not_confirm_are_counted_carefully(world, creators, expected):
    world.routes["www.youtube.com"] = down
    names(world, *(by({"name": c}, n) for n, c in enumerate(creators, 1)))
    assert count(world) == expected


@pytest.mark.parametrize(("audience", "expected"), [(None, (1, 1)), ("japan", (2, 2))])
def test_3_after_30_days_without_an_answer_no_name_is_left(world, audience, expected):
    """A channel has one audience, so two audiences are two creators."""
    world.routes["www.youtube.com"] = down
    world.cfg.now = lambda: datetime(2027, 3, 1, tzinfo=UTC)
    names(world, by({"name": "グルメ"}, 1), by({"name": "グルメ", "audience": audience}, 2))
    assert {c["name"] for c in data(world)["creators"]} == {"YouTube"}
    assert count(world) == expected


def test_3_a_short_without_a_name_is_not_shown_under_a_known_channel(world):
    """Both names are gone after 30 days, but the link of one channel stays."""
    youtube(world)
    names(world, by({"name": "Channel"}, 1))
    world.routes["www.youtube.com"] = down
    world.cfg.now = lambda: datetime(2027, 3, 1, tzinfo=UTC)
    names(world, by({"name": "Channel"}, 1), by({"name": "Other"}, 2))
    channel = {c["id"]: c["url"] for c in data(world)["creators"]}
    assert {p["url"]: channel[p["creatorId"]] for p in data(world)["posts"]} == {
        SHORT.format(1): CHANNEL, SHORT.format(2): None,
    }  # fmt: skip


def test_3_a_short_that_waits_counts_with_the_channel_of_its_name(world):
    youtube(world, name="グルメ")
    names(world, by({"name": "グルメ"}, 1))
    world.routes["www.youtube.com"] = down
    found = names(world, by({"name": "グルメ"}, 1), by({"name": "グルメ"}, 2))
    assert len(found) == 2  # the database does not join them: YouTube may still name another channel
    assert count(world) == (1, 1) and [c["url"] for c in data(world)["creators"]] == [CHANNEL]
    youtube(world, {"v02": "https://www.youtube.com/@two"}, name="グルメ")
    names(world, by({"name": "グルメ"}, 1), by({"name": "グルメ"}, 2))
    assert count(world) == (2, 2)


def test_3_every_short_that_waits_is_shown_under_the_known_channel(world):
    youtube(world, name="グルメ")
    names(world, by({"name": "グルメ"}, 1))
    world.routes["www.youtube.com"] = down
    assert len(names(world, *(by({"name": "グルメ"}, n) for n in range(1, 10)))) == 9
    assert [c["url"] for c in data(world)["creators"]] == [CHANNEL]


def test_3_ids_chosen_by_a_person_say_that_there_are_two(world):
    world.routes["www.youtube.com"] = down
    names(world, *(by({"name": "グルメ", "id": f"fixture-id-{n}"}, n) for n in (1, 2)))
    assert count(world) == (2, 2)


def test_3_the_same_name_on_another_platform_is_another_creator(world):
    world.routes["www.youtube.com"] = down
    names(world, by({"name": "グルメ"}, 1), by({"name": "グルメ"}, 2, "tiktok"))
    assert count(world) == (2, 2)


# ---------------------------------------------------------------- 4. Shorts that YouTube never confirmed


def test_4_export_names_every_unconfirmed_short(world, command):  # noqa: F811
    here = {"url": CHANNEL}
    world.seed(by(here, 1), by(here, 2), by({"name": "A"}, 3, "tiktok"))
    world.routes["www.youtube.com"] = down
    for step in ("ingest", "resolve"):
        command(step)
    code, printed = command("export")
    assert code == 0 and json.loads(printed.out)["unconfirmedShorts"] == [SHORT.format(1), SHORT.format(2)]
    out = run(world.cfg, world.http, only=SEEDS)
    assert out["export"]["unconfirmedShorts"] == [SHORT.format(1), SHORT.format(2)]
    command("report")
    for path in world.cfg.logs_dir.glob("report-*.md"):
        assert SHORT.format(1) in path.read_text() and SHORT.format(2) in path.read_text()


def test_4_a_confirmed_short_is_not_named_when_youtube_is_down_later(world):
    youtube(world)
    names(world, by({"url": CHANNEL}, 1))
    world.routes["www.youtube.com"] = down
    world.cfg.now = lambda: datetime(2027, 3, 1, tzinfo=UTC)
    out = run(world.cfg, world.http, only=SEEDS)
    assert out["export"]["unconfirmedShorts"] == [] and len(data(world)["posts"]) == 1
    assert "YouTube did not confirm" not in Path(out["report"]).read_text()


def test_4_the_short_of_a_visitor_is_named_after_approval(world):
    visitor(world, SHORT.format(1))
    run(world.cfg, world.http, only=[UserSubmissionsAdapter()])
    approve(world, "mention:", **FIELDS)
    out = run(world.cfg, world.http, only=[UserSubmissionsAdapter()])
    assert out["export"] | {"previous": 0} == {
        "branches": 1, "previous": 0, "posts": 1, "unconfirmedShorts": [SHORT.format(1)],
    }  # fmt: skip


SHORT_IN_AREA = {"url": SHORT.format(1), "places": [{"name": "架空亭", "address": HERE}]}


def test_4_the_area_list_names_an_unconfirmed_short(world):
    world.routes["www.youtube.com"] = world.routes["www.tiktok.com"] = down
    elsewhere = SHORT_IN_AREA | {"url": SHORT.format(2), "places": [{"name": "別の店", "address": HERE}]}
    checked = {"checkedAt": "2026-12-20T00:00:00Z"}
    result, out = area_go(world, SHORT_IN_AREA | checked, elsewhere | checked, video(3, **checked))
    assert len(result["places"][0]["videos"]) == 2
    assert out["unconfirmedShorts"] == [SHORT.format(1)]  # not one that is on no place, and no TikTok video
    youtube(world)
    assert area_go(world)[1]["unconfirmedShorts"] == []


@pytest.mark.parametrize("extra", [{}, {"checkedAt": "2026-12-20T00:00:00Z"}])
def test_4_the_area_list_keeps_a_short_that_was_confirmed(world, extra):
    youtube(world)
    area_go(world, SHORT_IN_AREA | extra)
    world.routes["www.youtube.com"] = down
    world.cfg.now = lambda: datetime(2027, 3, 1, tzinfo=UTC)
    result, out = area_go(world)
    (kept,) = result["places"][0]["videos"]
    # YouTube titles and channel names may be shown for 30 days.
    assert (kept["title"], kept["creator"], kept["checkedAt"]) == (None, None, "2026-12-22T12:00:00Z")
    assert out["unconfirmedShorts"] == [] and out["dropped"] == []


# ---------------------------------------------------------------- 5. the review page


def test_5_the_review_page_says_that_a_short_is_not_confirmed(world):
    world.osm([])
    youtube(world)
    visitor(world, SHORT.format(1))
    world.seed(
        by({"url": CHANNEL}, 2) | {"candidates": [candidate("見本軒", None, restaurantSlug="fixture-mihonken")]},
        by({"name": "A"}, 3, "tiktok") | {"candidates": [candidate("別亭", None, restaurantSlug="fixture-betsutei")]},
    )
    run(world.cfg, world.http, only=[UserSubmissionsAdapter(), *SEEDS])
    before = len(world.requests)
    page = Page(world)
    text = page.request("GET", "/")[1]
    page.server.shutdown()
    assert text.count("not confirmed as a Short") == 1  # not for the Short that YouTube confirmed, nor for TikTok
    line = next(x for x in text.split("<li>") if "not confirmed as a Short" in x)
    assert SHORT.format(1) in line and len(world.requests) == before


# ---------------------------------------------------------------- 6. a malformed link in OpenStreetMap


@pytest.mark.parametrize("bad", ["http://[broken", "https://kakutei.example:port/", "https://a@kakutei.example/"])
@pytest.mark.parametrize("second", [None, "https://kakutei.example/"])
def test_6_a_malformed_website_does_not_stop_the_export(world, bad, second):
    more = {"contact__website": second} if second else {}
    world.osm([fake_poi(1, "架空亭", website=bad, **more)])
    world.seed(post(1, [candidate()]))
    out = run(world.cfg, world.http, only=SEEDS)
    assert "error" not in out and published(world)["fixture-kakutei"]["website"] == second


# ---------------------------------------------------------------- 7. one link on two platforms


def test_7_creators_on_two_platforms_are_not_joined(world):
    link = "https://fixture.example/links"
    found = names(world, by({"name": "A", "url": link}, 1, "instagram"), by({"name": "A", "url": link}, 2, "facebook"),
                  by({"name": "A", "url": link, "id": "fixture-id"}, 3, "facebook"))  # fmt: skip
    assert len(found) == 2 and {c["platform"] for c in data(world)["creators"]} == {"instagram", "facebook"}
    db = database.connect(world.cfg)
    tidy_creators(db)
    assert len(rows(db, "SELECT id FROM creators")) == 2
