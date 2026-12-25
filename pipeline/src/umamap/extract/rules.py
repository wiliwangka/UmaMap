"""Finds restaurants in blog text that lists an address block for each one."""

from __future__ import annotations

import re

from pydantic import ValidationError

from ..hours import from_chinese
from ..models import Candidate
from ..normalize import nfkc, parse_address

_ADDRESS = re.compile(r"^\W*(?:店家)?(?:地址|住所|店址|所在地)\s*[:：]?\s*(.*)$")
_HOURS = re.compile(r"^\W*(?:營業時間|营业时间|営業時間)\s*[:：]?\s*(.*)$")
_LABEL = re.compile(
    r"^\W*(?:電話|TEL|營業時間|営業時間|官網|公式|評價|熱門分店|交通|食べログ|tabelog|IG|付款|文章介紹|參考文章|✅|https?:)",
    re.IGNORECASE,
)
_KIND = [
    ("ramen", "拉麵|沾麵|ラーメン|らーめん|らぁめん|らぁ麺|ramen|つけ麺|つけめん|中華そば|中華蕎麦|油そば|まぜそば|"
              "担々麺|麺処|麺屋|麺や|麵屋"),
    ("tonkatsu", "炸豬排|とんかつ"),
    ("gyukatsu", "炸牛排|牛かつ"),
    ("yakiniku", "燒肉|焼肉"), ("sushi", "壽司|寿司|鮨|すし"), ("unagi", "鰻|うなぎ"), ("udon", "烏龍麵|烏冬|うどん"),
    ("soba", "蕎麥|蕎麦|(?<!焼き)(?<!焼)(?<!やき)そば"), ("yakitori", "燒鳥|焼鳥|串燒"), ("tempura", "天婦羅|天ぷら"),
    ("curry", "咖哩|カレー"), ("gyoza", "餃子"), ("matcha", "抹茶"), ("bakery", "麵包|ベーカリー|パン屋"),
    ("cafe", "咖啡|喫茶|珈琲|カフェ|cafe"), ("hamburg_steak", "ハンバーグ|hamburg steak"),
    ("izakaya", "居酒屋|酒場"),
    ("chinese", "中華(?!街)|中国料理|中國料理|中国菜|四川|広東料理|上海料理|北京料理|飯店|"
                "麻婆|麻辣|マーラー|火鍋|小籠包|刀削麺"),
    ("italian", "イタリア|トラットリア|リストランテ|ピッツ|ピザ|パスタ|スパゲ|"
                "pizz|pasta|trattoria|ristorante|osteria"),
    ("western", "洋食|フレンチ(?!トースト|フライ)|フランス料理|スペイン|ビストロ|ブラッスリー|"
                "バーガー|ステーキ|ビフテキ|bistro|brasserie|burger|steak"),
]  # fmt: skip


def _category(name: str) -> str:
    return next((c for c, words in _KIND if re.search(words, name, re.IGNORECASE)), "other")


def _clean_address(value: str) -> str:
    # Drop link labels such as "，地圖" and "(地圖)".
    return re.sub(r"[\s，,]*[(（]?(?:google\s*)?地圖[)）]?\s*$", "", value, flags=re.IGNORECASE).strip()


class RuleExtractor:
    name = "rules"

    def extract(self, text: str) -> list[Candidate]:
        lines = [line.strip() for line in text.splitlines()]
        lines = [line for line in lines if line]
        starts = [i for i, line in enumerate(lines) if _ADDRESS.match(line)]
        found: list[Candidate] = []
        for n, i in enumerate(starts):
            value, after = _ADDRESS.match(lines[i]).group(1), i + 1
            if not value and after < len(lines):
                value, after = lines[after], after + 1
            address = _clean_address(value)
            if not parse_address(address):
                continue
            floor = starts[n - 1] if n else -1
            name = self._name_above(lines, i, floor)
            if not name:
                continue
            end = starts[n + 1] if n + 1 < len(starts) else len(lines)
            try:
                found.append(
                    Candidate(
                        name_ja=name if re.search(r"[ぁ-んァ-ヶ]", name) else None,
                        name_zh=None if re.search(r"[ぁ-んァ-ヶ]", name) else name,
                        address=address[:300],
                        category=_category(name),
                        opening_hours=self._hours(lines[after : min(end, after + 8)]),
                    )
                )
            except ValidationError:
                continue
        return found

    @staticmethod
    def _name_above(lines: list[str], index: int, floor: int) -> str | None:
        """The nearest line above the address that is a name rather than a labelled fact."""
        for line in reversed(lines[max(floor + 1, index - 4) : index]):
            if _LABEL.match(line):
                continue
            name = re.sub(r"^\d+\s*[.、]\s*", "", nfkc(line))
            name = re.split(r"[|]", name)[-1].strip()
            return name if 1 < len(name) <= 60 else None
        return None

    @staticmethod
    def _hours(lines: list[str]) -> str | None:
        for i, line in enumerate(lines):
            m = _HOURS.match(line)
            if m:
                value = m.group(1) or (lines[i + 1] if i + 1 < len(lines) else "")
                return from_chinese(value)
        return None
