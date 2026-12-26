"""Which language a reel is in. The texts are made up."""

import pytest

from umamap.language import language_of


@pytest.mark.parametrize(
    ("title", "description", "spoken", "expected"),
    [
        ("上野の行列ラーメンに行ってきた", "", None, "ja"),
        ("The best ramen in Tokyo you have to try", "", None, "en"),
        (
            "Best Ramen at 見本食堂 in Shinjuku, Tokyo",
            "",
            None,
            "en",
        ),  # the sign of the shop is Japanese, the video is not
        ("東京必吃的拉麵，真的超好吃", "", None, "zh-Hant"),
        ("东京必吃的拉面，真的很好吃", "", None, "zh-Hans"),
        ("도쿄에서 꼭 먹어야 하는 라멘", "", None, "ko"),
        (
            "【見本商店】門前仲町",
            "行列のできるお店です。ぜひ行ってみてください",
            None,
            "ja",
        ),  # a Japanese title without kana
        ("【見本商店】門前仲町", "", None, None),
        ("行列ラーメン #japanesefood #tokyo #foodie #ramen #streetfood", "", None, "ja"),  # hashtags do not count
        ("【見本商店】門前仲町駅", "", None, "ja"),  # 駅 is written like this in Japan only
        ("満腹になれるオムライスのお店！ Hearty and budget friendly omurice for you", "", None, "ja"),
        ("自家焙煎珈琲 見本珈琲店 神保町", "", None, None),
        ("感謝還元祭 和牛焼肉食放題 新宿歌舞伎町", "", None, "ja"),
        ("東京必吃の燒肉推薦，真的超好吃", "", None, "zh-Hant"),
        ("Los mejores restaurantes de ramen en Tokio", "", None, None),
        ("Udon de Tokyo is the best noodle shop", "", None, "en"),
        ("驚愕の爆汁餃子！", "見本町の人気店に行ってきました。とてもおいしいです", None, "ja"),
        ("餃子 炒飯 町中華 中野坂上", "", None, None),
        ("", "", None, None),
        # What the uploader set.
        ("行列のできるラーメン", "", "en", "ja"),  # English is only the setting of the account
        ("Eating ramen in Tokyo with my friends", "", "en-US", "en"),
        ("🍜", "", "en", "en"),
        ("中野の最強ラーメン | Must-go Ramen in Nakano", "", "zh-HK", "zh-Hant"),
        ("新宿的拉面", "", "zh-CN", "zh-Hans"),
        ("Street food creamy crepe compilation", "", "ja", "ja"),
        ("行列のできるラーメン", "", "zxx", "ja"),  # no speech
    ],
)
def test_language(title, description, spoken, expected):
    assert language_of(title, description, spoken) == expected
