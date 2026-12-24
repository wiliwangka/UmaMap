"""Search through the official YouTube API, with simulated answers only."""

import json

import httpx
import pytest
from conftest import candidate, post

from umamap import db as database
from umamap.adapters.files import SeedsAdapter
from umamap.http import FetchError, SourceBlocked
from umamap.run import run
from umamap.shorts import find_shorts

KEY = "fixture-secret"


def video(vid, description="", duration="PT45S", paid=False, title="架空亭"):
    return {
        "id": vid, "contentDetails": {"duration": duration},
        "snippet": {"title": title, "description": description, "publishedAt": "2026-12-01T00:00:00Z",
                    "channelId": "UC" + "a" * 22, "channelTitle": "C"},
        "paidProductPlacementDetails": {"hasPaidProductPlacement": paid},
    }  # fmt: skip


def vid(n):
    return f"fixture-{n:03d}"


@pytest.fixture
def search(world):
    """Runs one search over the given videos. `status` is what YouTube answers."""
    world.cfg.env = {"YOUTUBE_API_KEY": KEY}

    def ask(*videos, status=200, listed=None):
        ids = listed or [v["id"] for v in videos]

        def answer(request):
            if request.url.path.endswith("/search"):
                return httpx.Response(status, json={"items": [{"id": {"videoId": i}} for i in ids]})
            asked = request.url.params["id"].split(",")
            return httpx.Response(200, json={"items": [v for v in videos if v["id"] in asked]})

        world.routes["www.googleapis.com"] = answer
        db = database.connect(world.cfg)
        try:
            return find_shorts(db, world.cfg, world.http, "見本 グルメ")
        finally:
            db.close()

    return ask


def saved(world):
    return json.loads((world.cfg.work_dir / "shorts.json").read_text(encoding="utf-8"))


def test_without_a_key_nothing_is_asked(world, search):
    world.cfg.env = {}
    with pytest.raises(FetchError, match="YOUTUBE_API_KEY"):
        search(video(vid(1)))
    assert world.requests == []


def test_keeps_unpaid_shorts_that_are_not_known(world, search):
    world.seed(post(1, [candidate()], "youtube", url=f"https://www.youtube.com/shorts/{vid(9)}"))
    out = search(
        video(vid(1), "【住所】東京都架空区見本町1-2-3 #PRIME"), video(vid(2), duration="PT3M1S"),
        video(vid(3), paid=True), video(vid(4), "おいしい ＃ＰＲ"), video(vid(5), "#PR案件"),
        video(vid(6), duration="PT3M"), video(vid(7), duration="P0D"), video(vid(9)),
        {"id": vid(8), "snippet": {}}, listed=[*(vid(n) for n in range(1, 11)), None],
    )  # fmt: skip
    assert set(saved(world)) == {vid(1), vid(6)}
    assert out["skipped"] == {"known": 1, "gone": 1, "too long": 2, "paid": 3, "unclear": 1}
    assert out["new"] == 2 and out["withAddress"] == 1
    assert saved(world)[vid(1)]["url"] == f"https://www.youtube.com/shorts/{vid(1)}"
    assert vid(9) not in world.requests[1].url.params["id"]


def test_key_stays_out_of_urls_and_the_file(world, search):
    search(video(vid(1)))
    assert all(r.headers["x-goog-api-key"] == KEY and KEY not in str(r.url) for r in world.requests)
    assert KEY not in (world.cfg.work_dir / "shorts.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("cap", ["YOUTUBE_DAILY_QUOTA_CAP", "YOUTUBE_DAILY_SEARCH_CAP"])
def test_quota_cap_stops_before_asking(world, search, cap):
    """Searches have a daily limit of their own. One that is not made counts for neither."""
    world.cfg.env = {"YOUTUBE_API_KEY": KEY, cap: "1"}
    search(video(vid(1)))
    asked = len(world.requests)
    with pytest.raises(FetchError, match="quota cap"):
        search(video(vid(2)))
    assert len(world.requests) == asked
    db = database.connect(world.cfg)
    used = {r["provider"]: r["units"] for r in db.execute("SELECT * FROM api_quota")}
    db.close()
    assert used == {"youtube": 1, "youtube_search": 1}


def test_an_answer_without_items_keeps_the_file(world, search):
    search(video(vid(1)))
    world.routes["www.googleapis.com"] = lambda r: httpx.Response(200, json={"items": None})
    db = database.connect(world.cfg)
    assert find_shorts(db, world.cfg, world.http, "x")["inFile"] == 1
    db.close()


def test_a_saved_short_goes_when_it_becomes_paid_or_is_gone_or_listed(world, search):
    search(*(video(vid(n)) for n in range(1, 5)))
    world.seed(post(1, [candidate()], "youtube", url=f"https://www.youtube.com/shorts/{vid(3)}"))
    out = search(video(vid(1), "#PR"), video(vid(5)), listed=[vid(1), vid(2), vid(5)])
    assert set(saved(world)) == {vid(4), vid(5)} and out["new"] == 1


def age(world, *ids):
    body = saved(world)
    for i in ids:
        body[i]["foundAt"] = "2026-11-20T00:00:00Z"
    (world.cfg.work_dir / "shorts.json").write_text(json.dumps(body), encoding="utf-8")


def test_old_entries_go_without_a_successful_search(world, search):
    search(video(vid(1)), video(vid(2)))
    age(world, vid(1))
    body = saved(world)
    body[vid(2)] = {"foundAt": body[vid(2)]["foundAt"]}  # edited by hand
    (world.cfg.work_dir / "shorts.json").write_text(json.dumps(body), encoding="utf-8")
    assert search(video(vid(3)))["inFile"] == 2
    world.cfg.env = {}
    with pytest.raises(FetchError, match="YOUTUBE_API_KEY"):
        search()
    assert set(saved(world)) == {vid(2), vid(3)}
    age(world, vid(2), vid(3))
    run(world.cfg, world.http, only=[])
    assert saved(world) == {}


def test_a_damaged_file_does_not_stop_the_run(world):
    world.cfg.work_dir.mkdir(parents=True, exist_ok=True)
    (world.cfg.work_dir / "shorts.json").write_text("{", encoding="utf-8")
    world.seed(post(1, [candidate()]))
    out = run(world.cfg, world.http, only=[SeedsAdapter()])
    assert out["status"] == "partial" and "shorts.json is damaged" in out["shorts"] and out["export"]


def test_a_damaged_file_is_named_before_anything_is_asked(world, search):
    world.cfg.work_dir.mkdir(parents=True, exist_ok=True)
    file = world.cfg.work_dir / "shorts.json"
    for text in ("{", '{"a": {}}', "[]"):
        file.write_text(text, encoding="utf-8")
        with pytest.raises(FetchError, match="shorts.json is damaged"):
            search(video(vid(1)))
        assert file.read_text(encoding="utf-8") == text
    assert world.requests == []


@pytest.mark.parametrize(("status", "error"), [(403, SourceBlocked), (400, FetchError)])
def test_a_refusal_is_reported_and_keeps_the_file(world, search, status, error):
    search(video(vid(1)))
    with pytest.raises(error, match=str(status)):
        search(video(vid(2)), status=status)
    assert set(saved(world)) == {vid(1)}
