import pytest

from umamap.hours import from_chinese, is_valid_rule, usable_osm_tag
from umamap.normalize import NameMatcher, branches_agree, name_key, parse_address

names = NameMatcher({"上野", "御徒町", "銀座", "東京"})


@pytest.mark.parametrize(
    ("raw", "key", "rest"),
    [
        ("東京都新宿區西新宿1-10-2 110 ビル 10F", "新宿区西新宿1-10-2", "110 ビル 10F"),
        ("東京都澀谷區神宮前6−13－7", "渋谷区神宮前6-13-7", ""),
        ("東京都千代田區丸之内1-9-1 東京駅一番街B1F", "千代田区丸の内1-9-1", "東京駅一番街B1F"),
        ("東京都東京都墨田區押上1-1-2", "墨田区押上1-1-2", ""),
        ("東京都新宿区西新宿七丁目２２番３４号", "新宿区西新宿7-22-34", ""),
        ("東京都 台東区 上野 十二丁目3番4号", "台東区上野12-3-4", ""),
    ],
)
def test_address_forms(raw, key, rest):
    address = parse_address(raw)
    assert (address.key, address.rest) == (key, rest)


@pytest.mark.parametrize("raw", ["大阪府大阪市北区梅田1-2-3", "東京都新宿区", "", "surprise"])
def test_not_a_tokyo_address(raw):
    assert parse_address(raw) is None


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("麵屋翔", "麺屋 翔"), ("とんかつ山家", "トンカツ山家 上野店"), ("淺草炸肉餅", "浅草メンチ"),
        ("壽司三昧", "すしざんまい"), ("Roast Beef 大野", "ローストビーフ大野"), ("Pelican Cafe", "Pelican Café"),
        ("敘敘苑燒肉", "叙々苑"), ("五代目花山烏冬", "花山うどん銀座店"),
    ],
)  # fmt: skip
def test_same_name(a, b):
    assert names.similar([a], [b])


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("浅草今半", "今半"),
        ("浅草今半", "人形町今半"),
        ("大野", "大野屋"),
        ("今半", "今半 別館"),
        ("February Cafe", "February Kitchen"),
    ],
)
def test_different_name(a, b):
    assert not names.similar([a], [b])


def test_branch_names():
    assert branches_agree("新宿店", "新宿") is True
    assert branches_agree("本店", "奥の院") is False
    assert branches_agree("本店", None) is None
    assert name_key("ラーメン") == name_key("らーめん")


def test_hours():
    assert from_chinese("11:00-23:00 (周一至周日)") == "Mo-Su 11:00-23:00"
    assert from_chinese("11:30-14:00 (周日公休)") == "Mo-Sa 11:30-14:00; Su off"
    assert from_chinese("11:00–22:00 (周一至周五)；17:00-21:00 (周六日)") == "Mo-Fr 11:00-22:00; Sa-Su 17:00-21:00"
    assert from_chinese("24小時") == "24/7"
    for unclear in ("10:00 – 22:00", "11:00-15:00 (週日與國定假日不營業)", "11:00-22:00 (六日中間不休息)", ""):
        assert from_chinese(unclear) is None


def test_hours_checks():
    assert usable_osm_tag("Mo-Su 10:30-04:00")
    assert usable_osm_tag("Mo-Su 11:00-10:00") is None  # a typing error: 23 hours a day
    assert usable_osm_tag("<b>9:00-10:00</b>") is None
    assert not is_valid_rule("Mo-Su 25:00-26:00")
