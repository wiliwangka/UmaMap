"""Reading whole channels through the official YouTube API, with simulated answers only."""

import json

import httpx
import pytest
from conftest import candidate, fake_poi, post

from umamap import db as database
from umamap.adapters.files import SeedsAdapter
from umamap.channels import SEEDS, Scanner, addresses, link_shorts, look_up, scan
from umamap.http import FetchError
from umamap.run import run

KEY = "fixture-secret"
CHANNEL = "UC" + "f" * 22
HOME = f"https://www.youtube.com/channel/{CHANNEL}"
KNOWN = "【架空亭】\n住所：東京都架空区見本町1-2-3"


def vid(n):
    return f"fixture-{n:03d}"


def video(n, description="", title="おいしい店", day="2026-12-01", seconds=45, paid=False, shape=(562, 1000)):
    return {"id": vid(n), "title": title, "description": description, "publishedAt": f"{day}T00:00:00Z",
            "seconds": seconds, "paid": paid, "shape": shape}  # fmt: skip


@pytest.fixture
def channel(world):
    """Runs one scan of a channel with these videos, newest first, in pages of `size`."""
    world.cfg.env = {"YOUTUBE_API_KEY": KEY}
    world.cfg.inputs_dir.mkdir(parents=True, exist_ok=True)
    (world.cfg.inputs_dir / "youtube_channels.json").write_text(json.dumps({"channels": [{"id": CHANNEL}]}))
    world.seed(post(1, [candidate(singleBranch=True)]))
    # As after an earlier run: the address of the known shop is in the cache.
    run(world.cfg, world.http, only=[SeedsAdapter()])

    def ask(*videos, size=50, pages=20, status=200, reason=None, name="C", searches=0, names=0, fail=()):
        """`status` and `reason` are what YouTube answers, to the calls named in `fail` or to all."""

        def answer(request):
            p, method = request.url.params, request.url.path.rsplit("/", 1)[1]
            if status != 200 and (not fail or method in fail):
                return httpx.Response(status, json={"error": {"errors": [{"reason": reason}]}} if reason else {})
            if method == "search":
                return httpx.Response(200, json={"items": []})
            if request.url.path.endswith("/playlistItems"):
                at = int(p.get("pageToken", "0"))
                items = [{"snippet": {k: v[k] for k in ("title", "description", "publishedAt")}
                          | {"resourceId": {"videoId": v["id"]}}} for v in videos[at : at + size]]  # fmt: skip
                return httpx.Response(200, json={"items": items} | (
                    {"nextPageToken": str(at + size)} if at + size < len(videos) else {}))  # fmt: skip
            assert request.url.path.endswith("/videos")
            return httpx.Response(200, json={"items": [{
                "id": v["id"], "contentDetails": {"duration": f"PT{v['seconds'] // 60}M{v['seconds'] % 60}S"},
                "snippet": {k: v[k] for k in ("title", "description", "publishedAt")}
                | {"channelId": CHANNEL, "channelTitle": name},
                "paidProductPlacementDetails": {"hasPaidProductPlacement": v["paid"]},
                "player": {"embedWidth": str(v["shape"][0]), "embedHeight": str(v["shape"][1])},
            } for v in videos if v["id"] in p["id"].split(",")]})  # fmt: skip

        world.routes["www.googleapis.com"] = answer
        world.requests.clear()
        db = database.connect(world.cfg)
        try:
            return scan(db, world.cfg, world.http_once, world.http, pages, searches, names)
        finally:
            db.close()

    return ask


def saved(world):
    return json.loads((world.cfg.work_dir / "channel_matches.json").read_text(encoding="utf-8"))


def asked(world, method):
    return [r for r in world.requests if r.url.path.endswith("/" + method)]


@pytest.mark.parametrize(("text", "found"), [
    ("〒110-0005 東京都台東区上野6-4-14 1F", ["東京都台東区上野6-4-14"]),
    ("住所台東区上野3ー17ー7", ["東京都台東区上野3-17-7"]),
    ("東京都 台東区 上野３丁目１７番７号", ["東京都台東区上野3-17-7"]),
    ("横浜市中区野毛町1-2", ["神奈川県横浜市中区野毛町1-2"]),
    ("①架空亭 台東区上野1-2-3\n②見本亭 港区芝1-2-3", ["東京都台東区上野1-2-3", "東京都港区芝1-2-3"]),
    ("東京都台東区の名店3選", []),
    ("大阪市北区梅田1-2-3", ["大阪府大阪市北区梅田1-2-3"]),  # not the 北区 of Tokyo
    ("大阪北区梅田1-2-3", []),
    ("大阪府東大阪市見本町1-2-3", ["大阪府東大阪市見本町1-2-3"]),
    ("東大阪市見本町1-2-3", []),
    ("名古屋市港区港町1-2 福岡市中央区見本1-2-3", ["愛知県名古屋市港区港町1-2", "福岡県福岡市中央区見本1-2-3"]),
])  # fmt: skip
def test_addresses_in_free_text(text, found):
    assert [b.address.query for b in addresses(text)] == found


def test_a_known_shop_is_linked_and_joins_its_place(world, channel):
    out = channel(video(1, KNOWN), video(2, "日常の動画です"))
    assert out["inFile"] == {"linked": 1, "new": 0, "labelled": 0, "unclear": 0, "waiting": 0}
    assert out["videosRead"] == 2 and out["withSignal"] == 1
    assert link_shorts(world.cfg)["added"] == 1
    text = (world.cfg.seeds_dir / SEEDS).read_text(encoding="utf-8")
    assert "おいしい店" not in text and KEY not in text  # YouTube titles may not be kept
    world.routes["www.youtube.com"] = lambda r: httpx.Response(200, json={
        "title": "t", "author_name": "C", "author_url": HOME, "width": 113, "height": 200})  # fmt: skip
    result = run(world.cfg, world.http, only=[SeedsAdapter()])
    assert result["export"], result
    branches = json.loads(world.cfg.dataset_path.read_text(encoding="utf-8"))["branches"]
    assert [b["id"] for b in branches] == ["fixture-kakutei"] and len(branches[0]["mentions"]) == 2
    assert link_shorts(world.cfg)["added"] == 0  # a second time changes nothing


def test_a_shop_from_the_map_is_new_and_needs_a_flag(world, channel):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500)])
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    assert channel(video(1, "見本食堂\n東京都架空区見本町9-9-9"))["inFile"]["new"] == 1
    assert link_shorts(world.cfg)["newPlacesNotAdded"] == 1
    assert not (world.cfg.seeds_dir / SEEDS).exists()
    assert link_shorts(world.cfg, include_new=True)["added"] == 1
    entry = json.loads((world.cfg.seeds_dir / SEEDS).read_text(encoding="utf-8"))["posts"][0]["candidates"]
    assert entry == [{"nameJa": "見本食堂", "category": "other", "address": "東京都架空区見本町9-9-9"}]


@pytest.mark.parametrize(
    ("name", "added"),
    [("見本飯店", 1), ("見本精肉店", 1), ("見本生煎店", 1), ("見本商店", 0), ("見本焼肉店", 0), ("見本仮町店", 0)],
)
def test_a_trade_that_ends_like_a_branch(world, channel, name, added):
    """飯店 is part of the name. 商店 is often a chain, so its branch must be known."""
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, name, 500)])
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    channel(video(1, f"{name}\n東京都架空区見本町9-9-9", title=name))
    assert saved(world)[vid(1)]["status"] == "new"
    assert link_shorts(world.cfg, include_new=True)["added"] == added
    if added:
        rebuild(world)
        branches = json.loads(world.cfg.dataset_path.read_text(encoding="utf-8"))["branches"]
        assert sorted((b["nameJa"], len(b["mentions"])) for b in branches) == sorted([("架空亭", 1), (name, 1)])


def test_a_trade_name_at_two_addresses_stays_out(world, channel):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本飯店", 500), fake_poi(3, "見本飯店", 2000)])
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    world.places["8-8-8"] = (35.7000 + 2000 / 111_195, 139.7000)
    channel(
        video(1, "見本飯店\n東京都架空区見本町9-9-9", day="2026-12-01"),
        video(2, "見本飯店\n東京都架空区見本町8-8-8", day="2026-12-10"),
    )
    out = link_shorts(world.cfg, include_new=True)
    assert out["added"] == 1 and "a newer Short gives" in out["refused"][0]


def from_many_channels(world):
    """Every saved Short gets a channel of its own."""
    path = world.cfg.work_dir / "channel_matches.json"
    matches = saved(world)
    for n, m in enumerate(matches.values()):
        m["channelUrl"] = f"https://www.youtube.com/channel/UC{n:022d}"
    path.write_text(json.dumps(matches), encoding="utf-8")


def names_and_reels(world):
    rebuild(world)
    branches = json.loads(world.cfg.dataset_path.read_text(encoding="utf-8"))["branches"]
    return sorted((b["nameJa"], len(b["mentions"])) for b in branches)


@pytest.mark.parametrize(("here", "there", "metres", "added"), [
    (["07-01", "12-01", "12-05"], ["09-01", "09-15"], 2000, 5),  # both in use at the same time: two shops
    (["07-01", "07-20", "08-01"], ["12-01"], 2000, 1),  # it has moved from here to there
    (["12-01", "12-10"], ["07-01"], 2000, 2),  # and from there to here
    (["07-01", "10-01"], ["08-01", "12-01"], 2000, 1),  # the one Short of October shows an old visit
    (["07-01", "12-01", "12-05"], ["07-10", "07-15"], 2000, 2),  # 14 days are not enough
    (["07-01", "12-01", "12-05"], ["09-01", "09-15"], 800, 2),  # 300 m apart: one shop with two spellings
])  # fmt: skip
def test_two_shops_of_one_name_or_one_that_moved(world, channel, monkeypatch, here, there, metres, added):
    monkeypatch.setattr("umamap.channels.OWN_SHOP", 99)  # one channel shows them all here
    name = "見本食堂"
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, name, 500), fake_poi(3, name, metres)])
    for numbers, north in (("9-9-9", 500), ("8-8-8", metres)):
        world.places[numbers] = (35.7000 + north / 111_195, 139.7000)
    days = [(d, "9-9-9") for d in here] + [(d, "8-8-8") for d in there]
    channel(*(video(n, f"{name}\n東京都架空区見本町{at}", day=f"2026-{d}") for n, (d, at) in enumerate(days, 1)))
    assert {m["status"] for m in saved(world).values()} == {"new"}
    from_many_channels(world)
    out = link_shorts(world.cfg, include_new=True)
    assert out["added"] == added, out["refused"]
    if added == 5:
        assert names_and_reels(world) == [("架空亭", 1), (name, 2), (name, 3)]


@pytest.mark.parametrize(("listed", "branch", "days", "added"), [
    ({}, None, ["07-20", "12-01", "12-05"], 3),  # a second shop of a listed name
    ({}, None, ["11-20", "12-01", "12-05"], 0),  # the listed one may have moved there
    ({"singleBranch": True}, None, ["07-20", "12-01", "12-05"], 0),  # our list says that it is the only one
    ({"branchJa": "本店"}, "本店", ["07-20", "12-01", "12-05"], 0),  # one branch has one address
    ({"branchJa": "本店"}, "見本町店", ["11-20", "12-01", "12-05"], 3),
])  # fmt: skip
def test_a_second_shop_beside_a_listed_one(world, channel, monkeypatch, listed, branch, days, added):
    monkeypatch.setattr("umamap.channels.OWN_SHOP", 99)
    shop = candidate(**listed)
    world.seed(*(post(n, [shop], publishedAt=f"2026-{d}T00:00:00Z") for n, d in ((1, "07-01"), (2, "10-01"))))
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "架空亭", 1500, branch=branch)])
    world.places["9-9-9"] = (35.7000 + 1500 / 111_195, 139.7000)
    channel(*(video(n, "架空亭\n東京都架空区見本町9-9-9", day=f"2026-{d}") for n, d in enumerate(days, 1)))
    assert {m["status"] for m in saved(world).values()} == {"new"}
    from_many_channels(world)
    out = link_shorts(world.cfg, include_new=True)
    assert out["added"] == added, out["refused"]
    assert names_and_reels(world) == [("架空亭", 2)] + ([("架空亭", 3)] if added else [])


@pytest.mark.parametrize(("name", "added"), [("架空亭", 1), ("架空亭 見本町店", 1), ("別の店", 0)])
def test_a_closure_search_shows_that_a_second_shop_is_there(world, channel, name, added):
    """One channel alone could show an old visit. The search can be saved with the branch or without it."""
    dates = ((1, "07-01"), (2, "10-01"))
    world.seed(*(post(n, [candidate()], publishedAt=f"2026-{d}T00:00:00Z") for n, d in dates))
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "架空亭", 1500, branch="見本町店")])
    world.places["9-9-9"] = (35.7000 + 1500 / 111_195, 139.7000)
    channel(video(1, "架空亭\n東京都架空区見本町9-9-9", day="2026-07-20"))
    entry = {"name": name, "address": "東京都架空区見本町9-9-9", "checkedAt": "2026-12-01", "source": "https://e.test"}
    (world.cfg.pipeline_dir / "still_open.json").write_text(json.dumps([entry]), encoding="utf-8")
    assert link_shorts(world.cfg, include_new=True)["added"] == added


def test_a_shop_at_the_address_of_a_listed_one_is_left_to_a_person(world, channel):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂")])
    channel(video(1, "見本食堂\n東京都架空区見本町1-2-3"))
    assert "another shop is listed" in saved(world)[vid(1)]["reason"]


def test_the_floor_of_our_own_entry_is_kept(world, channel):
    world.seed(post(1, [candidate(singleBranch=True, address="東京都架空区見本町1-2-3 見本ビル2F")]))
    channel(video(1, KNOWN))
    assert saved(world)[vid(1)]["places"][0]["candidate"]["address"] == "東京都架空区見本町1-2-3 見本ビル2F"


def test_a_new_shop_without_an_address_is_unclear(world, channel):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500, branch="見本店", phone="+81-3-1234-5678")])
    out = channel(video(1, "見本食堂 見本店"), video(2, "見本食堂 03-1234-5678"))
    assert out["inFile"] == {"linked": 0, "new": 0, "labelled": 0, "unclear": 2, "waiting": 0}


@pytest.mark.parametrize("description", [
    "別の店\n東京都架空区見本町1-2-3",  # the address of a known shop, but not its name
    "架空亭",  # only a name
    "①架空亭\n東京都架空区見本町1-2-3\n②見本食堂\n東京都架空区見本町9-9-9",  # copied from a longer video
])  # fmt: skip
def test_doubt_never_links(world, channel, description):
    assert channel(video(1, description))["inFile"]["linked"] == 0


def test_the_title_picks_the_shop_out_of_a_list(world, channel):
    text = "①架空亭\n東京都架空区見本町1-2-3\n②見本食堂\n東京都架空区見本町9-9-9"
    assert channel(video(1, text, title="架空亭が最高"))["inFile"]["linked"] == 1


def test_paid_long_and_wide_videos_are_left_out(world, channel):
    out = channel(video(1, KNOWN, paid=True), video(2, KNOWN, seconds=181), video(3, KNOWN, shape=(1777, 1000)),
                  video(4, KNOWN + "\n#PR"))  # fmt: skip
    assert saved(world) == {} and out["skipped"] == {"paid": 2, "too long": 1, "not vertical": 1}


def test_a_channel_that_shows_one_shop_all_the_time_is_not_trusted(world, channel):
    assert channel(*(video(n, KNOWN) for n in range(5)))["inFile"] == {
        "linked": 0, "new": 0, "labelled": 0, "unclear": 5, "waiting": 0}  # fmt: skip


def test_the_next_run_reads_new_videos_and_then_the_older_ones(world, channel):
    old = [video(n, day=f"2026-10-{30 - n:02d}") for n in range(8)]
    channel(*old, size=2, pages=2)
    assert len(asked(world, "playlistItems")) == 2
    channel(video(90, KNOWN, day="2026-12-22"), *old, size=2, pages=9)
    assert [r.url.params.get("pageToken") for r in asked(world, "playlistItems")] == [None, "4", "6", "8"]
    assert set(saved(world)) == {vid(90)}
    channel(video(90, KNOWN, day="2026-12-22"), *old, size=2)
    assert len(asked(world, "playlistItems")) == 1  # everything older has been read


def test_the_quota_cap_stops_the_run_and_keeps_what_was_found(world, channel):
    world.cfg.env = {"YOUTUBE_API_KEY": KEY, "YOUTUBE_DAILY_QUOTA_CAP": "2"}
    out = channel(video(1, KNOWN))
    assert out["status"] == "ok" and out["unitsUsed"] == 2
    out = channel(video(2, KNOWN))
    assert out["status"] == "partial" and "quota cap" in out["stopped"] and world.requests == []
    assert set(saved(world)) == {vid(1)}


def test_an_address_that_cannot_be_looked_up_waits_for_the_next_run(world, channel):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500)])
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    text = "見本食堂\n東京都架空区見本町9-9-9"
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(500)
    assert channel(video(1, text))["inFile"]["waiting"] == 1
    del world.routes["msearch.gsi.go.jp"]
    assert channel(video(1, text))["inFile"] == {"linked": 0, "new": 1, "labelled": 0, "unclear": 0, "waiting": 0}


def test_waiting_addresses_are_looked_up_without_youtube_and_the_newest_first(world, channel):
    names = {2: "見本食堂", 3: "仮食堂"}
    world.osm([fake_poi(1, "架空亭"), *(fake_poi(n, name, 300 * n) for n, name in names.items())])
    for n in names:
        world.places[f"{n}-9-9"] = (35.7000 + 300 * n / 111_195, 139.7000)
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(500)
    channel(*(video(n, f"{x}\n東京都架空区見本町{n}-9-9", day=f"2026-11-0{n}") for n, x in names.items()))
    del world.routes["msearch.gsi.go.jp"], world.cfg.env["YOUTUBE_API_KEY"]
    world.requests.clear()
    out = look_up(world.cfg, world.http, lookups=1)
    assert out["inFile"]["new"] == out["inFile"]["waiting"] == 1 and "limit" in out["gsi"]
    assert saved(world)[vid(3)]["status"] == "new"
    assert {r.url.host for r in world.requests} == {"msearch.gsi.go.jp"}
    out = look_up(world.cfg, world.http)
    assert out["inFile"]["new"] == 2 and out["gsi"] == "ok"


def test_one_address_that_fails_does_not_stop_the_others_but_an_outage_does(world, channel):
    for n in range(2, 8):
        world.places[f"{n}-9-9"] = (35.7000 + 300 * n / 111_195, 139.7000)
    world.osm([fake_poi(1, "架空亭"), *(fake_poi(n, f"見本食堂{n}", 300 * n) for n in range(2, 8))])
    asked, bad = [], {"2-9-9", "4-9-9", "6-9-9"}

    def answer(request):
        asked.append(request.url.params["q"][-5:])
        return httpx.Response(400) if asked[-1] in bad else None

    world.routes["msearch.gsi.go.jp"] = answer
    out = channel(*(video(n, f"見本食堂{n}\n東京都架空区見本町{n}-9-9") for n in range(2, 8)))
    assert out["inFile"]["waiting"] == 3 and out["gsi"] != "ok" and len(set(asked)) == 6
    world.cfg.gsi_cache_path.unlink()
    bad |= {f"{n}-9-9" for n in range(2, 8)}
    asked.clear()
    assert look_up(world.cfg, world.http)["inFile"]["waiting"] == 6 and len(set(asked)) == 3


def test_without_a_key_nothing_is_asked(world, channel):
    world.cfg.env = {}
    with pytest.raises(FetchError, match="YOUTUBE_API_KEY"):
        channel(video(1, KNOWN))
    assert world.requests == []


def test_a_refused_key_is_reported(world, channel):
    out = channel(video(1, KNOWN), status=403)
    assert out["status"] == "partial" and "403" in out["stopped"]


def test_the_key_stays_out_of_urls_and_files(world, channel):
    channel(video(1, KNOWN))
    youtube = [r for r in world.requests if r.url.host == "www.googleapis.com"]
    assert youtube and all(r.headers["x-goog-api-key"] == KEY and KEY not in str(r.url) for r in youtube)
    assert all(KEY not in f.read_text(encoding="utf-8") for f in world.cfg.work_dir.glob("*.json"))


def test_old_matches_are_deleted_by_every_run(world, channel):
    channel(video(1, KNOWN))
    body = saved(world)
    body[vid(1)]["foundAt"] = "2026-11-20T00:00:00Z"
    (world.cfg.work_dir / "channel_matches.json").write_text(json.dumps(body), encoding="utf-8")
    run(world.cfg, world.http, only=[])
    assert saved(world) == {}


def only(world):
    body = saved(world)
    assert len(body) == 1
    return next(iter(body.values()))


def published(world):
    branches = json.loads(world.cfg.dataset_path.read_text(encoding="utf-8"))["branches"]
    return {b["id"]: len(b["mentions"]) for b in branches}


def rebuild(world):
    world.routes["www.youtube.com"] = lambda r: httpx.Response(200, json={
        "title": "t", "author_name": "C", "author_url": HOME, "width": 113, "height": 200})  # fmt: skip
    run(world.cfg, world.http, only=[SeedsAdapter()])
    return published(world)


def two_branches(world):
    """架空亭 has two branches, 500 m apart. Both are listed."""
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    world.osm([fake_poi(1, "架空亭", branch="仮町店"), fake_poi(2, "架空亭", 500, branch="見本店")])
    world.seed(
        post(1, [candidate(branchJa="仮町店", branchSlug="karimachi")]),
        post(2, [candidate(branchJa="見本店", branchSlug="mihon", numbers="9-9-9")]),
    )
    rebuild(world)


# ---- the shop in the text is not the listed one


@pytest.mark.parametrize("text", [
    "架空亭の向かい\n見本食堂\n東京都架空区見本町1-2-9",
    "架空亭 仮町店\n東京都架空区見本町1-2-9",  # a listed name, but 50 m from its address
    "架空亭で修業した店主の店\n東京都架空区見本町1-2-3",
])  # fmt: skip
def test_a_listed_shop_is_linked_only_at_its_own_address(world, channel, text):
    world.places["1-2-9"] = (35.7000 + 50 / 111_195, 139.7000)
    assert channel(video(1, text))["inFile"]["linked"] == 0


def test_an_everyday_word_is_not_a_shop_name(world, channel):
    world.seed(post(1, [candidate("大人気", singleBranch=True)]))
    channel(video(1, "大人気のラーメン\n東京都架空区見本町1-2-3"))
    assert only(world)["status"] == "unclear"


def test_a_new_shop_must_stand_alone_in_the_text(world, channel):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500)])
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    address = "\n東京都架空区見本町9-9-9"
    out = channel(video(1, "見本食堂が隣にある店" + address), video(2, "新見本食堂街" + address),
                  video(3, "📍見本食堂 仮町店" + address))  # fmt: skip
    assert [saved(world)[vid(n)]["status"] for n in (1, 2, 3)] == ["unclear", "unclear", "new"], out


# ---- branches


@pytest.mark.parametrize(("title", "second", "status"), [
    ("架空亭が最高", "9-9-9", "unclear"),
    ("架空亭 見本店", "9-9-9", "linked"),
    ("架空亭 見本店", "7-7-7", "unclear"),  # the branch in the title was not located, so not the other one either
])  # fmt: skip
def test_a_list_of_branches_links_only_the_one_in_the_title(world, channel, title, second, status):
    two_branches(world)
    text = f"架空亭 仮町店\n東京都架空区見本町1-2-3\n架空亭 見本店\n東京都架空区見本町{second}"
    channel(video(1, text, title=title))
    assert only(world)["status"] == status, only(world)["reason"]
    if status == "linked":
        assert [p["candidate"]["branchSlug"] for p in only(world)["places"]] == ["mihon"]


def test_two_branches_without_an_address_are_unclear(world, channel):
    two_branches(world)
    channel(video(1, "架空亭 仮町店 / 架空亭 見本店", title="架空亭が最高"))
    assert only(world)["status"] == "unclear"


def test_name_and_branch_are_enough_and_join_that_branch(world, channel):
    two_branches(world)
    channel(video(1, title="【架空亭 見本店】おいしい"))
    assert only(world)["status"] == "linked" and "address" not in only(world)["places"][0]["candidate"]
    link_shorts(world.cfg)
    before = published(world)
    assert rebuild(world) == before | {"fixture-kakutei-mihon": 2}


def test_another_branch_name_at_the_address_is_unclear(world, channel):
    two_branches(world)
    channel(video(1, "架空亭 別町店\n東京都架空区見本町1-2-3"))
    assert "another branch name" in only(world)["reason"]


def test_an_address_outweighs_a_branch_named_in_passing(world, channel):
    two_branches(world)
    world.places["5-5-5"] = (35.7000 + 900 / 111_195, 139.7000)
    world.osm([fake_poi(1, "架空亭", branch="仮町店"), fake_poi(3, "見本食堂", 900)])
    text = "見本食堂\n東京都架空区見本町5-5-5\n前の店は 架空亭 仮町店"
    channel(video(1, text), video(2, "架空亭 仮町店で修業した店主の新店"))
    assert only(world)["status"] == "unclear" and "also names" in only(world)["reason"]


# ---- the map keeps its places


def test_no_published_place_disappears(world, channel):
    world.places |= {"9-9-9": (35.7000 + 500 / 111_195, 139.7000)}
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500), fake_poi(3, "仮食堂", 500)])
    home = rebuild(world)
    channel(video(1, KNOWN + " 2F"), video(2, "見本食堂\n東京都架空区見本町9-9-9"))
    link_shorts(world.cfg, include_new=True)
    first = rebuild(world)
    assert first.keys() > home.keys() and len(first) == 2
    # A week later: another shop at the same address, and a second Short about the added one.
    out = channel(video(3, "仮食堂\n東京都架空区見本町9-9-9"), video(4, "見本食堂\n東京都架空区見本町9-9-9"))
    # Video 2 counts as linked now that its shop is listed.
    assert out["inFile"]["linked"] == 3 and "another shop is listed" in saved(world)[vid(3)]["reason"]
    link_shorts(world.cfg, include_new=True)
    second = rebuild(world)
    assert second.keys() == first.keys() and sum(second.values()) == sum(first.values()) + 1


def test_two_new_shops_at_one_address_are_both_refused(world, channel):
    world.places |= {"9-9-9": (35.7000 + 500 / 111_195, 139.7000)}
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500), fake_poi(3, "仮食堂", 500)])
    channel(video(1, "見本食堂\n東京都架空区見本町9-9-9"), video(2, "仮食堂\n東京都架空区見本町9-9-9"))
    out = link_shorts(world.cfg, include_new=True)
    assert out["added"] == 0 and len(out["refused"]) == 2


# ---- own channels and ads


@pytest.mark.parametrize("name", ["架空亭", "【公式】架空亭 仮町店", "架空亭 KAKUTEI"])
def test_the_channel_of_the_shop_itself_is_not_trusted(world, channel, name):
    channel(video(1, KNOWN), name=name)
    assert "its own" in only(world)["reason"]
    link_shorts(world.cfg)
    assert not (world.cfg.seeds_dir / SEEDS).exists()


@pytest.mark.parametrize(("shop", "owner", "status"), [
    ("架空亭見本", "#架空亭 オーナー【公式】", "unclear"), ("架空亭見本", "見本グルメ", "linked"),
    ("中華食堂見本", "町中華食堂めぐり", "linked"), ("とんかつ見本", "とんかつ巡り", "linked"),
])  # fmt: skip
def test_the_owner_of_a_shop_with_a_station_in_its_name(world, channel, shop, owner, status):
    """The shop is called 架空亭見本, after the station 見本. The owner writes 架空亭 only."""
    world.seed(post(1, [candidate(nameJa=shop, singleBranch=True)]))
    channel(video(1, f"{shop}\n東京都架空区見本町1-2-3"), name=owner)
    assert only(world)["status"] == status


@pytest.mark.parametrize(("shop", "name", "status"), [
    ("架空亭 銀次", "架空亭チャンネル", "unclear"),
    ("架空亭 銀次", "【公式】架空亭 Official Channel", "unclear"),
    ("架空亭 銀次", "公式チャンネル", "linked"),  # nothing is left of this one
    ("架空亭 銀次", "食べ歩きチャンネル", "linked"),
    ("うどん銀次", "うどんチャンネル", "linked"),  # a dish, not a shop
    ("見本銀次", "見本チャンネル", "linked"),  # a station
    ("BUTTERMILK CHANNEL", "BUTTERMILK CHANNEL JAPAN", "unclear"),
])  # fmt: skip
def test_the_word_channel_does_not_hide_the_owner(world, channel, shop, name, status):
    world.seed(post(1, [candidate(shop, singleBranch=True)]))
    channel(video(1, f"{shop}\n東京都架空区見本町1-2-3"), name=name)
    assert only(world)["status"] == status


@pytest.mark.parametrize(("shown", "elsewhere", "status"), [(10, 5, "unclear"), (9, 4, "linked"), (10, 6, "linked")])
def test_a_shop_in_most_of_the_videos_that_name_one(world, channel, shown, elsewhere, status):
    """Two thirds. Most videos of its owner have an address, too, but name no shop that we know."""
    other = "東京都架空区見本町9-9-9"
    world.places |= {"9-9-9": (35.7045, 139.7000), "5-5-5": (35.7081, 139.7000)}
    world.seed(
        post(1, [candidate(singleBranch=True)]),
        post(2, [candidate("見本食堂", restaurantSlug="fixture-mihon", address=other)]),
    )
    texts = [KNOWN] * shown + [f"見本食堂\n{other}"] * elsewhere + ["工場\n東京都架空区見本町5-5-5"] * 40
    channel(*(video(n, text) for n, text in enumerate(texts, 1)))
    assert saved(world)[vid(1)]["status"] == status


def test_a_channel_that_we_know_to_belong_to_a_shop(world, channel):
    """Its name does not say so: hirkiya."""
    known = video(1, "架空亭\n東京都架空区見本町1-2-3")
    channel(known)
    assert only(world)["status"] == "linked"
    listed = [{"channel": CHANNEL, "checkedAt": "2026-12-01", "reason": "belongs to the shop"}]
    (world.cfg.pipeline_dir / "shop_channels.json").write_text(json.dumps(listed), encoding="utf-8")
    assert link_shorts(world.cfg)["added"] == 0
    assert "belongs to a shop" in only(world)["reason"]
    listed[0]["channel"] = "https://www.youtube.com/@hirkiya"
    (world.cfg.pipeline_dir / "shop_channels.json").write_text(json.dumps(listed), encoding="utf-8")
    with pytest.raises(FetchError, match="shop_channels.json"):
        link_shorts(world.cfg)


def test_a_chain_that_shows_each_branch_once_is_not_trusted(world, channel):
    two_branches(world)
    texts = ["架空亭 仮町店\n東京都架空区見本町1-2-3", "架空亭 見本店\n東京都架空区見本町9-9-9", "架空亭 見本店"]
    assert channel(*(video(n, t) for n, t in enumerate(texts)))["inFile"]["linked"] == 0


@pytest.mark.parametrize("words", [
    "本動画はプロモーションを含みます", "※PR", "#プロモーション", "#提供", "【提供】", "企業案件です",
    "ご招待いただきました",
])  # fmt: skip
def test_ads_in_plain_words_are_left_out(world, channel, words):
    assert channel(video(1, f"{KNOWN}\n{words}"))["skipped"] == {"paid": 1}


# ---- errors


def test_a_failure_keeps_the_search_position_and_the_state(world, channel):
    out = channel(video(1, KNOWN), searches=2, status=500, fail=("playlistItems",))
    assert out["searches"] == 2 and out["channels"] == 0 and out["status"] == "ok"
    out = channel(video(1, KNOWN), searches=1)
    assert out["inFile"]["linked"] == 1
    state = json.loads((world.cfg.work_dir / "channel_state.json").read_text(encoding="utf-8"))
    assert state["search"] == {"next": 3} and "since" in state[CHANNEL]


@pytest.mark.parametrize("fail", ["playlistItems", "videos"])
def test_a_channel_that_failed_is_read_again(world, channel, fail):
    out = channel(video(1, KNOWN), status=500, fail=(fail,))
    assert out["channels"] == 0 and any("not readable" in k for k in out["skipped"])
    assert channel(video(1, KNOWN))["inFile"]["linked"] == 1


def searched(world):
    return [r.url.params["q"] for r in asked(world, "search")]


def test_the_names_of_listed_shops_are_searched_in_turn(world, channel):
    """The shop that the most channels show comes first, each shop once, and a later run goes on from there."""
    world.seed(
        post(1, [candidate(singleBranch=True)]),
        post(2, [candidate(nameJa="仮食堂", restaurantSlug="kari", branchJa="別町店", branchSlug="betsu",
                           address="東京都架空区見本町2-2-2")]),
        post(3, [candidate(nameJa="BAKERY -MIHON-|仮", restaurantSlug="a-bakery", singleBranch=True,
                           address="東京都架空区見本町7-7-7")]),
        post(4, [candidate(nameJa="仮食堂", restaurantSlug="kari", branchJa="別町店", branchSlug="betsu",
                           address="東京都架空区見本町2-2-2")], creator={"url": "https://www.tiktok.com/@a"}),
        post(5, [candidate(nameJa="仮食堂", restaurantSlug="kari", branchJa="別町店", branchSlug="betsu",
                           address="東京都架空区見本町2-2-2")], creator={"url": "https://www.tiktok.com/@b"}),
    )  # fmt: skip
    channel(video(1, KNOWN))
    assert channel(names=-1)["names"] == 0 and searched(world) == []
    assert channel(names=2)["names"] == 2
    assert searched(world) == ["仮食堂 別町店", "架空亭 架空区"]
    assert channel(names=2)["names"] == 2
    assert searched(world) == ["BAKERY MIHON- 仮 架空区", "仮食堂 別町店"]


@pytest.mark.parametrize(("food", "read_on"), [(0, False), (1, False), (2, True)])
def test_the_older_videos_of_a_channel_without_shops_are_not_read(world, channel, food, read_on):
    videos = [video(n, KNOWN if n < food else "ニュース", day="2026-11-01") for n in range(300)]
    channel(*videos, size=50, pages=4)
    channel(*videos, size=50, pages=4)
    assert any(r.url.params.get("pageToken") == "200" for r in asked(world, "playlistItems")) is read_on


def test_a_food_channel_that_is_read_from_the_start_again_keeps_its_older_videos(world, channel):
    """Its matches are known already, so they are not among the new videos."""
    videos = [video(n, KNOWN if n < 60 else "日記", day="2026-11-01") for n in range(400)]
    channel(*videos, size=50, pages=6)
    (world.cfg.work_dir / "channel_state.json").unlink()
    channel(*videos, size=50, pages=6)
    channel(*videos, size=50, pages=6)
    assert any(r.url.params.get("pageToken") == "300" for r in asked(world, "playlistItems"))


def test_a_scan_that_is_killed_keeps_what_was_read_before(world, channel, monkeypatch):
    """Both files, or the channel would count as read without its Shorts."""
    second = "UC" + "z" * 22
    listed = json.dumps({"channels": [{"id": CHANNEL}, {"id": second}]})
    (world.cfg.inputs_dir / "youtube_channels.json").write_text(listed)
    read = Scanner.videos

    def videos(self, name, *rest):
        if name == second:
            raise KeyboardInterrupt
        return read(self, name, *rest)

    monkeypatch.setattr(Scanner, "videos", videos)
    monkeypatch.setattr("umamap.channels.SAVE_SECONDS", -1)
    with pytest.raises(KeyboardInterrupt):
        channel(video(1, KNOWN), searches=1)
    state = json.loads((world.cfg.work_dir / "channel_state.json").read_text(encoding="utf-8"))
    assert "since" in state[CHANNEL] and second not in state and state["search"] == {"next": 1}
    assert set(saved(world)) == {vid(1)}


def test_a_refused_name_is_searched_again(world, channel):
    world.seed(post(1, [candidate(singleBranch=True)]))
    out = channel(video(1, KNOWN), names=1, status=403, fail=("search",))
    assert out["names"] == 0 and out["searchesStopped"] and out["inFile"]["linked"] == 1
    assert channel(names=5)["names"] == 1 and searched(world) == ["架空亭 架空区"]


def test_searches_that_are_refused_do_not_stop_the_channels(world, channel):
    out = channel(video(1, KNOWN), searches=3, status=403, fail=("search",))
    assert out["status"] == "partial" and out["searchesStopped"] and out["inFile"]["linked"] == 1


def test_a_403_about_one_channel_does_not_stop_the_others(world, channel):
    out = channel(video(1, KNOWN), status=403, reason="playlistItemsNotAccessible")
    assert "stopped" not in out and len(out["skipped"]) == 1


def test_a_refusal_names_its_reason(world, channel):
    assert "accessNotConfigured" in channel(video(1), status=403, reason="accessNotConfigured")["stopped"]


def test_old_matches_that_were_not_used_are_found_again(world, channel):
    channel(video(1, KNOWN))
    body = saved(world)
    body[vid(1)]["foundAt"] = "2026-11-20T00:00:00Z"
    (world.cfg.work_dir / "channel_matches.json").write_text(json.dumps(body), encoding="utf-8")
    assert channel(video(1, KNOWN))["inFile"]["linked"] == 1


# ---- second review


@pytest.mark.parametrize("text", [
    "「架空亭 仮町店」で修業した店主の新店、見本食堂！",
    "【架空亭 仮町店】の姉妹店",
    "旧 架空亭 仮町店",
])  # fmt: skip
def test_a_name_in_brackets_can_be_about_another_shop_too(world, channel, text):
    two_branches(world)
    channel(video(1, title=text))
    assert all(e["status"] == "unclear" for e in saved(world).values())


@pytest.mark.parametrize("text", [
    "「見本食堂」の隣にオープンした仮食堂", "元見本食堂の場所にオープンした仮食堂", "以前は 見本食堂 があった場所",
    "仮食堂 #見本食堂",
])  # fmt: skip
def test_a_neighbour_is_not_the_new_shop(world, channel, text):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500)])
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    channel(video(1, text + "\n東京都架空区見本町9-9-9"))
    assert only(world)["status"] == "unclear"


def test_a_former_name_is_not_the_listed_shop(world, channel):
    channel(video(1, "元架空亭の場所にオープンした見本食堂\n東京都架空区見本町1-2-3"))
    assert only(world)["status"] == "unclear"


def test_a_dish_or_a_station_is_no_shop_name(world, channel):
    world.osm(
        [fake_poi(1, "架空亭"), fake_poi(2, "うどん", 500), fake_poi(3, "見本", 500), fake_poi(4, "中華そば", 500)]
    )
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    channel(video(1, "仮食堂\nうどん\n見本\n中華そば\n東京都架空区見本町9-9-9"))
    assert only(world)["status"] == "unclear"


@pytest.mark.parametrize("other", [
    "②見本亭 武蔵野市吉祥寺本町1-2-3", "②見本亭 横浜市中区山下町145", "②見本亭 東大阪市見本町1-2-3",
    "見本亭\n〒530-0001 大阪府大阪市北区梅田１丁目", "①②見本亭",
])  # fmt: skip
@pytest.mark.parametrize("between", ["\n", " "])
def test_a_list_is_noticed_when_the_other_addresses_cannot_be_read(world, channel, other, between):
    text = f"①架空亭 東京都架空区見本町1-2-3{between}{other}"
    channel(video(1, text, title="見本亭のカレー"), video(2, text, title="架空亭のカレー"))
    assert [saved(world)[vid(n)]["status"] for n in (1, 2)] == ["unclear", "linked"]


def test_a_list_in_the_title_needs_the_name(world, channel):
    channel(video(1, KNOWN, title="見本町のカレー3選"))
    assert only(world)["status"] == "unclear"


def test_links_to_other_videos_do_not_count(world, channel):
    two_branches(world)
    channel(video(1, "おいしい\n▼前回の動画\n【架空亭 仮町店】\n東京都架空区見本町1-2-3", title="見本食堂の絶品カレー"),
            video(2, "おいしい\n\n【架空亭 仮町店】", title="見本食堂の絶品カレー"))  # fmt: skip
    assert vid(1) not in saved(world) and only(world)["status"] == "unclear"


def test_a_link_that_a_person_deleted_stays_out(world, channel):
    channel(video(1, KNOWN))
    assert link_shorts(world.cfg)["added"] == 1
    (world.cfg.seeds_dir / SEEDS).write_text(json.dumps({"collection": "youtube-channels", "posts": []}))
    out = link_shorts(world.cfg)
    assert out["added"] == 0 and out["deletedByHand"] == 1
    (world.cfg.work_dir / "channel_matches.json").unlink()
    channel(video(1, KNOWN, day="2026-12-21"))
    assert saved(world) == {}


def test_a_shop_that_is_listed_twice_is_not_new(world, channel):
    world.osm([fake_poi(1, "架空亭")])
    world.seed(post(1, [candidate()]), post(2, [candidate(restaurantSlug="fixture-other", numbers="1-2-4")]))
    world.places |= {"1-2-4": (35.7000, 139.7000), "1-2-9": (35.7000, 139.7000)}
    rebuild(world)
    channel(video(1, "架空亭\n東京都架空区見本町1-2-9"))
    assert only(world)["status"] == "unclear"


def test_only_useful_matches_make_a_channel_be_read_again(world, channel):
    channel(video(1, "見本亭\n東京都架空区見本町1-2-3"))
    assert only(world)["status"] == "unclear"
    age = saved(world) | {vid(1): only(world) | {"foundAt": "2026-11-20T00:00:00Z"}}
    (world.cfg.work_dir / "channel_matches.json").write_text(json.dumps(age), encoding="utf-8")
    channel(video(1, "見本亭\n東京都架空区見本町1-2-3"))
    state = json.loads((world.cfg.work_dir / "channel_state.json").read_text(encoding="utf-8"))
    assert "since" in state[CHANNEL]


@pytest.mark.parametrize("words", [
    "有料プロモーションが含まれています", "※広告", "広告を含みます", "提供：見本食堂様", "※タイアップ", "#宣伝",
])  # fmt: skip
def test_more_ads_in_plain_words(world, channel, words):
    assert channel(video(1, f"{KNOWN}\n{words}"))["skipped"] == {"paid": 1}


def test_a_branch_that_nobody_knows_makes_the_known_one_unclear(world, channel):
    two_branches(world)
    channel(video(1, "架空亭 仮町店 / 架空亭 別町店", title="架空亭が最高"))
    assert only(world)["status"] == "unclear" and "several branches" in only(world)["reason"]


@pytest.mark.parametrize(("text", "status"), [
    ("架空亭\n【仮町店】\n〒100-0001\n{A}\n【別町店】\n〒100-0002\n{B}", "unclear"),
    ("架空亭\n■別町店 {B}\n■仮町店 {A}", "unclear"),
    ("架空亭\n住所：{A}\n住所：{B}", "unclear"),  # nothing says whose address the second one is
    ("架空亭\n1. 仮町支店\n{A}\n2. 別町支店\n{B}", "unclear"),
    ("架空亭\n【仮町店】\n営業時間 11:00〜22:00\n{A}\n【別町店】\n見本駅から徒歩3分\n{B}", "unclear"),
    ("①架空亭 仮町店\n{A}\n②架空亭 別町店\n{B}\n地図：{A}", "unclear"),
    ("①架空亭\n{A}\n②四つ角飯店\n{B}", "linked"),
    ("{A}（架空亭）\n{B}（見本食堂）", "linked"),
    ("①架空亭\n住所：{A}\n②見本食堂\n住所：{B}\nGoogle Map：{B}", "linked"),
    ("①架空亭\n住所：{A}\n②見本食堂\n住所：{B}", "linked"),
    ("①見本食堂 別町店\n住所：{B}\n②架空亭\n住所：{A}", "linked"),
    ("①見本食堂\n住所：{B}\n{A}", "linked"),  # the title names it
])  # fmt: skip
def test_branches_listed_under_one_name_are_told_apart(world, channel, text, status):
    """Only one of the branches is in our list, and the title does not say which one the video shows."""
    text = text.format(A="東京都架空区見本町1-2-3", B="東京都架空区見本町7-7-7")
    channel(video(1, text, title="売れすぎるラーメン #架空亭"))
    assert only(world)["status"] == status


def test_a_second_shop_far_behind_on_the_same_line_is_noticed(world, channel):
    for n, hours in enumerate((20, 73, 78, 85, 200)):
        text = f"架空亭 東京都架空区見本町1-2-3 {'あ' * hours} 見本亭 武蔵野市吉祥寺本町1-2-3"
        channel(video(n, text, title="見本亭のカレー"))
    assert len(saved(world)) == 5 and {e["status"] for e in saved(world).values()} == {"unclear"}


def test_a_hashtag_alone_on_its_line_is_no_shop(world, channel):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500)])
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    channel(video(1, "仮食堂\n#見本食堂\n東京都架空区見本町9-9-9"))
    assert only(world)["status"] == "unclear"


@pytest.mark.parametrize("words", ["※広告費をいただいた案件の場合は明記します", "※提供日:2026年12月24日", "#PRIME"])
def test_words_that_only_look_like_an_ad(world, channel, words):
    assert channel(video(1, f"{KNOWN}\n{words}"))["inFile"]["linked"] == 1


@pytest.mark.parametrize(
    "more",
    [
        "",
        "。実際の価格と異なることがあります",
        "。売り切れの場合があります",
        " ※価格は変わる場合があります",
        "が、価格は変わる場合があります",
    ],
)
def test_a_paid_video_that_says_so_is_still_an_ad(world, channel, more):
    out = channel(video(1, f"{KNOWN}\n※広告費をいただいて紹介しています{more}"))
    assert out["skipped"] == {"paid": 1}


def test_a_match_with_an_address_that_was_corrected_since_is_not_written(world, channel):
    """Written with the old address, it would claim the same OpenStreetMap place, and both would go to review."""
    channel(video(1, KNOWN))
    assert only(world)["status"] == "linked"
    world.places["1-2-9"] = (35.7000 + 100 / 111_195, 139.7000)
    world.seed(post(1, [candidate(numbers="1-2-9", singleBranch=True)]))
    before = rebuild(world)
    assert len(before) == 1
    assert link_shorts(world.cfg, include_new=True, include_labelled=True)["added"] == 0
    assert rebuild(world) == before


@pytest.mark.parametrize(("tags", "titles", "category"), [
    ({"cuisine": "soba"}, ["ラーメン", "ラーメン"], "soba"),
    ({"amenity": "cafe"}, ["絶品カレー", "絶品カレー"], "cafe"),
    ({"amenity": "pub"}, ["おいしい店"], "izakaya"),
    ({"amenity": "pub", "name": "見本食堂 PUB"}, ["おいしい店"], "other"),
    ({"amenity": "pub", "name": "MIHON SIZZLERS"}, ["おいしい店"], "other"),
    ({"cuisine": "chinese"}, ["絶品ラーメン", "朝ラーメン"], "chinese"),
    ({"cuisine": "japanese"}, ["絶品ラーメン", "朝ラーメン"], "other"),
    ({"name": "見本食堂 中華飯店"}, ["絶品ラーメン", "朝ラーメン"], "chinese"),
    ({}, ["焼きそば", "焼そば"], "other"),
    ({}, ["絶品ラーメン"], "other"),  # it can be a side dish
    ({}, ["絶品ラーメン", "朝ラーメン"], "ramen"),
    ({}, ["絶品ラーメン", "朝ラーメン", "絶品カレー"], "ramen"),
    ({}, ["絶品ラーメン", "朝ラーメン", "絶品カレー", "カレー"], "other"),
])  # fmt: skip
def test_what_a_new_shop_serves(world, channel, monkeypatch, tags, titles, category):
    monkeypatch.setattr("umamap.channels.OWN_SHOP", 99)  # one channel stands for several here
    name = tags.get("name", "見本食堂")
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, **{"name": name, "metres_north": 500} | tags)])
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    text = f"{name}\n東京都架空区見本町9-9-9"
    videos = [video(n, text, title=t, day="2026-12-20") for n, t in enumerate(titles)]
    channel(*videos[:-1])
    channel(*videos)  # the last one is found by a later scan
    assert {e["status"] for e in saved(world).values()} == {"new"}
    assert {e["places"][0]["candidate"]["category"] for e in saved(world).values()} == {category}
