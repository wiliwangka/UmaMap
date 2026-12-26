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
        ("東京都東村山市本町2-3-4", "東村山市本町2-3-4", ""),
        ("東京都町田市原町田6-1-2", "町田市原町田6-1-2", ""),
        ("〒231-0023 神奈川県 横浜市 中区 山下町189-9 1F", "神奈川県横浜市中区山下町189-9", "1F"),
        ("神奈川県川崎市川崎区駅前本町１番地２", "神奈川県川崎市川崎区駅前本町1-2", ""),
        ("神奈川県鎌倉市小町二丁目３番４号", "神奈川県鎌倉市小町2-3-4", ""),
        ("埼玉県さいたま市大宮区桜木町1-2-3", "埼玉県さいたま市大宮区桜木町1-2-3", ""),
        ("千葉県市川市八幡2-3-4", "千葉県市川市八幡2-3-4", ""),
        ("神奈川県横浜市中区山下町189番地の3", "神奈川県横浜市中区山下町189-3", ""),
        ("神奈川県鎌倉市小町1丁目2番地の5 2F", "神奈川県鎌倉市小町1-2-5", "2F"),
        ("神奈川県三浦郡 葉山町堀内1-2", "神奈川県三浦郡葉山町堀内1-2", ""),
        ("神奈川県三浦郡葉山町堀内1-2", "神奈川県三浦郡葉山町堀内1-2", ""),
        ("千葉縣松戶市本町1-2-3", "千葉県松戸市本町1-2-3", ""),
        ("神奈川県横浜市保土ヶ谷区和田1-2-3", "神奈川県横浜市保土ケ谷区和田1-2-3", ""),
        # The repeated-character mark is part of the official spelling.
        ("東京都渋谷区代々木1丁目2番3号 佐々木ビル 1F", "渋谷区代々木1-2-3", "佐々木ビル 1F"),
        ("東京都澀谷區代代木1-2-3", "渋谷区代々木1-2-3", ""),
        ("東京都世田谷區等等力1-2-3", "世田谷区等々力1-2-3", ""),
        ("千葉県市川市市川1-2-3", "千葉県市川市市川1-2-3", ""),
        # The rest of Japan. Names with 市, 町, 村 or 郡 inside, and towns in a county.
        ("大阪府大阪市北区梅田１丁目２番３号 見本ビル2F", "大阪府大阪市北区梅田1-2-3", "見本ビル2F"),
        ("大阪府東大阪市見本町1-2-3", "大阪府東大阪市見本町1-2-3", ""),
        ("大阪府堺市堺区見本町3丁22-1", "大阪府堺市堺区見本町3-22-1", ""),
        ("福岡県北九州市小倉北区見本町1-2-3", "福岡県北九州市小倉北区見本町1-2-3", ""),
        ("三重県四日市市見本町1-2", "三重県四日市市見本町1-2", ""),
        ("広島県廿日市市見本1-2-3", "広島県廿日市市見本1-2-3", ""),
        ("新潟県十日町市見本町1-2", "新潟県十日町市見本町1-2", ""),
        ("新潟県村上市見本町1-2", "新潟県村上市見本町1-2", ""),
        ("愛知県蒲郡市港町1-2", "愛知県蒲郡市港町1-2", ""),
        ("福島県郡山市見本町1-2-3", "福島県郡山市見本町1-2-3", ""),
        ("山口県山口市小郡見本町1-2", "山口県山口市小郡見本町1-2", ""),
        ("群馬県佐波郡玉村町見本1-2", "群馬県佐波郡玉村町見本1-2", ""),
        ("山梨県西八代郡市川三郷町見本1-2", "山梨県西八代郡市川三郷町見本1-2", ""),
        ("宮城県柴田郡村田町見本1-2", "宮城県柴田郡村田町見本1-2", ""),
        ("奈良県高市郡明日香村見本1-2", "奈良県高市郡明日香村見本1-2", ""),
        ("北海道余市郡余市町見本1-2", "北海道余市郡余市町見本1-2", ""),
        ("富山県中新川郡上市町見本1-2", "富山県中新川郡上市町見本1-2", ""),
        # The streets of Sapporo, and the way to a house in Kyoto.
        ("北海道札幌市中央区南3条西4丁目1-2", "北海道札幌市中央区南三条西4-1-2", ""),
        ("北海道札幌市中央区南三条西四丁目1番地2", "北海道札幌市中央区南三条西4-1-2", ""),
        ("北海道札幌市西区琴似1条5丁目1-2", "北海道札幌市西区琴似一条5-1-2", ""),
        ("大阪府堺市堺区見本町三丁22番1号", "大阪府堺市堺区見本町3-22-1", ""),
        ("北海道旭川市3条通8丁目1-2", "北海道旭川市三条通8-1-2", ""),
        ("北海道札幌市中央区北10条西20丁目1-2", "北海道札幌市中央区北十条西20-1-2", ""),
        ("京都府京都市中京区寺町通三条上る見本町406-2", "京都府京都市中京区見本町406-2", ""),
        ("京都府京都市下京区四条通寺町東入る見本町1-2", "京都府京都市下京区見本町1-2", ""),
        ("京都府京都市東山区見本町北側1-2", "京都府京都市東山区見本町北側1-2", ""),
    ],
)
def test_address_forms(raw, key, rest):
    address = parse_address(raw)
    assert (address.key, address.rest) == (key, rest)


def test_wards_of_the_same_name_in_two_cities_differ():
    keys = {
        parse_address(f"{city}緑区見本町1-2-3").key
        for city in ("神奈川県横浜市", "神奈川県相模原市", "埼玉県さいたま市")
    }
    assert len(keys) == 3
    assert parse_address("神奈川県横浜市緑区見本町1-2-3").query == "神奈川県横浜市緑区見本町1-2-3"
    assert parse_address("東京都中央区見本町1-2-3").query == "東京都中央区見本町1-2-3"


def test_two_spellings_of_one_ward_are_the_same_town():
    a, b, c = (parse_address(f"神奈川県横浜市{ward}和田1-2-3") for ward in ("保土ヶ谷区", "保土ケ谷区", "南区"))
    assert a.same_town(b) and not a.same_town(c)
    assert "保土ヶ谷区" in a.display  # shown as the source wrote it


def test_a_county_and_a_section_that_are_left_out_make_no_other_town():
    full = parse_address("群馬県吾妻郡見本町大字草津1-2")
    assert all(full.same_town(parse_address(f"群馬県{x}1-2")) for x in ("見本町草津", "吾妻郡見本町草津"))
    assert not full.same_town(parse_address("群馬県見本市草津1-2"))


@pytest.mark.parametrize("raw", ["大阪市北区梅田1-2-3", "東京都新宿区", "", "surprise"])
def test_an_address_needs_a_prefecture_and_a_number(raw):
    assert parse_address(raw) is None


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("麵屋翔", "麺屋 翔"), ("とんかつ山家", "トンカツ山家 上野店"), ("淺草炸肉餅", "浅草メンチ"),
        ("壽司三昧", "すしざんまい"), ("Roast Beef 大野", "ローストビーフ大野"), ("Pelican Cafe", "Pelican Café"),
        ("敘敘苑燒肉", "叙々苑"), ("五代目花山烏冬", "花山うどん銀座店"),
        ("元祖寿司 上野店", "元祖寿司"),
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
        ("ラーメン上野店", "ラーメン凪"),  # without its place, the first is only a food word
        ("ラーメン上野店", "らーめん"),
    ],
)
def test_different_name(a, b):
    assert not names.similar([a], [b])


def test_a_name_of_food_words_keeps_its_branch():
    assert names.similar(["ラーメン"], ["ラーメン上野店"], "上野店")
    assert names.similar(["ラーメン"], ["ラーメン上野店"], "上野店", "上野店")
    assert not names.similar(["ラーメン"], ["ラーメン銀座店"], "上野店")
    assert not names.similar(["元祖寿司"], ["すし上野店"], "上野店")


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
