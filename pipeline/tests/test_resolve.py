import json

import httpx
import pytest
from conftest import LAT, LNG, M, candidate, fake_poi, post

from umamap import adapters
from umamap import db as database
from umamap.gsi import judge
from umamap.normalize import parse_address
from umamap.run import run


def shorts(request):
    """YouTube's answer about a Short. Each one has its own channel."""
    link = f"https://www.youtube.com/@{request.url.params['url'][-3:]}"
    return httpx.Response(200, json={"title": "Video", "author_name": "Channel", "author_url": link})


def go(world):
    out = run(world.cfg, world.http, only=[adapters.registry()[0]])
    assert out["status"] == "ok", out
    data = json.loads(world.cfg.dataset_path.read_text())
    db = database.connect(world.cfg)
    queue = {r["item_key"]: r["reason"].split(",") for r in db.execute(
        "SELECT * FROM review_queue WHERE status = 'open'")}  # fmt: skip
    db.close()
    return {b["id"]: b for b in data["branches"]}, queue


def test_publishes_when_both_sources_agree(world):
    world.osm([fake_poi(1, "架空亭", 10, opening_hours="Mo-Su 10:00-20:00", website="javascript:alert(1)")])
    world.seed(post(1, [candidate()]))
    branches, queue = go(world)
    b = branches["fixture-kakutei"]
    assert b["verification"]["status"] == "two_sources"
    assert b["lat"] == pytest.approx(LAT + 10 * M)  # the OSM point, not the GSI one
    assert b["openingHours"]["source"] == "osm"
    assert b["website"] is None
    assert b["walkIn"] is None and b["price"] is None
    assert queue == {}


def test_same_branch_across_sources_merges(world):
    world.seed(post(1, [candidate()]), post(2, [candidate("架空亭 ")]))
    branches, _ = go(world)
    assert [m["postId"] for m in branches["fixture-kakutei"]["mentions"]] == ["fixture-post-1", "fixture-post-2"]


def test_same_name_in_another_place_stays_separate(world):
    world.places["4-5-6"] = (LAT + 600 * M, LNG)
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "架空亭", 600)])
    world.seed(post(1, [candidate(branchSlug="a")]), post(2, [candidate(numbers="4-5-6", branchSlug="b")]))
    branches, _ = go(world)
    assert set(branches) == {"fixture-kakutei-a", "fixture-kakutei-b"}
    assert {b["restaurantId"] for b in branches.values()} == {"fixture-kakutei"}


def test_named_branches_near_each_other_stay_separate(world):
    world.places["4-5-6"] = (LAT + 50 * M, LNG)
    world.osm([fake_poi(1, "架空亭", branch="本店"), fake_poi(2, "架空亭", 50, branch="別邸")])
    world.seed(post(1, [candidate(branchJa="本店", branchSlug="a"),
                        candidate(numbers="4-5-6", branchJa="別邸", branchSlug="b")]))  # fmt: skip
    branches, _ = go(world)
    assert len(branches) == 2


def test_mention_without_address(world):
    world.routes["www.youtube.com"] = shorts
    video = {"platform": "youtube", "title": "Video"}
    world.seed(
        post(1, [candidate(branchJa="本店", branchSlug="honten")]),
        post(2, [candidate(numbers=None, branchJa="本店")], **video),
        post(3, [candidate(numbers=None)], **video),
        post(4, [candidate("無関係食堂", None, restaurantSlug="fixture-other")], **video),
    )
    branches, queue = go(world)
    assert [m["postId"] for m in branches["fixture-kakutei-honten"]["mentions"]] == ["fixture-post-1", "yt-fixture-v02"]
    assert sorted(queue.values()) == [["branch_unspecified"], ["no_address"]]


def test_single_branch_restaurant_accepts_unnamed_mention(world):
    world.routes["www.youtube.com"] = shorts
    world.seed(
        post(1, [candidate(singleBranch=True)]), post(2, [candidate(numbers=None)], platform="youtube", title="Video")
    )
    branches, _ = go(world)
    assert len(branches["fixture-kakutei"]["mentions"]) == 2


@pytest.mark.parametrize(
    ("places", "reason"),
    [
        ([], "no_osm_match"),
        ([fake_poi(1, "架空亭", 170)], "no_osm_match"),
        ([fake_poi(1, "別の店")], "no_osm_match"),
        ([fake_poi(1, "架空亭", branch="銀座店")], "no_osm_match"),
        ([fake_poi(1, "架空亭", addr__neighbourhood="一丁目", addr__block_number="9", addr__housenumber="9")],
         "osm_address_conflict"),
        ([fake_poi(1, "架空亭", 80, addr__neighbourhood="一丁目", addr__block_number="9")], "osm_address_conflict"),
        ([fake_poi(1, "架空亭", 60), fake_poi(2, "架空亭", -60)], "osm_ambiguous"),
    ],
)  # fmt: skip
def test_gate_refuses_bad_osm_evidence(world, places, reason):
    world.osm(places)
    world.seed(post(1, [candidate(branchJa="上野店")]))
    branches, queue = go(world)
    assert branches == {}
    assert reason in queue["branch:fixture-kakutei"]


def test_gate_refuses_unknown_address(world):
    world.seed(post(1, [candidate(numbers="8-8-8")]))
    branches, queue = go(world)
    assert branches == {} and queue["branch:fixture-kakutei"] == ["gsi_no_result"]


def test_gsi_answer_must_match_the_numbers():
    asked = parse_address("東京都架空区見本町1-2-3")

    def level(title):
        return judge(asked, [{"title": title, "lat": 1, "lng": 1}], "t").level

    assert level("東京都架空区見本町一丁目２番３号") == "building"
    assert level("東京都架空区見本町一丁目２番") == "block"
    assert level("東京都架空区見本町") == "mismatch"
    assert level("東京都架空区見本町一丁目２番４号") == "mismatch"
    assert level("東京都別区見本町一丁目２番３号") == "mismatch"
    assert level("千葉県架空区見本町一丁目２番３号") == "mismatch"
    lot = parse_address("東京都架空区見本町1-19")
    assert judge(lot, [{"title": "東京都架空区見本町１番地", "lat": 1, "lng": 1}], "t").level == "block"


def test_two_restaurants_with_one_address_go_to_review(world):
    world.seed(post(1, [candidate(), candidate("別名食堂", restaurantSlug="fixture-other")]))
    branches, queue = go(world)
    assert branches == {}
    assert all("shared_address" in reasons for reasons in queue.values()) and len(queue) == 2


@pytest.mark.parametrize(("name", "numbers"), [("架空亭", "145"), ("架空もつ肉店", "1-2-3"), ("架空もつ肉店", "145")])
def test_reels_of_a_listed_shop_with_one_address_are_one_place(world, name, numbers):
    """145 is a whole address in some old towns, and もつ肉店 looks like a branch."""
    shop = candidate(name, numbers, restaurantSlug="fixture-shop", singleBranch=True)
    world.seed(post(1, [shop]), post(2, [shop]), post(3, [shop]))
    branches, queue = go(world)
    assert len(branches) + len(queue) == 1


def test_gsi_outage_queues_and_is_retried(world):
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(503)
    world.seed(post(1, [candidate()]))
    branches, queue = go(world)
    assert branches == {} and queue["branch:fixture-kakutei"] == ["gsi_unavailable"]
    world.routes.clear()
    branches, queue = go(world)
    assert set(branches) == {"fixture-kakutei"} and queue == {}


def test_every_published_fact_has_provenance(world):
    world.seed(post(1, [candidate(lastOrder="21:00", ticketMachine=True, price={"minJpy": 900})]))
    go(world)
    db = database.connect(world.cfg)
    rows = db.execute("SELECT field, source, retrieved_at FROM provenance").fetchall()
    assert {"address", "location", "last_order", "ticket_machine", "price", "name_ja"} <= {r["field"] for r in rows}
    assert all(r["source"] and r["retrieved_at"] for r in rows)
