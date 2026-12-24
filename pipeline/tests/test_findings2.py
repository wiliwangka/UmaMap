"""Regression tests for the second review (items 1-9) and the test gaps it listed."""

import json
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime

import httpx
import pytest
from conftest import LAT, LNG, M, candidate, fake_poi, post
from test_adapters import VIDEO, collect, oembed
from test_findings import BOTH, plain, published, queue, run, submit
from test_review import FIELDS, SEEDS

from umamap import db as database
from umamap import resolve
from umamap.adapters.files import SeedsAdapter
from umamap.config import PIPELINE_DIR
from umamap.http import FetchError, Http
from umamap.normalize import NameMatcher, name_key
from umamap.oembed import refresh_youtube
from umamap.review import decide, item_version


def approve(world, prefix, **form):
    """Approve the open queue item whose key starts with `prefix`."""
    db = database.connect(world.cfg)
    (item,) = db.execute(
        "SELECT * FROM review_queue WHERE status = 'open' AND item_key LIKE ?", (prefix + "%",)
    ).fetchall()
    db.close()
    form = {"action": "approve", "checked": "yes", "version": item_version(item)} | form
    decide(world.cfg, item["id"], form, "fixture-reviewer")


def go(world, *posts, only=SEEDS):
    if posts:
        world.seed(*posts)
    run(world.cfg, world.http, only=only)
    return published(world)


# ---------------------------------------------------------------- 1


def test_1_osm_place_of_another_branch_is_queued(world):
    world.osm([fake_poi(1, "架空亭", 120, branch="新宿南口店")])
    assert go(world, post(1, [candidate(branchJa="新宿店")])) == {}
    assert queue(world) == {"branch:fixture-kakutei": ["osm_branch_differs"]}


def test_1_a_matching_address_settles_a_differing_branch_name(world):
    same = {"addr__neighbourhood": "一丁目", "addr__block_number": "2", "addr__housenumber": "3"}
    world.osm([fake_poi(1, "架空亭", 20, branch="新宿南口店", **same)])
    assert set(go(world, post(1, [candidate(branchJa="新宿店")]))) == {"fixture-kakutei"}


@pytest.fixture
def stations(monkeypatch):
    """Station names decide which '<place>店' endings are ignored when names are compared."""

    class WithPlaces(NameMatcher):
        def __init__(self, places):
            super().__init__(places | {"新宿", "西新宿", "渋谷", "上野"})

    monkeypatch.setattr(resolve, "NameMatcher", WithPlaces)


AGREES = {"addr__neighbourhood": "一丁目", "addr__block_number": "2", "addr__housenumber": "3"}


@pytest.mark.parametrize(
    ("name", "reason"),
    [
        ("架空亭 西新宿店", "osm_branch_differs"),
        ("架空亭 渋谷店", "osm_branch_differs"),
        ("架空亭 本店", "osm_branch_differs"),
        ("架空亭 新宿南口店", "no_osm_match"),  # not a station name, so the names do not even match
    ],
)
def test_1_branch_at_the_end_of_an_untagged_osm_name(world, stations, name, reason):
    world.osm([fake_poi(1, name, 120)])
    assert go(world, post(1, [candidate(branchJa="新宿店")])) == {}
    assert queue(world) == {"branch:fixture-kakutei": [reason]}


@pytest.mark.parametrize("name", ["架空亭 西新宿店", "架空亭 渋谷店"])
def test_1_matching_address_settles_an_untagged_branch(world, stations, name):
    world.osm([fake_poi(1, name, 20, **AGREES)])
    assert set(go(world, post(1, [candidate(branchJa="新宿店")]))) == {"fixture-kakutei"}


def test_1_another_untagged_branch_is_still_a_rival(world, stations):
    world.osm([fake_poi(1, "架空亭", -60), fake_poi(2, "架空亭 渋谷店", 60)])
    assert go(world, post(1, [candidate(branchJa="新宿店")])) == {}
    assert queue(world) == {"branch:fixture-kakutei": ["osm_ambiguous"]}


@pytest.mark.parametrize("name", ["架空亭", "架空亭 新宿店"])
def test_1_no_suffix_or_the_same_branch_still_publishes(world, stations, name):
    world.osm([fake_poi(1, name, 120)])
    assert set(go(world, post(1, [candidate(branchJa="新宿店")]))) == {"fixture-kakutei"}


def test_1_no_suffix_keeps_the_rival_and_address_checks(world, stations):
    world.osm([fake_poi(1, "架空亭", -60), fake_poi(2, "架空亭", 60)])
    assert go(world, post(1, [candidate(branchJa="新宿店")])) == {}
    assert queue(world) == {"branch:fixture-kakutei": ["osm_ambiguous"]}
    world.osm([fake_poi(1, "架空亭", 20, **AGREES | {"addr__block_number": "9"})])
    assert go(world, post(1, [candidate(branchJa="新宿店")])) == {}
    assert queue(world) == {"branch:fixture-kakutei": ["osm_address_conflict"]}


@pytest.mark.parametrize(
    ("osm_name", "ours", "branch", "expected"),
    [
        ("すしざんまい 本店", "すしざんまい", "新宿店", "本店"),
        ("肉の大山", "肉の大山", "上野店", None),
        ("浅草花月堂 本店", "浅草花月堂", "雷門店", "本店"),
        ("浅草花月堂 本店", "浅草花月堂 本店", "本店", "本店"),
        ("とんかつ山家御徒町店", "とんかつ山家", "御徒町店", "御徒町店"),
        ("うしごろ 銀座店", "焼肉うしごろ", "銀座店", "銀座店"),
        ("山家とんかつ 上野店", "とんかつ山家", "御徒町店", "上野店"),
        ("銀之塔別館", "銀之塔", None, "別館"),
        ("架空亭 本館", "架空亭", None, "本館"),
        # The ending is part of the restaurant's own name, or says what kind of shop it is.
        ("尾張屋本店", "尾張屋本店", "新宿店", None),
        ("星乃珈琲店", "星乃珈琲店", "新宿店", None),
        ("星乃珈琲店", "星乃珈琲", "新宿店", None),
        ("星乃珈琲店", "星乃", "新宿店", None),
        ("星乃珈琲店 上野店", "星乃珈琲店", "新宿店", "上野店"),
        ("鳥良商店", "鳥良", "新宿店", None),
        ("東海飯店", "東海", "新宿店", None),
        ("麻布菜館", "麻布", "新宿店", None),
        ("田中そば店", "田中", "新宿店", None),
        ("渋谷店", "架空亭", "新宿店", None),
    ],
)
def test_1_which_endings_name_a_branch(osm_name, ours, branch, expected):
    found = NameMatcher(set()).branch_in(osm_name, [ours], branch)
    assert found == (name_key(expected) if expected else None)


# ---------------------------------------------------------------- 2


# The approved address, or one 50 m from the approved point.
@pytest.mark.parametrize("numbers", ["1-2-3", "4-5-6"])
def test_2_blog_joins_a_mention_located_by_a_person(world, numbers):
    world.places["4-5-6"] = (LAT + 50 * M, LNG)
    video = post(3, [plain(numbers=None)])
    go(world, video)
    approve(world, "mention:", **FIELDS)
    (old,) = go(world)
    branches = go(world, post(1, [plain(numbers=numbers)]), video)
    assert list(branches) == [old] and len(branches[old]["mentions"]) == 2


def test_2_located_mention_that_fits_two_branches_is_queued(world):
    world.places["4-5-6"] = (LAT + 50 * M, LNG)
    world.osm([fake_poi(1, "架空亭", branch="本店"), fake_poi(2, "架空亭", 50, branch="別邸")])
    video = post(3, [plain(numbers=None)])
    go(world, video)
    approve(world, "mention:", **FIELDS)
    blog = post(1, [plain(branchJa="本店"), plain(numbers="4-5-6", branchJa="別邸")])
    branches = go(world, blog, video)
    assert len(branches) == 2 and all(len(b["mentions"]) == 1 for b in branches.values())
    assert list(queue(world).values()) == [["branch_unspecified"]]


def test_2_other_branch_name_at_the_approved_address_is_queued(world):
    video = post(3, [plain(numbers=None, branchJa="新宿南口店")])
    go(world, video)
    approve(world, "mention:", **FIELDS | {"branchJa": "新宿南口店"})
    branches = go(world, post(1, [plain(branchJa="新宿店")]), video)
    assert [b["branchJa"] for b in branches.values()] == ["新宿南口店"]
    assert "branch_name_conflict" in next(iter(queue(world).values()))


# ---------------------------------------------------------------- 3


def test_3_restaurant_id_follows_a_slug_that_arrives_later(world):
    world.places["4-5-6"] = (LAT + 600 * M, LNG)
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "架空亭", 600)])
    first, second = post(5, [plain()]), post(6, [plain(numbers="4-5-6")])
    before = go(world, first, second)
    assert len({b["restaurantId"] for b in before.values()}) == 1
    after = go(world, post(1, [candidate()]), first, second)
    assert set(after) == set(before)  # branch ids stay
    assert {b["restaurantId"] for b in after.values()} == {"fixture-kakutei"}
    # The slug is in one cluster, by name in the other. Without any slug the stored value is used.
    assert {b["restaurantId"] for b in go(world, first, second).values()} == {"fixture-kakutei"}


# ---------------------------------------------------------------- 4 and the 0001 to 0002 upgrade


def test_4_populated_old_database_is_backed_up_and_upgraded(world):
    link = world.cfg.migrations_dir
    link.unlink()
    link.mkdir()
    name = "0001_init.sql"
    (link / name).write_text((PIPELINE_DIR / "migrations" / name).read_text())
    db = database.connect(world.cfg)
    db.execute("INSERT INTO creators(id, name, platform) VALUES ('fixture-old', 'Old', 'tiktok')")
    db.execute(
        """INSERT INTO posts(id, platform, url, creator_id, checked_at, adapter, content_hash)
           VALUES ('fixture-post-9', 'tiktok', 'https://www.tiktok.com/@fixture/video/9', 'fixture-old',
                   '2026-12-01T00:00:00Z', 'rss', 'x')"""
    )
    db.execute(
        "INSERT INTO mentions(id, post_id, candidate_key, extracted_json, extractor) VALUES (?,?,?,?,?)",
        ("fixture-m", "fixture-post-9", "k", json.dumps(plain(), ensure_ascii=False), "manual"),
    )
    db.close()
    assert not world.cfg.backups_dir.exists()
    (link / name).unlink()
    link.rmdir()
    link.symlink_to(PIPELINE_DIR / "migrations")
    database.connect(world.cfg).close()
    (saved,) = world.cfg.backups_dir.glob("*.sqlite3")
    old = sqlite3.connect(saved)
    assert old.execute("SELECT version FROM schema_migrations").fetchall() == [("0001_init",)]
    assert old.execute("SELECT id FROM mentions").fetchall() == [("fixture-m",)]
    (branch,) = go(world, post(1, [plain()])).values()
    assert {m["postId"] for m in branch["mentions"]} == {"fixture-post-1", "fixture-post-9"}


# ---------------------------------------------------------------- 5


def test_5_alias_chains_are_followed_to_the_end(world):
    video = post(3, [plain(numbers=None)])
    go(world, post(1, [candidate()]), video)
    approve(world, "mention:", attachTo="fixture-kakutei")
    db = database.connect(world.cfg)
    db.execute("UPDATE verifications SET fields = ?", (json.dumps({"attachTo": "fixture-first"}),))
    db.execute("INSERT INTO branch_aliases VALUES ('fixture-first', 'fixture-second')")
    db.execute("INSERT INTO branch_aliases VALUES ('fixture-second', 'fixture-kakutei')")
    db.close()
    assert len(go(world)["fixture-kakutei"]["mentions"]) == 2


# ---------------------------------------------------------------- 6 and 7


def test_6_connections_are_not_kept_for_reuse():
    pool = Http()._client._transport.inner._pool
    assert pool._max_keepalive_connections == 0


@pytest.mark.parametrize("path", ["/bad", "/robots.txt"])
@pytest.mark.parametrize("headers", [{}, {"location": "http://[broken"}, {"location": "https://a.example:port/"}])
def test_7_unusable_redirects_are_an_error_of_that_page(world, path, headers):
    world.routes["blog.example"] = lambda r: (
        httpx.Response(302, headers=headers) if r.url.path == path else httpx.Response(404)
    )
    with pytest.raises(FetchError):
        world.http.get_page("https://blog.example/bad")


# ---------------------------------------------------------------- 8


def videos(world, count):
    base = VIDEO[:-2]
    world.seed(*(post(n, [], platform="youtube", url=f"{base}{n:02d}") for n in range(count)))
    return collect(world, SeedsAdapter())[0]


@pytest.mark.parametrize("status", [401, 403])
def test_8_consecutive_refusals_are_a_block(world, status):
    db = videos(world, 6)
    world.routes["www.youtube.com"] = oembed(status=status)
    for day in (1, 2, 3):
        world.cfg.now = lambda day=day: datetime(2026, 12, day, tzinfo=UTC)
        world.requests.clear()
        out = refresh_youtube(db, world.http, world.cfg)
        assert len(world.requests) == 3 and "refus" in out["error"] and out["unavailable"] == 0
    assert tuple(db.execute("SELECT SUM(available), COUNT(unavailable_day) FROM posts").fetchone()) == (6, 0)


def test_8_single_refusals_between_successes_count(world):
    db = videos(world, 5)
    world.routes["www.youtube.com"] = lambda r: oembed(status=401 if r.url.params["url"][-1] in "13" else 200)(r)
    out = refresh_youtube(db, world.http, world.cfg)
    assert (out["refreshed"], out["unavailable"], out["error"]) == (3, 2, None)


# ---------------------------------------------------------------- 9


def hours_conflict(world):
    db = database.connect(world.cfg)
    rows = db.execute("SELECT source, value FROM provenance WHERE field = 'opening_hours_conflict'").fetchall()
    db.close()
    return {r["source"]: json.loads(r["value"]) for r in rows}


def test_9_unusable_osm_hours_are_a_conflict(world):
    world.osm([fake_poi(1, "架空亭", opening_hours="Mo-Su 11:00-10:00")])
    branch = go(world, post(1, [candidate(openingHours="Mo-Su 11:00-22:00")]))["fixture-kakutei"]
    assert branch["openingHours"] is None
    assert hours_conflict(world) == {"osm:node/1": "Mo-Su 11:00-10:00", "post:fixture-post-1": "Mo-Su 11:00-22:00"}


def test_9_a_post_that_contradicts_itself_keeps_both_values(world):
    twice = [candidate(openingHours="Mo-Su 11:00-22:00"), candidate(branchJa="本店", openingHours="Mo-Su 09:00-12:00")]
    assert go(world, post(1, twice))["fixture-kakutei"]["openingHours"] is None
    (value,) = hours_conflict(world).values()
    assert "11:00-22:00" in value and "09:00-12:00" in value


# ---------------------------------------------------------------- test gaps


def test_approved_submission_stays_out_of_gate_evidence(world):
    blog = post(1, [candidate("真の名")])  # not in OSM; the submitted alias is
    world.seed(blog)
    submit(world, name="真の名", aliases=["架空亭"], website="https://visitor.example/shop")
    go(world, only=BOTH)
    approve(world, "mention:", attachTo="fixture-kakutei")
    assert go(world, only=BOTH) == {}
    assert queue(world) == {"branch:fixture-kakutei": ["no_osm_match"]}


# ---------------------------------------------------------------- several reels of a listed shop at one rough address

OLD_TOWN = FIELDS | {"address": "東京都架空区見本町145"}


def shop(**extra):
    return candidate(numbers="145", restaurantSlug="fixture-shop", **extra)


@pytest.mark.parametrize("names", [
    [{"branchJa": "本館店", "branchSlug": "honkan"}, {"branchJa": "別館店", "branchSlug": "bekkan"}],
    [{"branchSlug": "1f"}, {"branchSlug": "b1"}],
    [{"branchJa": "本館店"}, {"branchJa": "別館店"}],
])  # fmt: skip
def test_two_branches_at_one_address_stay_two(world, names):
    go(world, *(post(n, [shop(**extra)]) for n, extra in enumerate(names)))
    assert len(queue(world)) == 2


def test_a_new_reel_joins_the_approved_place(world):
    go(world, post(1, [shop(singleBranch=True)]))
    approve(world, "branch:fixture-shop", **OLD_TOWN)
    places = go(world, post(1, [shop(singleBranch=True)]), post(2, [shop(singleBranch=True)]))
    assert [len(p["mentions"]) for p in places.values()] == [2] and queue(world) == {}


def test_the_rejection_of_a_duplicate_does_not_remove_the_approved_place(world):
    duplicate = shop() | {"restaurantSlug": None}
    go(world, post(1, [shop()]), post(2, [duplicate]))
    approve(world, "branch:fixture-shop", **OLD_TOWN)
    approve(world, "branch:b-", action="reject")
    assert set(go(world)) == {"fixture-shop"}
    assert set(go(world, post(1, [shop()]), post(2, [shop()]))) == {"fixture-shop"}


def test_a_published_place_keeps_its_id_when_others_join_it(world):
    """GSI could not find the address of two entries at first. Then it turned out to be the same place."""
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(503) if r.url.params["q"].endswith("1-2-4") else None
    world.places["1-2-4"] = (LAT, LNG)
    others = [post(n, [candidate(numbers="1-2-4") | {"restaurantSlug": None}]) for n in (2, 3)]
    assert set(go(world, post(1, [candidate()]), *others)) == {"fixture-kakutei"} and len(queue(world)) == 1
    del world.routes["msearch.gsi.go.jp"]
    assert [(k, len(p["mentions"])) for k, p in go(world).items()] == [("fixture-kakutei", 3)]


def test_the_oldest_of_several_waiting_places_keeps_its_id(world):
    """It may have been on the map until the others made it unclear."""
    world.osm([])
    world.places["1-2-4"] = (LAT, LNG)
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(503) if r.url.params["q"].endswith("1-2-4") else None
    old, others = candidate(numbers="1-2-4"), candidate() | {"restaurantSlug": None}
    go(world, post(1, [old]))
    world.cfg = replace(world.cfg, now=lambda: datetime(2026, 12, 23, 12, 0, tzinfo=UTC))
    go(world, post(1, [old]), post(2, [others]), post(3, [others]))
    assert len(queue(world)) == 2
    del world.routes["msearch.gsi.go.jp"]
    go(world)
    assert set(queue(world)) == {"branch:fixture-kakutei"}


def test_an_unclear_name_does_not_pull_a_clear_place_into_the_queue(world):
    clear, unclear = post(1, [candidate()]), post(2, [candidate("架空亭架空南口店", singleBranch=True)])
    assert set(go(world, clear)) == {"fixture-kakutei"}
    assert set(go(world, clear, unclear)) == {"fixture-kakutei"}
