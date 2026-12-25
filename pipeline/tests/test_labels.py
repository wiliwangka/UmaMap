"""Shops that only the description of a Short names."""

import json

import pytest
from conftest import candidate, fake_poi, post
from test_channels import KNOWN, channel, only, rebuild, saved, vid, video  # noqa: F401 - channel is a fixture

from umamap import db as database
from umamap.channels import SEEDS, link_shorts
from umamap.http import FetchError
from umamap.labels import shop_name

AT = "東京都架空区見本町9-9-9"


@pytest.fixture
def scan(world, channel):  # noqa: F811
    world.places["9-9-9"] = (35.7000 + 500 / 111_195, 139.7000)
    return channel


@pytest.mark.parametrize(("text", "name"), [
    ("🏠：見本食堂\n🚶：駅から2分\n📍：", "見本食堂"),
    ("🏠:見本食堂(ミホンショクドウ)\n", "見本食堂"),
    ("🏠:見本食堂（仮町店）\n", "見本食堂 仮町店"),
    ("店名：見本食堂 さん\n住所：", "見本食堂"),
    ("店名：餃子の王様\n住所：", "餃子の王様"),
    ("見本食堂に行った\n店名：見本食堂さん\n住所：", "見本食堂"),
    ("🏠：見本食堂（百名店）\n", "見本食堂"),
    ("【店舗情報】\n☎ 03-1234-5678\n", None),
    ("【店舗情報】\n11:00~22:00\n", None),
    ("【店名】見本食堂 仮町店\n【住所】", "見本食堂 仮町店"),
    ("■お店の名前\n　見本食堂\n■お店の所在地\n", "見本食堂"),
    ("↓↓お店の詳細はこちら↓↓\n▶︎🏠 見本食堂 仮町店\n▶︎📍 ", "見本食堂 仮町店"),
    ("※価格は撮影時のものです\n【店舗情報】\n見本食堂\n", "見本食堂"),
    ("※価格は撮影時のものです\n【店舗情報】 見本食堂\n", "見本食堂"),
    ("2026.12.17\n東京　見本食堂\n「味噌ラーメン」¥1480-\n", "見本食堂"),
    ("■お店の情報\n　名前:見本食堂\n　住所:", "見本食堂"),
    ("東京 見本食堂\nとてもおいしい\n", None),
    ("【店舗情報】\n見本食堂\n駅から2分\n", None),
    ("見本食堂はおいしい！\n📍見本食堂\n", "見本食堂"),
    ("見本食堂はおいしい！\n【見本食堂】\n住所：", "見本食堂"),
    ("おいしい！\n【絶品つけ麺】\n住所：", None),
    ("お店の場所はここ\n【お店の場所】\n", None),
    ("ACCESS\n📍ACCESS\n", None),
    ("東京・渋谷で食べた\n📍東京・渋谷\n", None),
    ("🏠の二年堂は二年だけ\n", None),
    ("🏠お店情報🏠\n", None),
    ("【店舗情報】\n", None),
    ("店名：見本食堂\n店名：仮食堂\n", None),
    ("見本駅から2分\n📍見本駅から2分\n", None),
    ("📍@mihon_shokudo\n", None),
    ("🏠：見本ラーメン祭2025\n", None),
    ("📍見本食堂\nとてもおいしい見本食堂です\n", None),
    ("見本食堂\n見本食堂\n", None),
    ("🏠：▶︎見本食堂\n", "見本食堂"),
    ("🏠：🥯 見本食堂 仮町店\n", "見本食堂 仮町店"),
    ("🏠：見本食堂 /\n", "見本食堂"),
    ("🏠：新宿【見本食堂】\n", "見本食堂"),
    ("🏠：新宿 【見本食堂】\n", "見本食堂"),
    ("🏠：《見本食堂》\n", "見本食堂"),
    ("🏠：&TOKYO\n", "&TOKYO"),
    ("📍：\n🏠：見本食堂《MihonShokudo》\n", "見本食堂《MihonShokudo》"),
    ("🏠：見本ホテル 中国料理「架空亭」\n", "見本ホテル 中国料理「架空亭」"),
    ("🏠：奈。\n", "奈。"),
    ("🏠：味一番!見本食堂\n", "味一番!見本食堂"),
    ("🏠：#見本食堂\n", None),
    ("🏠：新大久保\n", None),
    ("🏠：▶︎@mihon_shokudo\n", None),
])  # fmt: skip
def test_only_a_label_gives_a_name(text, name):
    assert shop_name("おいしい店", text, text) == name


def queue(world):
    db = database.connect(world.cfg)
    try:
        return {r["item_key"]: r["reason"] for r in db.execute("SELECT * FROM review_queue WHERE status = 'open'")}
    finally:
        db.close()


def write(world):
    return link_shorts(world.cfg, include_new=True, include_labelled=True)


def written(world):
    return json.loads((world.cfg.seeds_dir / SEEDS).read_text(encoding="utf-8"))["posts"]


def leave_out(world, name):
    body = [{"name": name, "address": AT, "reason": "closed", "source": "x", "checkedAt": "x"}]
    (world.cfg.pipeline_dir / "left_out.json").write_text(json.dumps(body))


def others(first, n):
    """Videos of another shop, so that the channel does not look like the shop's own."""
    return [video(i, f"架空亭 {i}号店 と見本町\n東京都架空区見本町1-2-3") for i in range(first, first + n)]


def test_a_labelled_shop_waits_for_the_owner(world, scan):
    before = rebuild(world)
    scan(video(1, f"🏠：見本食堂 仮町店\n📍：{AT} 見本ビル2F 11:00〜", title="ラーメン"))
    assert only(world)["status"] == "labelled"
    assert only(world)["places"][0]["candidate"] == {
        "nameJa": "見本食堂", "category": "ramen", "branchJa": "仮町店", "address": f"{AT} 見本ビル2F",
    }  # fmt: skip
    assert link_shorts(world.cfg, include_new=True)["added"] == 0
    assert link_shorts(world.cfg)["newPlacesNotAdded"] == 1
    assert link_shorts(world.cfg, include_labelled=True)["added"] == 1
    assert rebuild(world) == before
    assert [r for r in queue(world).values() if "no_osm_match" in r]


@pytest.mark.parametrize("text", [
    f"①🏠：見本食堂\n②🏠：仮食堂\n{AT}",
    f"🏠：ラーメン\n{AT}",
    f"🏠：見本食堂【新店】\n{AT}",
    f"🏠：【見本食堂】仮町店【新店】\n{AT}",
    f"🏠：見本食堂 POP UP SHOP\n{AT}",
    f"🏠：見本食堂 期間限定出店\n{AT}",
    f"🏠：見本食堂\n{AT}\n系列の店は東京都架空区見本町8-8-8",
    f"🏠：架空亭\n{AT}",  # listed at another address, and the branch is not given
    "🏠：見本食堂\n東京都架空区見本町7-7-7",  # an address that GSI does not know
])  # fmt: skip
def test_a_doubtful_label_is_not_used(world, scan, text):
    scan(video(1, text))
    assert only(world)["status"] == "unclear"


def test_the_name_decides_the_category_before_the_title(world, scan):
    scan(video(1, f"🏠：とんかつ見本\n{AT}", title="#ラーメン #とんかつ"))
    assert only(world)["places"][0]["candidate"]["category"] == "tonkatsu"


# ---- the map keeps its places


@pytest.mark.parametrize("text", [
    "🏠：架空亭 別町店\n東京都架空区見本町1-2",  # another branch, only the block is known
    "🏠：KAKUTEI TOKYO\n東京都架空区見本町1-2-4",  # the other name in OpenStreetMap, and a slip in the number
])  # fmt: skip
def test_a_label_does_not_claim_the_osm_place_of_a_listed_shop(world, scan, text):
    world.osm([fake_poi(1, "架空亭", name__en="KAKUTEI TOKYO")])
    world.seed(post(1, [candidate(branchJa="仮町店", branchSlug="karimachi")]))
    world.places |= {"1-2-4": (35.7001, 139.7000), "1-2": (35.7000, 139.7000)}
    before = rebuild(world)
    assert len(before) == 1
    scan(video(1, text))
    assert only(world)["status"] == "unclear"
    write(world)
    assert rebuild(world) == before


def test_a_shop_that_osm_marks_as_closed_is_not_used(world, scan):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500, end_date="2026-10")])
    scan(video(1, f"🏠：見本食堂\n{AT}"))
    assert only(world)["status"] == "unclear"


def test_a_label_that_osm_confirms_is_new(world, scan):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500)])
    scan(video(1, f"🏠：らーめん見本食堂\n{AT}"))
    assert only(world)["status"] == "new"


OLD = "東京都架空区見本町8-8-8"


@pytest.mark.parametrize("on_osm", [[], [500], [900], [500, 900]])
def test_a_shop_gets_only_its_newest_address(world, scan, on_osm):
    world.places["8-8-8"] = (35.7000 + 900 / 111_195, 139.7000)
    world.osm([fake_poi(1, "架空亭"), *(fake_poi(10 + i, "見本食堂", m) for i, m in enumerate(on_osm))])
    scan(
        video(1, f"🏠：見本食堂\n{AT}", day="2026-12-01"), video(2, f"🏠：見本食堂\n{OLD}", day="2026-11-01"),
        *others(3, 7),
    )  # fmt: skip
    # The old address stays out with every combination of flags, and the next time too.
    for flags in ({"include_new": True}, {"include_labelled": True}, {"include_new": True, "include_labelled": True}):
        for _ in range(2):
            link_shorts(world.cfg, **flags)
    seeds = (world.cfg.seeds_dir / SEEDS).read_text(encoding="utf-8")
    assert vid(1) in seeds and vid(2) not in seeds


def test_the_shop_itself_knows_best_that_it_has_moved(world, scan):
    """Its own video is not used, but the old address is not either."""
    world.places["8-8-8"] = (35.7000 + 900 / 111_195, 139.7000)
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 900)])
    world.seed(post(1, [candidate(branchJa="仮町店", branchSlug="karimachi")]))
    scan(video(1, f"見本食堂\n{OLD}", day="2026-11-01"))
    assert only(world)["status"] == "new"
    # Another shop's own video, about a listed branch, and without an address.
    scan(video(3, title="架空亭 仮町店", day="2026-12-02"), name="架空亭 公式")
    its_own = saved(world)[vid(3)]
    assert "its own" in its_own["reason"] and "address" not in its_own["places"][0]["candidate"]
    scan(video(2, f"移転しました\n🏠：見本食堂\n{AT}", day="2026-12-01"), name="見本食堂 公式")
    assert saved(world)[vid(2)]["status"] == "unclear"
    out = link_shorts(world.cfg, include_new=True, include_labelled=True)
    assert out["added"] == 0 and "a newer Short gives" in out["refused"][0]


def test_a_channel_stays_the_shops_own_when_the_shop_is_listed(world, scan):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500)])
    scan(*(video(i, f"見本食堂\n{AT}") for i in (1, 2, 3)))
    assert {e["status"] for e in saved(world).values()} == {"unclear"}
    shop = candidate(nameJa="見本食堂", numbers="9-9-9", restaurantSlug="mihon", singleBranch=True)
    world.seed(post(1, [candidate(singleBranch=True)]), post(9, [shop]))
    scan(video(4, f"見本食堂\n{AT}", day="2026-12-02"))
    assert "its own" in saved(world)[vid(4)]["reason"]


def test_a_label_with_another_spelling_joins_the_new_shop(world, scan):
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500)])
    scan(video(1, f"見本食堂\n{AT}"), video(2, f"🏠：らーめん見本食堂\n{AT}"), *others(3, 7))
    assert [saved(world)[vid(i)]["status"] for i in (1, 2)] == ["new", "new"]
    out = link_shorts(world.cfg, include_new=True)
    assert out["refused"] == [] and {vid(1), vid(2)} <= {p["url"].rsplit("/", 1)[1] for p in written(world)}


def test_a_shop_that_is_left_out_does_not_block_its_successor(world, scan):
    leave_out(world, "見本食堂 本店")
    scan(video(1, f"🏠：見本食堂\n{AT}"), video(2, f"🏠：仮食堂\n{AT}"))
    out = link_shorts(world.cfg, include_labelled=True)
    assert [p["url"][-3:] for p in written(world)] == ["002"]
    assert out["refused"][0].endswith("left out: closed")


def test_a_new_shop_needs_a_recent_short_or_a_search(world, scan):
    """Now is 2026-12-22. An old Short may show a shop that has closed since."""
    old = video(1, f"🏠：見本食堂\n{AT}", day="2026-06-24")
    scan(old)
    out = link_shorts(world.cfg, include_labelled=True)
    assert (out["added"], out["shopsNotSeenLately"]) == (0, 1)

    path = world.cfg.pipeline_dir / "still_open.json"
    entry = {"name": "見本食堂", "address": AT, "source": "https://fixture.example/"}
    path.write_text(json.dumps([entry | {"checkedAt": "2026-06-24"}]))
    assert link_shorts(world.cfg, include_labelled=True)["added"] == 0
    path.write_text(json.dumps([entry | {"checkedAt": "2026-12-20"}]))
    assert link_shorts(world.cfg, include_labelled=True)["added"] == 1


@pytest.mark.parametrize(("day", "added"), [("2026-06-25", 1), ("2026-06-24", 0)])
def test_a_shop_from_openstreetmap_needs_a_recent_short_too(world, scan, day, added):
    """180 days. These can reach the map without a review."""
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "見本食堂", 500)])
    scan(video(1, f"見本食堂\n{AT}", title="見本食堂", day=day))
    assert only(world)["status"] == "new"
    assert link_shorts(world.cfg, include_new=True)["added"] == added


@pytest.mark.parametrize(("title", "text", "added"), [
    ("見本食堂", "※掲載情報は、2023年7月当時のものです。", 0),
    ("見本食堂", "※映像は2024年4月に撮影したものです。", 0),
    ("見本食堂 2024年02月", "", 0),
    ("見本食堂", "２０２４年１２月３日訪問", 0),
    ("見本食堂", "2024年4月に撮影、2026年11月に訪問", 1),  # the last visit counts
    ("見本食堂", "2023年7月に新橋本店で撮影", 0),
    ("見本食堂", "2023年4月・10月の撮影時点の情報です", 0),
    ("見本食堂", "訪問日：2025.10.24", 0),
    ("見本食堂", "2026年10月時点で4万人が保存\n映像は2023年9月に撮影", 0),  # the visit counts, not the number
    ("見本食堂", "2026年10月時点で営業中、撮影は2023年9月", 0),
    ("見本食堂", "2023年7月時点の情報です", 0),
    ("見本食堂 2023年7月時点の価格", "", 0),
    ("見本食堂", "2024年4月オープンの店を訪問", 1),
    ("見本食堂", "2015年2月〜毎日撮影", 1),
    ("見本食堂", "2024年4月オープン", 1),
    ("見本食堂", "2024年4月現在の場所に移転", 1),
    ("見本食堂", "2024年13月撮影", 1),
])  # fmt: skip
def test_an_old_visit_that_went_online_again_is_old(world, scan, title, text, added):
    scan(video(1, f"🏠：見本食堂\n{AT}\n{text}", title=title, day="2026-12-01"))
    out = link_shorts(world.cfg, include_labelled=True)
    assert (out["added"], out["shopsNotSeenLately"]) == (added, 1 - added)


@pytest.mark.parametrize("bad", ["2026/12/20", "x", None, 20261220])
def test_a_search_without_a_proper_day_is_reported(world, scan, bad):
    scan(video(1, f"🏠：見本食堂\n{AT}", day="2025-01-01"))
    entry = {"name": "見本食堂", "address": AT, "checkedAt": bad}
    (world.cfg.pipeline_dir / "still_open.json").write_text(json.dumps([entry]))
    with pytest.raises(FetchError, match="still_open.json is damaged"):
        link_shorts(world.cfg)


@pytest.mark.parametrize("name", ["見本食堂", "見本食堂 仮町店"])
def test_a_search_covers_the_branch(world, scan, name):
    scan(video(1, f"🏠：見本食堂 仮町店\n{AT}", day="2025-01-01"))
    entry = {"name": name, "address": AT, "checkedAt": "2026-12-20"}
    (world.cfg.pipeline_dir / "still_open.json").write_text(json.dumps([entry]))
    assert link_shorts(world.cfg, include_labelled=True)["added"] == 1


def test_an_old_branch_does_not_block_the_new_one_at_its_address(world, scan):
    scan(video(1, f"🏠：見本食堂 仮町店\n{AT}"), video(2, f"🏠：見本食堂 別町店\n{AT}", day="2025-01-01"))
    link_shorts(world.cfg, include_labelled=True)
    assert [p["url"][-3:] for p in written(world)] == ["001"]


def test_a_recent_short_vouches_for_the_older_ones_of_the_same_shop(world, scan):
    scan(video(1, f"🏠：見本食堂\n{AT}"), video(2, f"🏠：見本食堂\n{AT}", day="2025-01-01"))
    assert link_shorts(world.cfg, include_labelled=True)["added"] == 2


def test_a_shop_that_was_not_seen_lately_does_not_block_its_successor(world, scan):
    scan(video(1, f"🏠：仮食堂\n{AT}"), video(2, f"🏠：見本食堂\n{AT}", day="2025-01-01"))
    link_shorts(world.cfg, include_labelled=True)
    assert [p["url"][-3:] for p in written(world)] == ["001"]


def test_an_old_short_of_a_listed_shop_is_linked(world, scan):
    scan(video(1, "架空亭\n東京都架空区見本町1-2-3", title="架空亭", day="2024-01-01"))
    assert link_shorts(world.cfg)["added"] == 1


@pytest.mark.parametrize(
    ("label", "status"),
    [
        ("架空亭", "linked"),
        ("麺屋 架空亭 仮町", "linked"),
        ("軍鶏そば 飛天", "unclear"),
        ("軍鶏そば 飛天【新店】", "unclear"),
        ("軍鶏そば 飛天 POP UP", "unclear"),
    ],
)
@pytest.mark.parametrize("twice", [False, True])
def test_a_text_that_names_another_shop_is_not_about_ours(world, scan, label, status, twice):
    """架空亭 is only mentioned: its owner's son opened the new shop."""
    text = f"架空亭 の次男の店\n【店舗情報】\n{label}\n東京都架空区見本町1-2-3"
    if twice:
        text += "\nGoogle Map：東京都架空区見本町1-2-3"
    scan(video(1, text, title="新店 #架空亭"))
    assert only(world)["status"] == status
    if status == "unclear":
        assert only(world)["reason"] == f"the description calls the shop {label.rstrip('】')}"


def test_a_damaged_list_of_closed_shops_is_named(world, scan):
    (world.cfg.pipeline_dir / "left_out.json").write_text('[{"name": "見本食堂", "address": "?", "reason": "closed"}]')
    with pytest.raises(FetchError, match="left_out.json is damaged"):
        link_shorts(world.cfg)


def test_a_slogan_in_front_of_the_name_is_not_the_name(world, scan):
    scan(video(1, f"🏠：全国の日本酒 夢酒見本店\n{AT}", title="日本酒 #夢酒見本店"))
    assert only(world)["status"] == "unclear"


def test_every_name_in_our_list_protects_its_osm_place(world, scan):
    """The resolver uses the names of all entries of a shop, so the check must too."""
    world.osm([fake_poi(1, "KAKUTEI TOKYO")])
    world.seed(
        post(1, [candidate(singleBranch=True)]), post(2, [candidate(singleBranch=True, aliases=["KAKUTEI TOKYO"])])
    )
    world.places["1-2-4"] = (35.7001, 139.7000)
    before = rebuild(world)
    assert len(before) == 1
    scan(video(1, "🏠：KAKUTEI TOKYO\n東京都架空区見本町1-2-4"))
    write(world)
    assert rebuild(world) == before


def test_a_match_is_judged_again_before_it_is_written(world, scan):
    scan(video(1, f"🏠：見本食堂\n{AT}"))
    assert only(world)["status"] == "labelled"
    world.places["8-8-8"] = (35.7000 + 900 / 111_195, 139.7000)
    world.seed(
        post(1, [candidate(singleBranch=True)]),
        post(2, [candidate("見本食堂", "8-8-8", restaurantSlug="fixture-mihon", singleBranch=True)]),
    )
    assert link_shorts(world.cfg, include_labelled=True)["added"] == 0


# ---- one shop, several videos


def test_the_channel_of_the_shop_is_left_out(world, scan):
    scan(video(1, f"🏠：見本食堂\n{AT}"), name="見本食堂 公式")
    assert only(world)["status"] == "unclear"


def test_two_spellings_at_one_address_become_one(world, scan):
    scan(
        video(1, f"🏠：見本食堂\n{AT}", title="ラーメン"), video(2, f"🏠：見本食堂\n{AT} 見本ビル2F"),
        video(3, f"🏠：らーめん見本食堂\n{AT}"), *others(4, 7),
    )  # fmt: skip
    entries = [saved(world)[vid(i)] for i in (1, 2, 3)]
    assert {e["status"] for e in entries} == {"labelled"}
    assert all(
        e["places"][0]["candidate"] == {"nameJa": "見本食堂", "category": "ramen", "address": f"{AT} 見本ビル2F"}
        for e in entries
    )


def test_a_shop_shown_all_the_time_counts_under_every_spelling(world, scan):
    scan(*(video(i, f"🏠：{name}\n{AT}") for i, name in enumerate(["見本食堂", "見本食堂", "らーめん見本食堂"], 1)))
    assert {e["status"] for e in saved(world).values()} == {"unclear"}
    # Also when the two older videos are gone.
    path = world.cfg.work_dir / "channel_matches.json"
    path.write_text(json.dumps({k: v for k, v in saved(world).items() if k == vid(3)}), encoding="utf-8")
    link_shorts(world.cfg)
    assert only(world)["status"] == "unclear"


@pytest.mark.parametrize("floors", [("1F", "2F"), ("1F", "地下1階"), ("B1F", "1階")])
def test_two_shops_in_one_building_stay_two(world, scan, floors):
    scan(video(1, f"🏠：見本花丸\n{AT} {floors[0]}"), video(2, f"🏠：とんかつ見本花丸\n{AT} {floors[1]}"))
    names = {e["places"][0]["candidate"]["nameJa"] for e in saved(world).values()}
    assert names == {"見本花丸", "とんかつ見本花丸"}
    assert len(link_shorts(world.cfg, include_labelled=True)["refused"]) == 2


def test_an_unclear_short_is_solved_once_the_shop_is_listed(world, scan):
    scan(video(1, f"見本食堂\n{AT}"))
    assert only(world)["status"] == "unclear"
    world.seed(
        post(1, [candidate(singleBranch=True)]),
        post(2, [candidate("見本食堂", "9-9-9", restaurantSlug="fixture-mihon", singleBranch=True)]),
    )
    scan(video(1, f"見本食堂\n{AT}"))
    assert only(world)["status"] == "linked"
