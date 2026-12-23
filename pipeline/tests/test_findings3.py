"""Regression tests for the review of the change to reels (items 2 to 12; 1 and 13 are in test_area.py)."""

import json
import sqlite3
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from conftest import candidate, post
from test_adapters import VIDEO, collect, inputs
from test_findings import plain, published, submit
from test_reels import BY_HAND, FACEBOOK, INSTAGRAM, TIKTOK, answer, creator_file, data, rows
from test_review import SEEDS

from umamap import cli, reels
from umamap import db as database
from umamap.adapters.files import CreatorJsonAdapter, SeedsAdapter, UserSubmissionsAdapter
from umamap.adapters.manual_links import ManualLinksAdapter
from umamap.http import FetchError
from umamap.models import SourcePost
from umamap.oembed import fetch, refresh_youtube
from umamap.reels import is_reel
from umamap.run import run
from umamap.store import canonical_url, creator_id, upsert_post

SHORT = "https://www.youtube.com/shorts/fixture-v{:02d}"
CHANNEL = "https://www.youtube.com/@Fixture"


def youtube(world, channels=None, name="Channel", **size):
    """YouTube answers with the channel for each video id, or @Fixture."""
    size = size or {"width": 113, "height": 200}

    def handler(request):
        link = (channels or {}).get(request.url.params["url"][-3:], CHANNEL)
        return httpx.Response(200, json={"title": "Title", "author_name": name, "author_url": link} | size)

    world.routes["www.youtube.com"] = handler


def by(creator, n, platform="youtube", **extra):
    """A reel whose creator is written exactly like this."""
    return post(n, [candidate()], platform=platform, **{"creator": creator, "id": None} | extra)


def names(world, *posts):
    """The creators after a run with these seeds."""
    world.seed(*posts)
    out = run(world.cfg, world.http, only=SEEDS, force=True)
    assert "error" not in out, out
    return rows(database.connect(world.cfg), "SELECT id, name, url FROM creators ORDER BY id")


def asked(world, host):
    return [r.url.params["url"] for r in world.requests if r.url.host == host]


def manual(world, *links):
    inputs(world, "manual_links.json", {"links": list(links)})
    db, out = collect(world, ManualLinksAdapter())
    return db, out["manual_links"]


# ---------------------------------------------------------------- 2. one creator is one creator


@pytest.mark.parametrize(
    ("typed", "stored"),
    [
        ("http://tiktok.com/@Fixture.Food/?lang=en&is_from_webapp=1#x", "https://www.tiktok.com/@fixture.food"),
        ("https://m.tiktok.com/@fixture.food/video/12", "https://www.tiktok.com/@fixture.food"),
        ("https://instagram.com/Fixture_1?igsh=x", "https://www.instagram.com/fixture_1"),
        ("https://www.instagram.com/fixture_1/reels/", "https://www.instagram.com/fixture_1"),
        ("https://youtube.com/@Fixture/?si=x", "https://www.youtube.com/@Fixture"),
        ("https://m.facebook.com/fixture.food/?ref=x", "https://www.facebook.com/fixture.food"),
        # The number is all that tells these two apart.
        ("https://facebook.com/profile.php?ref=x&id=9", "https://www.facebook.com/profile.php?id=9"),
        ("https://www.facebook.com/profile.php?id=10", "https://www.facebook.com/profile.php?id=10"),
        # A code is case-sensitive and is not a handle.
        ("https://vm.tiktok.com/ZMabC/", "https://vm.tiktok.com/ZMabC"),
        ("https://www.tiktok.com/t/ZTabC/", "https://www.tiktok.com/t/ZTabC"),
        ("https://Blog.example/about/?author=3", "https://blog.example/about?author=3"),
    ],
)
def test_2_one_link_per_creator(typed, stored):
    from umamap.store import creator_url

    assert creator_url(typed) == stored
    assert creator_url(stored) == stored


def test_2_a_creator_typed_in_several_ways_is_counted_once(world):
    ways = [
        {"name": "Fixture", "url": "https://www.tiktok.com/@fixture"},
        {"name": "fixture!", "url": "http://tiktok.com/@Fixture/?is_from_webapp=1"},
        {"name": "Fixture"},  # the link of the reel names the creator
        {"name": "Fixture", "id": "fixture-id"},
    ]
    found = names(world, *(by(c, n, "tiktok", url=TIKTOK.format(n)) for n, c in enumerate(ways, 1)))
    assert [(i, u) for i, _, u in found] == [("fixture-id", "https://www.tiktok.com/@fixture")]
    assert published(world)["fixture-kakutei"]["ranking"]["reasons"][0] == {"code": "single_source", "value": 1}


def test_2_a_short_with_only_a_name_joins_its_channel(world):
    youtube(world)
    found = names(world, by({"name": "Channel"}, 1), by({"url": CHANNEL}, 2), by({"name": "Channel"}, 3))
    assert [(n, u) for _, n, u in found] == [("Channel", CHANNEL)]
    assert published(world)["fixture-kakutei"]["ranking"]["reasons"][0]["value"] == 1


@pytest.mark.parametrize("online", [True, False])
def test_2_equal_names_are_not_one_channel(world, online):
    links = {"v01": "https://www.youtube.com/@one", "v02": "https://www.youtube.com/@two"}
    youtube(world, links, name="グルメ")
    if not online:
        world.routes["www.youtube.com"] = lambda r: httpx.Response(503)
    found = names(world, by({"name": "グルメ"}, 1), by({"name": "グルメ"}, 2))
    assert len(found) == 2 and {u for _, _, u in found} == (set(links.values()) if online else {None})
    # Without YouTube's answer nobody knows that they are two, so the ranking does not say it.
    expected = {"code": "creators", "value": 2} if online else {"code": "single_source", "value": 1}
    assert published(world)["fixture-kakutei"]["ranking"]["reasons"][0] == expected


def test_2_equal_names_on_other_platforms_are_not_joined_either(world):
    one, two = ({"name": "グルメ", "url": f"https://www.instagram.com/{who}"} for who in ("one", "two"))
    assert len(names(world, by(one, 1, "instagram"), by(two, 2, "instagram"))) == 2
    assert published(world)["fixture-kakutei"]["ranking"]["reasons"][0] == {"code": "creators", "value": 2}


def test_2_youtube_decides_whose_video_it_is(world):
    """The link in our file may have another spelling, or be an old or wrong one."""
    youtube(world)
    typed = ["https://www.youtube.com/@fixture", "https://www.youtube.com/channel/UCx", CHANNEL]
    posts = [by({"url": u}, n) for n, u in enumerate(typed, 1)]
    first = names(world, *posts)
    assert [u for _, _, u in first] == [CHANNEL]
    changed = [p | {"candidates": [candidate(website="https://kakutei.example/")]} for p in posts]
    world.routes["www.youtube.com"] = lambda r: httpx.Response(503)
    assert names(world, *changed) == first  # an edited file does not undo it


def test_2_an_id_chosen_by_a_person_stays(world):
    youtube(world)
    found = names(world, by({"id": "fixture-id", "name": "x"}, 1), by({"url": CHANNEL, "audience": "japan"}, 2))
    assert found == [("fixture-id", "Channel", CHANNEL)]
    assert [c["audience"] for c in data(world)["creators"]] == ["japan"]


def test_2_an_id_that_is_added_later_is_used(world):
    youtube(world)
    names(world, by({"url": CHANNEL}, 1))
    assert names(world, by({"id": "fixture-id"}, 1)) == [("fixture-id", "Channel", CHANNEL)]


def test_2_an_id_that_no_file_uses_any_more_does_not_come_back(world):
    """The result must not depend on what an earlier version of the file said."""
    link = "https://www.tiktok.com/@fixture"
    fresh = names(world, by({"name": "A", "url": link}, 1, "tiktok"))
    names(world, by({"id": "fixture-old", "name": "A", "url": link}, 1, "tiktok"))
    assert names(world, by({"name": "A", "url": link}, 1, "tiktok")) == fresh


def test_2_the_audience_is_kept_when_two_rows_become_one(world):
    youtube(world)
    names(world, by({"url": CHANNEL}, 1), by({"name": "Channel", "audience": "japan"}, 2))
    assert [c["audience"] for c in data(world)["creators"]] == ["japan"]


def test_2_creators_are_joined_by_ingest_alone(world):
    creators = ({"id": "fixture-id", "name": "A"}, {"name": "A"})
    world.seed(*(by(c, n, "tiktok", url=TIKTOK.format(n)) for n, c in enumerate(creators, 1)))
    db, _ = collect(world, SeedsAdapter())
    assert rows(db, "SELECT id FROM creators") == [("fixture-id",)]


def test_2_a_name_from_youtube_is_not_put_on_another_platform(world):
    """One person with one id on two platforms. The 30-day limit of YouTube names must not be avoided."""
    youtube(world)
    person = {"id": "fixture-id", "name": "Typed", "url": "https://www.tiktok.com/@fixture"}
    found = names(world, by(person, 1, "tiktok", url=TIKTOK.format(1)), by({"id": "fixture-id", "name": "Typed"}, 2))
    assert found == [("fixture-id", "Typed", "https://www.tiktok.com/@fixture")]


def test_2_creators_without_posts_are_not_kept(world):
    assert len(names(world, by({"name": "A"}, 1, "tiktok"), by({"name": "B"}, 2, "tiktok"))) == 2
    assert [n for _, n, _ in names(world, by({"name": "B"}, 2, "tiktok"))] == ["B"]


def test_2_an_answer_without_a_usable_channel_link_is_no_answer(world):
    world.routes["www.youtube.com"] = answer(author_url="not a link")
    with pytest.raises(FetchError):
        fetch(world.http, "youtube", VIDEO)


# ---------------------------------------------------------------- 3. every Short is asked about once

TITLED = {"title": "Typed", "embeddable": True, "checkedAt": "2026-12-22T00:00:00Z"}


def test_3_a_title_in_our_file_does_not_replace_the_check(world):
    world.seed(post(1, [candidate()], platform="youtube", url=VIDEO, **TITLED))
    youtube(world, width=200, height=113)
    out = run(world.cfg, world.http, only=SEEDS)
    assert out["youtube_metadata"]["landscape"] == 1 and published(world) == {}


def test_3_it_is_asked_once_and_not_on_every_run(world):
    world.seed(post(1, [candidate()], platform="youtube", url=VIDEO, **TITLED))
    youtube(world)
    out = [run(world.cfg, world.http, only=SEEDS)["youtube_metadata"] for _ in range(2)]
    assert [(o["due"], o["unconfirmed"]) for o in out] == [(1, 0), (0, 0)]
    assert asked(world, "www.youtube.com") == [VIDEO]


def test_3_without_an_answer_it_stays_and_is_reported(world):
    world.seed(post(1, [candidate()], platform="youtube", url=VIDEO, **TITLED))
    world.routes["www.youtube.com"] = lambda r: httpx.Response(503)
    for _ in range(2):  # and it is asked again on the next run
        out = run(world.cfg, world.http, only=SEEDS)
        assert (out["status"], out["youtube_metadata"]["due"], out["youtube_metadata"]["unconfirmed"]) == (
            "partial",
            1,
            1,
        )
        with open(out["report"]) as f:
            assert "YouTube did not confirm" in f.read()
    assert [p["title"] for p in data(world)["posts"]] == ["Typed"]


# ---------------------------------------------------------------- 4. a backup before anything is deleted


def old_article(world):
    db = database.connect(world.cfg)
    upsert_post(db, SourcePost.model_validate(post(1, [plain()], platform="blog")), "seeds", world.cfg.now_iso())
    db.close()


def kept_backups(world):
    return [p for p in world.cfg.backups_dir.glob("*.sqlite3") if "before-reels" in p.name]


@pytest.fixture
def command(world, monkeypatch, capsys):
    """The command line, in the test folder."""
    monkeypatch.setattr(cli, "Config", lambda: world.cfg)
    monkeypatch.setattr(cli, "Http", lambda: world.http)

    def call(*args):
        code = cli.main(list(args))
        return code, capsys.readouterr()

    return call


@pytest.mark.parametrize("name", ["ingest", "run"])
def test_4_the_old_database_is_saved_first(world, command, name):
    old_article(world)
    world.seed(post(2, [candidate()]))
    command(name)
    (copy,) = kept_backups(world)
    assert rows(sqlite3.connect(copy), "SELECT id FROM posts") == [("fixture-post-1",)]
    assert rows(database.connect(world.cfg), "SELECT id FROM posts") == [("fixture-post-2",)]
    command(name)
    assert kept_backups(world) == [copy]  # nothing left to delete, so no second copy


def test_4_that_copy_is_never_rotated_away(world):
    old_article(world)
    collect(world, SeedsAdapter())
    db, base = database.connect(world.cfg), world.cfg.now()
    for n in range(1, 20):
        world.cfg.now = lambda n=n: base + timedelta(days=n)
        database.backup(world.cfg, db)
    assert len(kept_backups(world)) == 1
    assert len(list(world.cfg.backups_dir.glob("*.sqlite3"))) == 15


def test_4_without_a_copy_nothing_is_deleted(world):
    old_article(world)
    world.cfg.backups_dir.parent.mkdir(exist_ok=True)
    world.cfg.backups_dir.write_text("a file where the folder should be")
    with pytest.raises(OSError):
        collect(world, SeedsAdapter())
    assert rows(database.connect(world.cfg), "SELECT id FROM posts") == [("fixture-post-1",)]


# ---------------------------------------------------------------- 5. nothing is lost without a word


def extracted(db):
    return sorted(json.loads(x)["nameJa"] for (x,) in rows(db, "SELECT extracted_json FROM mentions"))


def test_5_a_reel_listed_once_for_each_restaurant(world):
    a, b = candidate("架空亭"), candidate("見本軒", "4-5-6")
    world.seed(post(1, [a]), post(1, [a, b], url=TIKTOK.replace("@fixture", "@fixture1").format(1) + "?_r=1"))
    db, out = collect(world, SeedsAdapter())
    assert extracted(db) == ["架空亭", "見本軒"] and len(rows(db, "SELECT id FROM posts")) == 1
    assert (out["seeds"]["status"], out["seeds"]["posts"]) == ("ok", 1)
    assert collect(world, SeedsAdapter())[1]["seeds"]["changed"] == 0


@pytest.mark.parametrize(
    ("other", "word"),
    [
        ({"candidates": [candidate(category="sushi")]}, "架空亭"),
        ({"publishedAt": "2026-12-02"}, "published_at"),
        ({"creator": {"id": "fixture-b", "name": "B"}}, "creator"),
    ],
)
def test_5_entries_that_disagree_are_reported(world, other, word):
    first = post(1, [candidate()], publishedAt="2026-12-01")
    world.seed(first, first | other)
    db, out = collect(world, SeedsAdapter())
    detail = out["seeds"]["detail"]
    assert (
        out["seeds"]["status"] == "partial" and "listed twice" in detail and word in detail and first["url"] in detail
    )
    assert rows(db, "SELECT creator_id, published_at FROM posts") == [("fixture-creator-1", "2026-12-01")]
    assert '"category": "ramen"' in rows(db, "SELECT extracted_json FROM mentions")[0][0]


def test_5_one_restaurant_twice_in_one_entry_is_reported(world):
    world.seed(post(1, [candidate(price={"minJpy": 900}), candidate(price={"minJpy": 500}), candidate("見本軒")]))
    db, out = collect(world, SeedsAdapter())
    assert out["seeds"]["status"] == "partial" and "different 架空亭, the first" in out["seeds"]["detail"]
    assert extracted(db) == ["架空亭", "見本軒"]
    assert "900" in rows(db, "SELECT group_concat(extracted_json) FROM mentions")[0][0]


def test_5_one_id_for_two_reels_is_reported(world):
    first, second = post(1, [candidate()]), post(2, [candidate()]) | {"id": "fixture-post-1"}
    world.seed(first, second)
    db, out = collect(world, SeedsAdapter())
    assert rows(db, "SELECT url FROM posts") == [(first["url"],)]
    assert out["seeds"]["status"] == "partial"
    assert all(x in out["seeds"]["detail"] for x in ("fixture-post-1", first["url"], second["url"]))


def test_5_a_manual_link_that_is_already_in_the_seeds_is_reported(world):
    world.seed(post(1, [candidate()], url=TIKTOK.format(1)))
    inputs(world, "manual_links.json", {"links": [{"url": TIKTOK.format(1) + "?_r=1", "candidates": [candidate()]}]})
    db, out = collect(world, SeedsAdapter(), ManualLinksAdapter())
    assert out["seeds"]["status"] == "ok" and out["manual_links"]["status"] == "partial"
    assert f"already in seeds, so this entry is not used: {TIKTOK.format(1)}" in out["manual_links"]["detail"]
    assert world.requests == [] and rows(db, "SELECT adapter FROM posts") == [("seeds",)]


def test_5_the_same_for_a_creator_file(world):
    world.seed(post(1, [candidate()]))
    creator_file(world, post(1, [candidate("別の亭")]))
    db, out = collect(world, SeedsAdapter(), CreatorJsonAdapter())
    assert out["creator_json"]["status"] == "partial" and "already in seeds" in out["creator_json"]["detail"]
    assert extracted(db) == ["架空亭"]


# ---------------------------------------------------------------- 6. an English name alone


def test_6_a_candidate_with_only_an_english_name_is_refused(world):
    only = candidate(None, nameEn="Kakutei")
    world.seed(post(1, [only, candidate()]))
    inputs(world, "manual_links.json", {"links": [{"url": INSTAGRAM, "candidates": [only]} | BY_HAND]})
    submit(world, 3, nameJa=None, nameEn="Kakutei")
    db, out = collect(world, SeedsAdapter(), ManualLinksAdapter(), UserSubmissionsAdapter())
    for name in ("seeds", "manual_links", "user_submissions"):
        assert out[name]["status"] == "partial"
        assert "Kakutei: nameEn alone is not enough, give nameJa, nameZh or an alias" in out[name]["detail"]
    assert extracted(db) == ["架空亭"]


@pytest.mark.parametrize("extra", [{"nameZh": "架空亭"}, {"aliases": ["架空亭"]}])
def test_6_any_other_name_is_enough(world, extra):
    world.seed(post(1, [candidate(None, nameEn="Kakutei", **extra)]))
    db, out = collect(world, SeedsAdapter())
    assert out["seeds"]["status"] == "ok" and len(rows(db, "SELECT id FROM mentions")) == 1


# ---------------------------------------------------------------- 7. export between two steps


def test_7_export_after_ingest_without_resolve_is_refused_clearly(world, command):
    world.seed(post(1, [candidate(price={"minJpy": 900})]), post(2, [candidate()]))
    assert run(world.cfg, world.http, only=SEEDS)["status"] == "ok"
    before = world.cfg.dataset_path.read_bytes()
    world.seed(post(2, [candidate()]))
    assert command("ingest")[0] == 0
    code, shown = command("export", "--force")
    assert code == 1 and "post:fixture-post-1" in shown.err and "umamap resolve" in shown.err
    assert "Traceback" not in shown.err and world.cfg.dataset_path.read_bytes() == before
    assert command("resolve")[0] == 0
    assert command("export")[0] == 0


# ---------------------------------------------------------------- 9. links


@pytest.mark.parametrize(
    ("url", "stored"),
    [
        ("https://www.instagram.com/fix.ture_1/reel/AbC-1_/?igsh=x", "https://www.instagram.com/reel/AbC-1_/"),
        ("https://instagram.com/fixture/reel/AbC", "https://www.instagram.com/reel/AbC/"),
    ],
)
def test_9_instagram_links_with_the_name_of_the_user(url, stored):
    assert is_reel("instagram", url) and canonical_url(url) == stored


@pytest.mark.parametrize(
    "url",
    ["https://www.instagram.com/share/reel/AbC/", "https://www.instagram.com/fixture/p/AbC/",
     "https://www.instagram.com/fixture/reel/", "https://www.instagram.com/a/b/reel/AbC/"],
)  # fmt: skip
def test_9_other_instagram_links_are_not_reels(url):
    assert not is_reel("instagram", url)


@pytest.mark.parametrize(
    ("url", "platform", "reason"),
    [
        ("https://vm.tiktok.com/ZMabc/", "tiktok", "paste the full link"),
        ("https://vt.tiktok.com/ZSabc", "tiktok", "paste the full link"),
        ("https://www.tiktok.com/t/ZTabc/", "tiktok", "paste the full link"),
        ("http://fb.watch/a-1/", "facebook", "paste the full link"),
        ("https://www.instagram.com/share/reel/AbC/", "instagram", "paste the full link"),
        ("https://blog.example/?u=vm.tiktok.com/x", "blog", "not a reel"),
        ("https://www.tiktok.com/tag/food", "tiktok", "not a reel"),
        (INSTAGRAM, "tiktok", "a link to instagram, not to tiktok"),
    ],
)
def test_9_the_reason_says_what_to_do(world, url, platform, reason):
    assert reason in reels.why_not_reel(url, platform)
    world.seed(post(1, [candidate()], url=url, platform=platform), post(2, [candidate()]))
    out = run(world.cfg, world.http, only=SEEDS)
    row = out["adapters"][0]
    assert (row["status"], row["notReels"], row["posts"]) == ("partial", 1, 1) and out["status"] == "partial"
    with open(out["report"]) as f:
        assert f"{reason}: {url}" in f.read()


# ---------------------------------------------------------------- 10. asking TikTok

SILENT = {"type": "video", "html": "<iframe></iframe>"}


def tiktok(n, **extra):
    return {"url": TIKTOK.format(n), "candidates": [candidate()]} | extra


def test_10_a_stored_link_is_asked_about_again_only_after_a_new_look(world):
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(200, json=SILENT)
    for _ in range(3):
        _, out = manual(world, tiktok(1, **BY_HAND))
        assert out["status"] == "ok"
    assert len(asked(world, "www.tiktok.com")) == 1
    db, _ = manual(world, tiktok(1, **BY_HAND | {"checkedAt": "2026-12-21T00:00:00Z"}))
    assert len(asked(world, "www.tiktok.com")) == 2
    assert rows(db, "SELECT checked_at FROM posts") == [("2026-12-21T00:00:00Z",)]


def test_10_an_edited_entry_is_stored_without_asking(world):
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(200, json=SILENT)
    manual(world, tiktok(1, **BY_HAND))
    db, out = manual(world, tiktok(1, **BY_HAND) | {"candidates": [candidate("見本軒")]})
    assert extracted(db) == ["見本軒"] and len(asked(world, "www.tiktok.com")) == 1


def test_10_three_failures_in_a_row_stop_the_platform(world):
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(503)
    youtube(world)
    links = [tiktok(n) for n in range(1, 6)] + [tiktok(6, **BY_HAND), {"url": VIDEO}]
    db, out = manual(world, *links)
    assert set(asked(world, "www.tiktok.com")) == {TIKTOK.format(n) for n in (1, 2, 3)}
    assert out["detail"].count("not asked, because tiktok failed 3 times in a row") == 2
    # What a person opened does not need TikTok, and another platform goes on.
    assert {u for (u,) in rows(db, "SELECT url FROM posts")} == {TIKTOK.format(6), VIDEO}


# ---------------------------------------------------------------- 11. entries that go


def urls(db, where="1"):
    return {u for (u,) in rows(db, f"SELECT url FROM posts WHERE {where}")}


def test_11_an_entry_taken_out_of_the_file_goes(world):
    world.seed(post(9, [candidate()]))
    collect(world, SeedsAdapter())
    entries = [{"url": u, "candidates": [candidate()]} | BY_HAND for u in (INSTAGRAM, FACEBOOK)]
    manual(world, *entries)
    seeded = post(9, [])["url"]
    assert urls(manual(world, entries[0])[0]) == {seeded, INSTAGRAM}
    db, out = manual(world)  # the last one: an empty list is a decision
    assert urls(db) == {seeded} and out["status"] == "skipped"
    assert rows(db, "SELECT DISTINCT post_id FROM mentions") == [("fixture-post-9",)]


@pytest.mark.parametrize("trouble", [httpx.Response(503), httpx.Response(429), httpx.Response(200, json=SILENT)])
def test_11_a_failed_check_removes_nothing(world, trouble):
    world.routes["www.tiktok.com"] = answer(None, None)
    manual(world, tiktok(1))
    world.cfg.now = lambda: datetime(2027, 2, 1, tzinfo=UTC)  # old enough to be asked again
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(trouble.status_code, content=trouble.content)
    db, out = manual(world, tiktok(1))
    assert len(asked(world, "www.tiktok.com")) >= 2 and out["status"] == "partial"
    assert rows(db, "SELECT url, available, title FROM posts") == [(TIKTOK.format(1), 1, "Title")]


@pytest.mark.parametrize("content", ["{broken", '{"links": [{"url": "nothing"}]}', None])
def test_11_an_unreadable_or_missing_file_removes_nothing(world, content):
    manual(world, {"url": INSTAGRAM} | BY_HAND)
    path = world.cfg.inputs_dir / "manual_links.json"
    path.write_text(content) if content else path.unlink()
    db, out = collect(world, ManualLinksAdapter())
    assert out["manual_links"]["status"] == ("failed" if content else "skipped") and urls(db) == {INSTAGRAM}


@pytest.mark.parametrize("status", [400, 404])
def test_11_a_video_that_is_gone_is_hidden_until_someone_opens_it_again(world, status):
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(200, json=SILENT)
    manual(world, tiktok(1, **BY_HAND))
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(status)
    later = tiktok(1, **BY_HAND | {"checkedAt": "2026-12-21T00:00:00Z"})
    db, out = manual(world, later)
    assert out["status"] == "partial" and "unavailable" in out["detail"] and TIKTOK.format(1) in out["detail"]
    assert urls(db, "available = 0") == {TIKTOK.format(1)}
    # The entry is older than TikTok's answer, whatever TikTok says now.
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(200, json=SILENT)
    db, out = manual(world, later)
    assert out["status"] == "partial" and urls(db, "available = 0") == {TIKTOK.format(1)}
    again = tiktok(1, **BY_HAND | {"checkedAt": "2026-12-22T00:00:00Z"})
    db, out = manual(world, again)
    assert out["status"] == "ok" and urls(db, "available = 1") == {TIKTOK.format(1)}


@pytest.mark.parametrize("status", [401, 403])
def test_11_a_refusal_does_not_hide_a_stored_video(world, status):
    """It may be about us. The entry is reported, and nothing changes."""
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(200, json=SILENT)
    manual(world, tiktok(1, **BY_HAND))
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(status)
    db, out = manual(world, tiktok(1, **BY_HAND | {"checkedAt": "2026-12-21T00:00:00Z"}))
    assert out["status"] == "partial" and urls(db, "available = 1") == {TIKTOK.format(1)}


def test_11_a_title_from_tiktok_is_checked_again_after_25_days(world):
    world.routes["www.tiktok.com"] = answer(None, None)
    manual(world, tiktok(1))
    manual(world, tiktok(1))
    assert len(asked(world, "www.tiktok.com")) == 1
    world.cfg.now = lambda: datetime(2027, 1, 18, tzinfo=UTC)
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(404)
    db, _ = manual(world, tiktok(1))
    assert urls(db, "available = 0") == {TIKTOK.format(1)}


def test_11_a_youtube_video_is_hidden_on_the_second_day_and_comes_back(world):
    youtube(world)
    db, _ = manual(world, {"url": VIDEO})
    db.execute("UPDATE posts SET title = NULL, metadata_checked_at = '2026-10-01T00:00:00Z'")
    world.routes["www.youtube.com"] = lambda r: httpx.Response(404)
    for day, visible in ((23, 1), (24, 0)):
        world.cfg.now = lambda day=day: datetime(2026, 12, day, tzinfo=UTC)
        db, out = manual(world, {"url": VIDEO})
        assert out["status"] == "partial" and urls(db) == {VIDEO}
        refresh_youtube(db, world.http, world.cfg)
        assert rows(db, "SELECT available FROM posts") == [(visible,)]
    youtube(world)
    db, _ = manual(world, {"url": VIDEO})
    assert rows(db, "SELECT available, title, unavailable_day FROM posts") == [(1, "Title", None)]


# ---------------------------------------------------------------- 12 and a link that cannot be read


def test_12_the_message_explains_single_branch(world):
    world.seed(post(1, [candidate("架空商店")]))
    _, out = collect(world, SeedsAdapter())
    assert "架空商店: put the branch in branchJa" in out["seeds"]["detail"]
    assert "only one shop of that name" in out["seeds"]["detail"] and "singleBranch" in out["seeds"]["detail"]


def test_a_link_that_cannot_be_read_does_not_stop_the_other_submissions(world):
    submit(world, 1)
    submit(world, 2)
    path = world.cfg.submissions_dir / "1.json"
    path.write_text(path.read_text().replace("https://www.tiktok.com/@visitor/video/901", "https://[broken/1"))
    db, out = collect(world, UserSubmissionsAdapter())
    assert (out["user_submissions"]["status"], out["user_submissions"]["posts"]) == ("partial", 1)


def test_ids_of_creators_and_of_known_channels_do_not_change():
    """The stored link of a channel is written as before, so its id is the same as in the current dataset."""
    short = SourcePost.model_validate(by({"url": "https://www.youtube.com/@GouNoShima"}, 1))
    assert creator_id(short) == "youtube-aefd22d5e447"
