"""The area list: every OpenStreetMap food place around a station, with reviewed video links."""

import json
from datetime import UTC, datetime

import httpx
import pytest
from conftest import LAT, LNG, M, fake_poi
from test_adapters import inputs

from umamap import area, cli
from umamap.export import ExportRefused

TIKTOK = "https://www.tiktok.com/@fixture/video/{}"
HERE = "東京都架空区見本町1-2-3"


@pytest.fixture(autouse=True)
def fictional_area(monkeypatch, tmp_path, world):
    write_dataset(world)
    path = tmp_path / "areas.json"
    path.write_text(json.dumps([{"id": "mihon", "station": "見本", "ja": "見本", "en": "Mihon", "zh": "樣本"}]))
    monkeypatch.setattr(area, "AREAS_PATH", path)


def write_dataset(world, *branches):
    """umamap.json with branches given as (id, OSM page, name)."""
    rows = [
        {"id": i, "nameJa": name, "nameZh": None, "nameEn": None, "branchJa": None, "verification": {"osmUrl": url}}
        for i, url, name in branches
    ]
    world.cfg.dataset_path.parent.mkdir(parents=True, exist_ok=True)
    world.cfg.dataset_path.write_text(json.dumps({"branches": rows}))


def answers(world, missing=(), status=404):
    def handler(request):
        url = request.url.params["url"]
        if any(url.endswith(m) for m in missing):
            return httpx.Response(status, json={})
        body = {"title": "Title " + url[-1], "author_name": "Creator", "author_url": "https://www.tiktok.com/@fixture"}
        return httpx.Response(200, json=body)

    world.routes["www.tiktok.com"] = world.routes["www.youtube.com"] = handler


def video(n, *places, **extra):
    places = places or (("架空亭", HERE),)
    return {"url": TIKTOK.format(n), "places": [{"name": a, "address": b} for a, b in places]} | extra


def go(world, *videos):
    if videos:
        inputs(world, "area_videos.json", {"area": "mihon", "videos": list(videos)})
    out = area.run_area(world.cfg, world.http, "mihon")
    data = json.loads((world.cfg.public_dir / "areas" / "mihon.json").read_text())
    return data, out


def one(world, **tags):
    world.osm([fake_poi(1, tags.pop("name", "架空亭"), 10, **tags)])
    (place,) = go(world)[0]["places"]
    return place


def linked(data):
    return {p["id"]: [v["url"][-1] for v in p["videos"]] for p in data["places"] if p["videos"]}


# ---------------------------------------------------------------- which places


def test_shape_and_radius(world):
    world.osm([fake_poi(2, "遠い亭", 790), fake_poi(1, "架空亭", 100), fake_poi(3, "圏外亭", 810)])
    data, out = go(world)
    assert [(p["id"], p["distanceM"]) for p in data["places"]] == [("osm-n1", 100), ("osm-n2", 790)]
    assert {k: v for k, v in data.items() if k != "places"} == {
        "schemaVersion": 1, "id": "mihon", "names": {"zh-Hant": "樣本", "en": "Mihon", "ja": "見本"},
        "center": {"lat": LAT, "lng": LNG}, "radiusM": 800, "generatedAt": "2026-12-22T12:00:00Z",
        "sourceDate": "2026-12-20T00:00:00Z",
    }  # fmt: skip
    assert data["places"][0] == {
        "id": "osm-n1", "nameJa": "架空亭", "nameZh": None, "nameEn": None, "branchJa": None, "kind": "restaurant",
        "category": None, "lat": LAT + 100 * M, "lng": LNG, "distanceM": 100, "address": None, "openingHours": None,
        "website": None, "instagram": None, "facebook": None, "branchId": None, "videos": [],
    }  # fmt: skip
    assert out["counts"]["within radius"] == 2


def test_bars_without_cuisine_and_other_kinds_are_left_out(world):
    world.osm([
        fake_poi(1, "食堂"), fake_poi(2, "無印バー", amenity="bar"),
        fake_poi(3, "ワインバー", amenity="bar", cuisine="wine"),
        fake_poi(4, "酒場", amenity="pub"), fake_poi(5, "薬局", amenity="pharmacy"),
    ])  # fmt: skip
    data, out = go(world)
    assert sorted(p["id"] for p in data["places"]) == ["osm-n1", "osm-n3", "osm-n4"]
    assert out["counts"] == {
        "within radius": 5, "not a food place": 1, "closed or disused": 0, "not for eating": 0,
        "bars without cuisine": 1, "places": 3,
    }  # fmt: skip


@pytest.mark.parametrize(
    ("tags", "kept"),
    [
        ({"disused": "yes"}, False),
        ({"abandoned": "yes"}, False),
        ({"disused__amenity": "restaurant"}, False),
        ({"opening_hours": "closed"}, False),
        ({"opening_hours": "off"}, False),
        ({"operational_status": "closed"}, False),
        ({"end_date": "2026-10"}, False),
        ({"note": "現地調査で確認できませんでした。閉店?"}, False),
        ({"fixme": "Permanently closed?"}, False),
        ({"end_date": "2027-03-31"}, True),
        ({"disused": "no"}, True),
        ({"note": "閉店時間は不明"}, True),
        ({"opening_hours__covid19": "closed"}, True),
        ({"opening_hours": "Mo off; Tu-Su 11:00-20:00"}, True),
        ({"was__amenity": "cafe"}, True),
        # Where mappers write it when they do not know the tags for it.
        ({"name": "架空亭(閉店)"}, False),
        ({"name__ja": "閉店ー架空亭"}, False),
        ({"description": "閉店 / Closed"}, False),
        ({"description__ja": "2025年10月に閉店"}, False),
        ({"wheelchair__description": "閉店しています。"}, False),
        ({"wheelchair__description": "This business is closed."}, False),
        ({"note": "JP: 2026-05-27～当面の間は休業\nEN: Temporarily closed"}, False),
        ({"note": "火災でしばらく休業中"}, False),
        ({"note": "Temporarily closed from 2026-05-27"}, False),
        # Ordinary closing times and days off.
        ({"description": "定休日は月曜。年中無休ではありません"}, True),
        ({"description": "休業日: 水曜"}, True),
        ({"description": "日曜休業、年末年始は休業、夏季休業あり"}, True),
        ({"description": "毎日22時閉店、日曜は21:30に閉店"}, True),
        ({"description": "閉店は23時、ラストオーダーは閉店の30分前"}, True),
        ({"note": "当日の分が完売次第、閉店となります。"}, True),
        ({"description": "Closed on Mondays"}, True),
        ({"description": "This business is closed on Mondays."}, True),
        ({"note": "Closes early; closed in August"}, True),
        ({"note": "2026-02-21営業終了"}, False),
        ({"note": "営業を終了しました"}, False),
        ({"description": "毎日22時営業終了"}, True),
        ({"description": "営業終了は21時、売り切れ次第営業終了"}, True),
        ({"description": "営業終了後の清掃、営業終了時間は不定"}, True),
        ({"shop": "vacant"}, False),
        ({"shop": "toys"}, True),
        # With a date it is the end of the shop, whatever follows.
        ({"note": "2026年10月閉店後、空き店舗"}, False),
        ({"note": "2026-10-01 12:30 閉店"}, False),
        ({"note": "2026/10/01に22時閉店"}, False),
        ({"note": "令和8年10月末閉店後は未定"}, False),
        ({"note": "2026年閉店後、空き店舗"}, False),
        ({"note": "10月末閉店後は未定"}, False),
        ({"note": "2026年10月上旬に営業終了後、改装"}, False),
        ({"note": "12月31日18時閉店"}, True),
        ({"description": "創業50年 22時閉店"}, True),
        ({"note": "2026年10月から22時閉店"}, True),
        ({"note": "2026年10月1日より21時閉店に変更"}, True),
        ({"note": "2026-10-01: 平日は22時閉店"}, True),
        # The old use of the building, or this shop?
        ({"disused__amenity": "yes"}, False),
        ({"disused__amenity": "restaurant", "disused__name": "架空亭"}, False),
        ({"disused__amenity": "cafe", "disused__name": "架空亭"}, False),
        ({"disused__amenity": "atm", "disused__name__en": "Mihon Bank"}, True),
        ({"disused__amenity": "cafe", "disused__name": "昔の喫茶"}, True),
        ({"disused__amenity": "restaurant", "disused__name": "昔の食堂"}, True),
        ({"disused__amenity": "cafe"}, True),
        # Both in one text.
        ({"note": "日曜休業だったが、現在は休業中"}, False),
    ],
)
def test_closed_places(world, tags, kept):
    tags = dict(tags)
    world.osm([fake_poi(1, tags.pop("name", "架空亭"), 0, **tags), fake_poi(2, "別の店")])
    data, out = go(world)
    assert ("osm-n1" in [p["id"] for p in data["places"]]) is kept
    assert out["counts"]["closed or disused"] == (not kept)


@pytest.mark.parametrize(
    ("tags", "kept"),
    [
        ({"name": "出会いカフェ見本"}, False),
        ({"name": "出会いカフェ見本", "cuisine": "coffee_shop"}, False),
        ({"name": "まんがパーク"}, False),
        ({"name": "漫画喫茶 見本"}, False),
        ({"name": "見本マンガカフェ"}, False),
        ({"name": "見本ドア", "description": "インターネットカフェ"}, False),
        ({"name": "インターネットカフェ見本"}, False),
        ({"name": "ネットカフェ 見本"}, False),
        ({"name": "見本サイバーカフェ"}, False),
        ({"name": "Mihon Internet Cafe"}, False),
        ({"name": "見本", "name__en": "Mihon Manga Cafe"}, False),
        ({"name": "カラオケ見本館", "amenity": "pub"}, False),
        ({"name": "Mihon Karaoke", "amenity": "pub"}, False),
        ({"name": "ひなた", "amenity": "pub", "description": "カラオケの店"}, False),
        # Serves food or drink.
        ({"name": "カラオケダイニング見本", "amenity": "pub"}, True),
        ({"name": "Mihon Karaoke & Dining", "amenity": "pub"}, True),
        ({"name": "カラオケスナック見本", "amenity": "pub"}, True),
        ({"name": "カラオケ喫茶の見本"}, True),
        ({"name": "カラオケバー見本", "amenity": "pub"}, True),
        ({"name": "カラオケ見本", "amenity": "pub", "cuisine": "izakaya"}, True),
        ({"name": "カラオケ見本", "amenity": "restaurant"}, True),
        ({"name": "インターネットカフェ&レストラン見本"}, True),
        ({"name": "メイドカフェ見本"}, True),
        ({"name": "相席見本屋", "amenity": "pub"}, True),
        # Only by chance, or about something else.
        ({"name": "プラネットカフェ"}, True),
        ({"name": "Planet Cafe"}, True),
        ({"name": "まんがん堂"}, True),
        ({"name": "漫画家の隠れ家"}, True),
        ({"name": "まんがと珈琲"}, True),
        ({"name": "まんが食堂", "amenity": "restaurant"}, True),
        ({"name": "見本珈琲", "description": "インターネットカフェの隣"}, True),
        ({"name": "見本酒場", "amenity": "pub", "description": "カラオケあり。3階"}, True),
        ({"name": "見本酒場", "amenity": "pub", "description": "カラオケ&PUB"}, True),
    ],
)
def test_places_that_are_not_for_eating(world, tags, kept):
    tags = {"amenity": "cafe"} | tags
    world.osm([fake_poi(1, tags.pop("name"), 0, **tags), fake_poi(2, "別の店")])
    data, out = go(world)
    assert ("osm-n1" in [p["id"] for p in data["places"]]) is kept
    assert out["counts"]["not for eating"] == (not kept)


def test_way_ids_and_empty_area(world):
    world.osm([fake_poi(7, "架空亭") | {"type": "way"}])
    assert [p["id"] for p in go(world)[0]["places"]] == ["osm-w7"]
    world.osm([])
    with pytest.raises(ExportRefused):
        area.run_area(world.cfg, world.http, "mihon")
    with pytest.raises(ExportRefused):
        area.run_area(world.cfg, world.http, "nowhere")


# ---------------------------------------------------------------- values


@pytest.mark.parametrize(
    ("tags", "category"),
    [
        ({}, None),
        ({"cuisine": "ramen"}, "ramen"),
        ({"cuisine": "noodle;Ramen"}, "ramen"),
        ({"cuisine": "japanese, tempura"}, "tempura"),
        ({"cuisine": "curry_rice"}, "curry"),
        ({"cuisine": "焼肉"}, "yakiniku"),
        ({"cuisine": "barbecue", "cuisine__ja": "焼肉"}, "yakiniku"),
        ({"cuisine": "donut"}, "dessert"),
        ({"cuisine": "coffee_shop"}, "cafe"),
        ({"cuisine": "chinese"}, "chinese"),
        ({"cuisine": "italian;pizza"}, "italian"),
        ({"cuisine": "burger;american"}, "western"),
        ({"cuisine": "chinese;ramen"}, "ramen"),  # the more exact kind
        ({"cuisine": "italian;coffee_shop"}, "italian"),
        ({"amenity": "cafe", "cuisine": "coffee_shop;pasta"}, None),  # listed as a cafe
        # Not clear.
        ({"cuisine": "chinese;italian"}, None),
        ({"cuisine": "japanese;coffee_shop"}, None),
        ({"cuisine": "ramen;coffee_shop"}, None),
        ({"cuisine": "barbecue"}, None),
        ({"cuisine": "noodle"}, None),
        ({"cuisine": "chicken"}, None),
        ({"cuisine": "soba;udon"}, None),
        ({"cuisine": "ramen", "cuisine__ja": "焼きそば"}, "ramen"),
        ({"amenity": "cafe"}, None),
        ({"name": "架空ラーメン"}, None),
    ],
)
def test_category_needs_a_clear_cuisine_tag(world, tags, category):
    assert one(world, **tags)["category"] == category


@pytest.mark.parametrize(
    ("tags", "website"),
    [
        ({"website": "https://shop.example/a?b=1"}, "https://shop.example/a?b=1"),
        ({"contact__website": "http://shop.example"}, "http://shop.example"),
        ({"website": "shop.example", "contact__website": "https://shop.example"}, "https://shop.example"),
        ({"website": "javascript:alert(1)"}, None),
        ({"website": "ftp://shop.example"}, None),
        ({"website": "https://"}, None),
        ({"website": "https://a.example;https://b.example"}, None),
        ({"website": 'https://a.example/"onclick'}, None),
        ({"website": "https://user:pass@shop.example"}, None),
        ({"website": "https://[broken"}, None),
        ({"website": "https://localhost/"}, None),
    ],
)
def test_websites(world, tags, website):
    assert one(world, **tags)["website"] == website


@pytest.mark.parametrize(
    ("tags", "instagram", "facebook"),
    [
        ({"contact__instagram": "kaku_tei.1"}, "https://www.instagram.com/kaku_tei.1/", None),
        ({"instagram": "@kakutei"}, "https://www.instagram.com/kakutei/", None),
        ({"instagram": "https://instagram.com/kakutei"}, "https://instagram.com/kakutei", None),
        ({"contact__facebook": "kakutei.shop"}, None, "https://www.facebook.com/kakutei.shop/"),
        ({"facebook": "https://ja-jp.facebook.com/kakutei/"}, None, "https://ja-jp.facebook.com/kakutei/"),
        ({"instagram": "架空亭"}, None, None),
        ({"instagram": "kaku tei"}, None, None),
        ({"instagram": "kaku..tei"}, None, None),
        ({"instagram": "a" * 31}, None, None),
        ({"instagram": "www.instagram.com"}, None, None),
        ({"instagram": "instagram.com/kakutei"}, None, None),
        ({"instagram": "https://www.instagram.com/"}, None, None),
        ({"instagram": "https://instagram.com.evil.example/kakutei"}, None, None),
        ({"facebook": "abc"}, None, None),
        ({"facebook": "https://notfacebook.com/kakutei"}, None, None),
    ],
)
def test_social_links(world, tags, instagram, facebook):
    place = one(world, **tags)
    assert (place["instagram"], place["facebook"]) == (instagram, facebook)


CITY = {"addr__province": "東京都", "addr__city": "架空区"}


@pytest.mark.parametrize(
    ("tags", "address"),
    [
        (
            CITY | {"addr__neighbourhood": "見本町一丁目", "addr__block_number": "2", "addr__housenumber": "3"},
            "東京都架空区見本町一丁目2-3",
        ),
        (
            CITY
            | {"addr__quarter": "見本町", "addr__neighbourhood": "1丁目", "addr__block_number": "2",
               "addr__housenumber": "3", "addr__housename": "見本ビル"},
            "東京都架空区見本町1丁目2-3 見本ビル",
        ),
        ({"addr__housenumber": "見本町1-2-3"}, "見本町1-2-3"),
        (CITY | {"addr__quarter": "見本町", "addr__block_number": "２"}, "東京都架空区見本町2"),
        # A city with wards keeps its ward in another tag.
        (
            {"addr__province": "神奈川県", "addr__city": "横浜市", "addr__suburb": "中区", "addr__quarter": "見本町",
             "addr__block_number": "2", "addr__housenumber": "3"},
            "神奈川県横浜市中区見本町2-3",
        ),
        # Not enough to name a place.
        (CITY, None),
        (CITY | {"addr__quarter": "1-2-3"}, None),
        (CITY | {"addr__neighbourhood": "一丁目", "addr__block_number": "2"}, None),
        (CITY | {"addr__quarter": "見本町", "addr__housenumber": "3"}, None),
        ({"addr__housenumber": "1-2-3"}, None),
        ({"addr__postcode": "110-0000"}, None),
    ],
)  # fmt: skip
def test_address_comes_only_from_tags(world, tags, address):
    assert one(world, **tags)["address"] == address


def test_names_and_hours_are_copied_and_simplified_chinese_is_not(world):
    tags = {"name__en": "Kakutei", "name__zh": "架空亭¥500", "branch": "見本店", "opening_hours": "11:00-"}
    place = one(world, **tags)
    assert (place["nameEn"], place["nameZh"], place["branchJa"], place["openingHours"]) == (
        "Kakutei", None, "見本店", "11:00-",
    )  # fmt: skip
    assert one(world, **{"name:zh-Hant": "架空亭繁"})["nameZh"] == "架空亭繁"
    assert one(world, name="架空亭 見本店")["branchJa"] is None


def test_branch_id_comes_from_the_stored_osm_reference(world):
    assert one(world)["branchId"] is None
    node, way = "https://www.openstreetmap.org/node/1", "https://www.openstreetmap.org/way/1"
    write_dataset(world, ("fixture-a", node, "架空亭"), ("fixture-b", way, "架空亭"), ("fixture-c", None, "架空亭"))
    before = world.cfg.dataset_path.read_bytes()
    assert one(world)["branchId"] == "fixture-a"
    assert world.cfg.dataset_path.read_bytes() == before and not world.cfg.db_path.exists()
    write_dataset(world, ("fixture-a", node, "架空亭"), ("fixture-b", node, "架空亭"))
    assert one(world)["branchId"] is None


def test_branch_id_needs_a_similar_name_too(world):
    """The same OSM entry can be given to the next shop in the building."""
    node = "https://www.openstreetmap.org/node/1"
    write_dataset(world, ("fixture-a", node, "架空亭"))
    assert one(world, name="新しい食堂")["branchId"] is None
    assert one(world, name="架空亭 見本店")["branchId"] == "fixture-a"
    assert one(world, name="Kakutei", name__ja="架空亭")["branchId"] == "fixture-a"


def test_the_english_name_alone_does_not_make_a_branch_id(world):
    """nameEn may be one that we typed. Short Latin names are similar too easily."""
    write_dataset(world, ("fixture-a", "https://www.openstreetmap.org/node/1", "架空亭"))
    data = json.loads(world.cfg.dataset_path.read_text())
    data["branches"][0]["nameEn"] = "Kakutei"
    world.cfg.dataset_path.write_text(json.dumps(data))
    assert one(world, name="Kakutei")["branchId"] is None


# ---------------------------------------------------------------- videos


def test_video_is_attached_to_the_place_with_the_name_and_address(world):
    answers(world)
    world.osm([fake_poi(1, "架空亭", 20), fake_poi(2, "別の食堂", 10), fake_poi(3, "架空亭", 300)])
    data, out = go(world, video(1, ("架空亭 見本店", "架空区見本町1-2-3")))
    assert linked(data) == {"osm-n1": ["1"]}
    assert data["places"][1]["videos"] == [{
        "platform": "tiktok", "url": TIKTOK.format(1), "title": "Title 1", "creator": "Creator",
        "creatorUrl": "https://www.tiktok.com/@fixture", "checkedAt": "2026-12-22T12:00:00Z",
    }]  # fmt: skip
    assert out["unmatched"] == []


def test_one_video_for_several_places_and_several_videos_for_one(world):
    answers(world)
    world.osm([fake_poi(1, "架空亭", 20), fake_poi(2, "別の食堂", 10)])
    both = (("架空亭", HERE), ("別の食堂", HERE), ("架空亭", HERE))
    data, _ = go(world, video(2, *both), video(1), video(2))
    assert linked(data) == {"osm-n1": ["2", "1"], "osm-n2": ["2"]}


@pytest.mark.parametrize(
    ("pois", "name", "address", "why"),
    [
        ([("架空亭", 0, {}), ("架空亭", 60, {})], "架空亭", HERE, "several"),
        ([("架空亭", 0, {}), ("もつ焼 架空亭", 40, {})], "架空亭", HERE, "several"),  # one name inside the other
        ([("別の食堂", 0, {})], "架空亭", HERE, "no place"),
        ([("架空亭", 90, {})], "架空亭", HERE, "no place"),
        ([("架空", 10, {})], "架空亭", HERE, "similar"),
        ([("架空亭", 0, {})], "架空亭", "見本駅のそば", "address"),
        ([("架空亭", 0, {})], "架空亭", "東京都架空区見本町9-9-9", "located"),
        # Another branch, or another address, inside the area and within 80 m.
        ([("架空亭", 30, {"branch": "南口店"})], "架空亭 見本店", HERE, "another branch"),
        # 見本店 and 見本駅前店 may be one branch written in two ways, so neither rule it out nor rely on it.
        ([("架空亭", 30, {"branch": "見本駅前店"})], "架空亭 見本店", HERE, "similar"),
        ([("架空亭", 0, {}), ("架空亭", 30, {"branch": "見本駅前店"})], "架空亭 見本店", HERE, "several"),
        ([("架空亭 別館", 30, {})], "架空亭 見本店", HERE, "another branch"),
        ([("架空亭", 30, {"addr__housenumber": "見本町1-2-9"})], "架空亭", HERE, "another branch"),
        ([("架空亭", 30, {})], "架空亭南口店", HERE, "branch"),
        ([("架空亭", 0, {})], "架空亭", "横浜市中区見本町1-2-3", "prefecture"),
        ([("架空亭", 0, {"note": "閉店"}), ("別の食堂", 0, {})], "架空亭", HERE, "no place"),
        ([("架空亭", 0, {"amenity": "bar"}), ("別の食堂", 0, {})], "架空亭", HERE, "left out"),
    ],
)
def test_unclear_videos_are_listed_and_not_attached(world, pois, name, address, why):
    answers(world)
    world.osm(
        [fake_poi(n, p, metres, **tags) for n, (p, metres, tags) in enumerate(pois, 1)] + [fake_poi(50, "端", 500)]
    )
    data, out = go(world, video(1, (name, address)))
    assert linked(data) == {}
    ((row),) = out["unmatched"]
    assert (row["name"], row["url"]) == (name, TIKTOK.format(1)) and why in row["why"]


def test_an_address_located_only_to_the_block_is_not_enough(world):
    answers(world)
    found = {"geometry": {"coordinates": [LNG, LAT]}, "properties": {"title": "東京都架空区見本町1丁目2番"}}
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(200, json=[found])
    data, out = go(world, video(1))
    assert linked(data) == {} and "block" in out["unmatched"][0]["why"]


def test_the_reason_is_not_the_failure_of_another_address(world):
    answers(world)
    found = {"geometry": {"coordinates": [LNG, LAT]}, "properties": {"title": "東京都架空区見本町1丁目2番"}}
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(
        503 if r.url.params["q"].endswith("1-2-3") else 200, json=[found]
    )
    out = go(world, video(1), video(2, ("架空亭", "東京都架空区見本町1-2-4")))[1]
    why = {row["url"]: row["why"] for row in out["unmatched"]}
    assert "503" in why[TIKTOK.format(1)] and "block" in why[TIKTOK.format(2)]


def test_right_branch_is_chosen_next_to_another_branch(world):
    answers(world)
    world.osm([fake_poi(1, "架空亭", 10, branch="別館"), fake_poi(2, "架空亭", 50, branch="見本店")])
    assert linked(go(world, video(1, ("架空亭 見本店", HERE)))[0]) == {"osm-n2": ["1"]}


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_unavailable_links_are_dropped(world, status):
    answers(world, missing=["1"], status=status)
    data, out = go(world, video(1), video(2))
    assert linked(data) == {"osm-n1": ["2"]}
    assert [r["url"][-1] for r in out["dropped"]] == ["1"] and str(status) in out["dropped"][0]["why"]


def test_links_are_not_published_unchecked(world):
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(429)
    data, out = go(world, video(1), video(2))
    assert linked(data) == {} and len(out["dropped"]) == 2
    assert [r.url.host for r in world.requests].count("www.tiktok.com") == 1  # refused: stop asking


def test_an_answer_without_a_title_proves_nothing(world):
    """TikTok gives this answer for invented video ids too."""
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(200, json={"type": "video", "html": "<iframe></iframe>"})
    data, out = go(world, video(1), video(2, checkedAt="2026-12-21T00:00:00Z"))
    assert [(v["url"][-1], v["title"], v["creator"], v["checkedAt"]) for v in data["places"][0]["videos"]] == [
        ("2", None, None, "2026-12-21T00:00:00Z")  # a person opened this one
    ]
    assert [r["url"][-1] for r in out["dropped"]] == ["1"] and "could not be checked" in out["dropped"][0]["why"]
    assert [(m["url"][-1], m["place"]) for m in out["matched"]] == [("1", "osm-n1"), ("2", "osm-n1")]


@pytest.mark.parametrize("title", [None, "", "   ", 5])
def test_an_answer_with_an_empty_title_proves_nothing(world, title):
    body = {"title": title, "author_name": "Creator", "author_url": "https://www.tiktok.com/@fixture"}
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(200, json=body)
    data, out = go(world, video(1))
    assert linked(data) == {} and "could not be checked" in out["dropped"][0]["why"]


@pytest.mark.parametrize("answer", [httpx.Response(200, json={}), httpx.Response(200, text="?"), httpx.Response(418)])
def test_unhelpful_answers_do_not_stop_later_links(world, answer):
    answers(world)
    good = world.routes["www.tiktok.com"]
    world.routes["www.tiktok.com"] = lambda r: good(r) if r.url.params["url"][-1] == "5" else answer
    data, out = go(world, *(video(n) for n in (1, 2, 3, 4, 5)))
    assert linked(data) == {"osm-n1": ["5"]} and len(out["dropped"]) == 4


def test_server_failures_stop_the_platform_and_say_so(world):
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(503)
    world.routes["www.youtube.com"] = lambda r: httpx.Response(200, json={
        "title": "T", "author_name": "C", "author_url": "https://www.youtube.com/@fixture"})  # fmt: skip
    clip = video(6) | {"url": "https://www.youtube.com/shorts/fixture-vid"}
    data, out = go(world, *(video(n) for n in (1, 2, 3, 4)), clip)
    asked = {r.url.params["url"][-1] for r in world.requests if r.url.host == "www.tiktok.com"}
    assert asked == {"1", "2", "3"}
    assert [("503" in r["why"], "not asked" in r["why"]) for r in out["dropped"]] == [(True, False)] * 3 + [
        (False, True)
    ]
    assert linked(data) == {"osm-n1": ["d"]}  # the other platform goes on


@pytest.mark.parametrize(
    ("given", "published"),
    [
        ("https://www.tiktok.com/@a/video/1?_t=8x&_r=1#x", "https://www.tiktok.com/@a/video/1"),
        ("https://www.tiktok.com/@a/video/1?id=9&v=2", "https://www.tiktok.com/@a/video/1"),
        ("https://www.instagram.com/reel/AbC/?igsh=xyz&utm_source=qr", "https://www.instagram.com/reel/AbC/"),
        ("https://www.instagram.com/kakutei/reel/AbC/?igsh=xyz", "https://www.instagram.com/reel/AbC/"),
        ("https://m.facebook.com/share/r/1AbC?mibextid=z", "https://www.facebook.com/share/r/1AbC/"),
        ("https://www.facebook.com/reel/2?fs=e&s=T", "https://www.facebook.com/reel/2"),
        ("https://youtube.com/shorts/fixture-vid?si=abc", "https://www.youtube.com/shorts/fixture-vid"),
        ("https://youtube.com/shorts/fixture-vid?si=abc&t=9", "https://www.youtube.com/shorts/fixture-vid"),
    ],
)  # fmt: skip
def test_tracking_codes_are_dropped(world, given, published):
    answers(world)
    data, _ = go(world, video(1, checkedAt="2026-12-21T00:00:00Z") | {"url": given})
    assert [v["url"] for v in data["places"][0]["videos"]] == [published]


@pytest.mark.parametrize(
    "urls",
    [
        ("https://www.tiktok.com/@a/video/1?_t=8x", "https://www.tiktok.com/@a/video/1/", "https://www.tiktok.com/@a/video/1?_r=1"),
        ("https://www.instagram.com/reel/AbC/?igsh=x", "https://www.instagram.com/reel/AbC?igsh=y"),
        ("https://www.facebook.com/reel/12?mibextid=z", "https://m.facebook.com/reel/12/"),
        ("https://www.youtube.com/shorts/fixture-vid?si=q", "https://m.youtube.com/shorts/fixture-vid?t=5"),
    ],
)  # fmt: skip
def test_one_video_with_different_codes_is_attached_and_asked_once(world, urls):
    answers(world)
    data, _ = go(world, *(video(1, checkedAt="2026-12-21T00:00:00Z") | {"url": u} for u in urls))
    assert len(data["places"][0]["videos"]) == 1
    assert len([r for r in world.requests if r.url.path == "/oembed"]) <= 1


@pytest.mark.parametrize(
    ("url", "reel"),
    [
        ("https://www.tiktok.com/@a.b_c/video/123", True),
        ("https://www.tiktok.com/@a/photo/123", False),
        ("https://vm.tiktok.com/ZMabc12/", False),
        ("https://www.tiktok.com/t/ZTabc12/", False),
        ("https://www.tiktok.com/foryou?item_id=123", False),
        ("https://www.tiktok.com/@a", False),
        ("https://www.tiktok.com/@a/live", False),
        ("https://www.tiktok.com/tag/food", False),
        ("https://ads.tiktok.com/@a/video/123", False),
        ("https://user:pass@www.tiktok.com/@a/video/123", False),
        ("https://www.instagram.com/p/AbC-1_/", False),
        ("https://www.instagram.com/reel/AbC/", True),
        ("https://www.instagram.com/kakutei/reel/AbC/", True),
        ("https://www.instagram.com/share/reel/AbC", False),
        ("https://www.instagram.com/kakutei/", False),
        ("https://www.instagram.com/explore/tags/food/", False),
        ("https://www.instagram.com/reels/audio/123/", False),
        ("https://www.instagram.com/stories/kakutei/123/", False),
        ("https://www.facebook.com/reel/123", True),
        ("https://m.facebook.com/watch/?v=123&ref=x", False),
        ("https://www.facebook.com/kakutei/videos/123/", False),
        ("https://www.facebook.com/kakutei/videos/a-title/123", False),
        ("https://www.facebook.com/kakutei/posts/pfbid0abc", False),
        ("https://www.facebook.com/groups/1/posts/2/", False),
        ("https://www.facebook.com/permalink.php?story_fbid=1&id=2", False),
        ("https://www.facebook.com/share/v/1AbC/", False),
        ("https://www.facebook.com/groups/1/?multi_permalinks=2", False),
        ("https://www.facebook.com/story.php?story_fbid=1", False),
        ("https://www.facebook.com/watch/?ref=saved", False),
        ("https://www.facebook.com/kakutei", False),
        ("https://www.facebook.com/kakutei/videos", False),
        ("https://www.facebook.com/share/r/1AbC/", True),
        ("https://www.youtube.com/shorts/fixture-vid", True),
        ("https://www.youtube.com/watch?v=fixture-vid", False),
        ("https://youtu.be/fixture-vid", False),
        ("https://www.youtube.com/@fixture", False),
        ("https://www.youtube.com/playlist?list=PL1", False),
    ],
)
def test_only_reels_are_accepted(world, url, reel):
    answers(world)
    data, out = go(world, video(1, checkedAt="2026-12-21T00:00:00Z") | {"url": url})
    assert len(data["places"][0]["videos"]) == reel
    assert [r["url"] for r in out["dropped"]] == ([] if reel else [url])
    if not reel:
        assert not [r for r in world.requests if r.url.path == "/oembed"]


@pytest.mark.parametrize(
    "url", ["https://vm.tiktok.com/ZMabc12/", "https://www.tiktok.com/t/ZT1/", "https://fb.watch/a1/"]
)
def test_short_links_say_what_to_do(world, url):
    _, out = go(world, video(1) | {"url": url})
    assert "paste the full link" in out["dropped"][0]["why"]


def test_a_landscape_video_is_refused_even_after_a_good_answer(world):
    """The /shorts/ link of a normal video works too, and only the size in the answer gives it away."""
    size = {"width": 113, "height": 200}
    body = {"title": "T", "author_name": "C", "author_url": "https://www.youtube.com/@fixture"}
    world.routes["www.youtube.com"] = lambda r: httpx.Response(200, json=body | size)
    short = video(1, checkedAt="2026-12-21T00:00:00Z") | {"url": "https://www.youtube.com/shorts/fixture-vid"}
    assert linked(go(world, short)[0]) == {"osm-n1": ["d"]}
    size |= {"width": 200, "height": 113}
    world.cfg.now = lambda: datetime(2027, 1, 18, tzinfo=UTC)  # asked again after 25 days
    for _ in range(2):
        data, out = go(world, short)
        assert linked(data) == {} and "landscape" in out["dropped"][0]["why"]
    # What a person saw in the browser does not overrule that answer when YouTube cannot be reached later.
    world.routes["www.youtube.com"] = lambda r: httpx.Response(503)
    for day in (datetime(2027, 1, 19, tzinfo=UTC), datetime(2027, 3, 1, tzinfo=UTC)):
        world.cfg.now = lambda day=day: day
        data, out = go(world, short)
        assert linked(data) == {} and "landscape" in out["dropped"][0]["why"]


def test_an_old_file_with_other_links_is_replaced_without_force(world):
    """The current file may still hold watch links. Leaving them out is on purpose, so it is not a loss."""
    answers(world)
    data, _ = go(world, video(1))
    data["places"][0]["videos"][0] |= {"platform": "youtube", "url": "https://www.youtube.com/watch?v=fixture-vid&t=9s"}
    area_file(world).write_text(json.dumps(data))
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(503)
    inputs(world, "area_videos.json", {"area": "mihon", "videos": []})
    assert linked(go(world)[0]) == {}


def test_the_question_to_oembed_names_the_video(world):
    answers(world)
    urls = ("https://youtube.com/shorts/fixture-vid?si=abc&t=90", "https://www.tiktok.com/@a/video/1?_t=8x")
    go(world, *(video(1) | {"url": u} for u in urls))
    assert [r.url.params["url"] for r in world.requests if r.url.path == "/oembed"] == [
        "https://www.youtube.com/shorts/fixture-vid", "https://www.tiktok.com/@a/video/1",
    ]  # fmt: skip


def test_codes_are_dropped_from_the_place_links_too(world):
    place = one(world, instagram="https://instagram.com/kakutei?igsh=x",
                facebook="https://www.facebook.com/profile.php?id=9&mibextid=z")  # fmt: skip
    assert place["instagram"] == "https://instagram.com/kakutei"
    assert place["facebook"] == "https://www.facebook.com/profile.php?id=9"


def test_a_date_does_not_save_an_unavailable_link(world):
    answers(world, missing=["1"])
    data, out = go(world, video(1, checkedAt="2026-12-21T00:00:00Z"))
    assert linked(data) == {} and "unavailable" in out["dropped"][0]["why"]


def test_instagram_and_facebook_need_the_date_a_person_checked_them(world):
    reel = {"url": "https://www.instagram.com/reel/fixture1", "places": [{"name": "架空亭", "address": HERE}]}
    opened = {"url": "https://www.facebook.com/reel/2", "checkedAt": "2026-12-21T00:00:00Z"}
    data, out = go(world, reel, reel | opened)
    assert data["places"][0]["videos"] == [{
        "platform": "facebook", "url": "https://www.facebook.com/reel/2", "title": None, "creator": None,
        "creatorUrl": None, "checkedAt": "2026-12-21T00:00:00Z",
    }]  # fmt: skip
    assert "checkedAt" in out["dropped"][0]["why"]
    assert {r.url.host for r in world.requests} == {"msearch.gsi.go.jp"}


def test_other_sites_and_broken_input(world):
    data, out = go(world, video(1) | {"url": "https://example.com/video/1"})
    assert linked(data) == {} and len(out["dropped"]) == 1
    before = (world.cfg.public_dir / "areas" / "mihon.json").read_bytes()
    with pytest.raises(ExportRefused):
        go(world, video(1) | {"url": "javascript:alert(1)"})
    assert (world.cfg.public_dir / "areas" / "mihon.json").read_bytes() == before


def test_videos_of_another_area_are_ignored(world):
    inputs(world, "area_videos.json", {"area": "elsewhere", "videos": [video(1)]})
    data, _ = go(world)
    assert linked(data) == {} and world.requests == []


def test_output_is_the_same_apart_from_generated_at(world):
    answers(world)
    pois = [fake_poi(2, "別の食堂", 10), fake_poi(1, "架空亭", 10), fake_poi(3, "架空軒", -10)]
    world.osm(pois)
    first, _ = go(world, video(1), video(2))
    asked = len(world.requests)
    world.osm(pois[::-1])
    world.cfg.now = lambda: datetime(2026, 12, 23, tzinfo=UTC)
    second, _ = go(world, video(1), video(2))
    assert first["generatedAt"] != second["generatedAt"]
    assert first | {"generatedAt": ""} == second | {"generatedAt": ""}
    assert len(world.requests) == asked  # checked links and addresses are remembered


def test_checks_are_repeated_after_25_days_and_expire_after_30(world):
    answers(world)
    go(world, video(1))
    world.routes["www.tiktok.com"] = lambda r: httpx.Response(500)
    world.cfg.now = lambda: datetime(2027, 1, 18, tzinfo=UTC)  # 27 days later
    assert linked(go(world)[0]) == {"osm-n1": ["1"]}
    world.cfg.now = lambda: datetime(2027, 1, 25, tzinfo=UTC)
    assert linked(go(world)[0]) == {}
    answers(world, missing=["1"])
    world.cfg.now = lambda: datetime(2027, 1, 18, tzinfo=UTC)
    assert linked(go(world)[0]) == {}


def test_command_line(world, monkeypatch, capsys):
    monkeypatch.setattr(cli, "Config", lambda: world.cfg)
    monkeypatch.setattr(cli, "Http", lambda: world.http)
    assert cli.main(["area", "mihon"]) == 0
    assert json.loads(capsys.readouterr().out)["counts"]["places"] == 1
    assert cli.main(["area", "nowhere"]) == 1


# ---------------------------------------------------------------- not overwriting a good file


def area_file(world):
    return world.cfg.public_dir / "areas" / "mihon.json"


def test_gsi_failure_does_not_remove_a_video(world):
    answers(world)
    go(world, video(1))
    before = area_file(world).read_bytes()
    world.cfg.gsi_cache_path.unlink()
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(503)
    with pytest.raises(ExportRefused, match="(?s)GSI.*video/1.*--force"):
        go(world)
    assert area_file(world).read_bytes() == before
    area.run_area(world.cfg, world.http, "mihon", force=True)
    assert linked(json.loads(area_file(world).read_text())) == {}


def test_gsi_failure_without_a_loss_still_writes(world):
    answers(world)
    go(world, video(1))
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(503)
    data, out = go(world, video(1), video(2, ("架空亭", "東京都架空区見本町7-7-7")))  # the first address is remembered
    assert linked(data) == {"osm-n1": ["1"]} and len(out["unmatched"]) == 1


def test_a_video_taken_out_of_the_input_is_not_a_loss(world):
    answers(world)
    go(world, video(1), video(2))
    world.routes["msearch.gsi.go.jp"] = lambda r: httpx.Response(503)
    data, _ = go(world, video(2), video(3, ("架空亭", "東京都架空区見本町7-7-7")))
    assert linked(data) == {"osm-n1": ["2"]}


@pytest.mark.parametrize("content", [None, "{broken"])
def test_missing_umamap_json_does_not_replace_the_file(world, content):
    go(world)
    before = area_file(world).read_bytes()
    world.cfg.dataset_path.unlink()
    if content:
        world.cfg.dataset_path.write_text(content)
    with pytest.raises(ExportRefused, match="(?s)umamap.json.*--force"):
        go(world)
    assert area_file(world).read_bytes() == before
    area.run_area(world.cfg, world.http, "mihon", force=True)
    area_file(world).unlink()
    go(world)  # nothing to lose


@pytest.mark.parametrize("content", [None, {"area": "elsewhere", "videos": []}])
def test_missing_video_input_does_not_remove_the_videos(world, content):
    answers(world)
    go(world, video(1))
    before = area_file(world).read_bytes()
    if content:
        inputs(world, "area_videos.json", content)
    else:
        (world.cfg.inputs_dir / "area_videos.json").unlink()
    with pytest.raises(ExportRefused, match="(?s)area_videos.json.*--force"):
        go(world)
    assert area_file(world).read_bytes() == before
    area.run_area(world.cfg, world.http, "mihon", force=True)
    assert linked(json.loads(area_file(world).read_text())) == {}
    go(world)  # no videos left to lose


def test_an_empty_list_for_this_area_removes_the_videos_on_purpose(world):
    answers(world)
    go(world, video(1))
    inputs(world, "area_videos.json", {"area": "mihon", "videos": []})
    assert linked(go(world)[0]) == {}


def test_refusal_exit_code_and_force_option(world, monkeypatch, capsys):
    monkeypatch.setattr(cli, "Config", lambda: world.cfg)
    monkeypatch.setattr(cli, "Http", lambda: world.http)
    go(world)
    world.cfg.dataset_path.unlink()
    assert cli.main(["area", "mihon"]) == 1
    assert "umamap.json" in capsys.readouterr().err
    assert cli.main(["area", "mihon", "--force"]) == 0
