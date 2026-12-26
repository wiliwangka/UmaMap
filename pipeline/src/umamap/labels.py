"""The shop name that a description labels: 店名：架空亭, 🏠：架空亭 仮町店, or 📍架空亭 above the address."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .japan import PREFECTURES
from .normalize import nfkc

_NAMED = re.compile(
    r"^[^\w【\[]*[【\[]?\s*(?:店舗?名|お店の名前|お店|[🏠🏡🏘])\ufe0f?\s*(?:[】\]]\s*:?|:)\s*(?P<name>.+)$"
)
_HEADING = re.compile(r"^[\W_]*(?:店舗?名|お店の名前)[\W_]*$")  # the name is in the next line
_ABOVE = re.compile(r"^(?:[📍🏠🏡🍴]\ufe0f?\s*(?P<pin>[^:]+)|【(?P<framed>[^】]+)】)$")
# Directly above the address in some channels: ▶︎🏠 架空亭 | 【店舗情報】 架空亭 | 東京 架空亭, then 「丼」¥900
_HOME = re.compile(r"^[\W_]*[🏠🏡]\ufe0f?\s+(?P<name>.+)$|^【(?:店舗|お店の?)情報】\s*(?P<info>.+)$")
_INFO = re.compile(r"^[\W_]*(?:店舗|お店の?)情報[\W_]*$")
_SHORT = "|".join(p if p == "北海道" else p[:-1] for p in PREFECTURES)
_PREFECTURE = re.compile(rf"^(?:{_SHORT})\s+(?P<name>.+)$")
_ADDRESS_MARK = re.compile(r"^[\W_]*(?:住所|所在地|アクセス|場所|address)?[\W_]*$", re.IGNORECASE)
_BRANCH_IN_BRACKETS = re.compile(r"\s*\((?![^()]*(?:名|人気|専門|料理|新|の)店\))([^()]{2,12}店)\)\s*$")
_BEHIND = re.compile(r"\s*\([^)]*\)\s*$|(?:\s+|(?<=店))(?:さん|様)\s*$")  # (オオモリケン), (6/10NewOpen), さん
_AREAS = {a["ja"] for a in json.loads((Path(__file__).parent / "areas.json").read_text(encoding="utf-8"))}
_IN_FRONT = re.compile(r"^[^\w#&@¥☎📞(\[「『【]+(?=\S)|[\s/|]+$")  # ▶︎架空亭, 🍰 架空亭, 架空亭 /
_POP_UP = re.compile(r"pop.?up|ポップアップ|期間限定", re.IGNORECASE)
_NO_NAME = re.compile(
    r"^の[一-龠]|https?:|www\.|[@#]|店舗?(?:情報|詳細|紹介)|(?:お店|詳細|基本|shop)\s*(?:情報|info)|^(?:お店|詳細)|住所|場所"
    r"|営業|定休|電話|アクセス|最寄|駅|エリア|周辺|付近|^(?:access|location|map|address|info|東京)\b"
    r"|\d-\d{3}|\d:\d\d|\d円|[¥☎📞]|祭|フェス|イベント|物産展|催事|です|ます|[都県]\S{1,8}[市区]",
    re.IGNORECASE,
)


def shop_name(title: str, description: str, above: str) -> str | None:
    """`above` is the text in front of the address. None when the description gives no name or several."""
    lines = [line.strip() for line in nfkc(description).splitlines() if line.strip()]
    found = {m["name"] for line in lines if (m := _NAMED.match(line))}
    found = found or {b for a, b in zip(lines, lines[1:], strict=False) if _HEADING.match(a)}
    near = ["", "", *(x.strip() for x in nfkc(above).splitlines() if not _ADDRESS_MARK.match(x))]
    if not found and (m := _HOME.match(near[-1])):
        found = {m["name"] or m["info"]}
    elif not found and _INFO.match(near[-2]):
        found = {near[-1]}
    elif not found and near[-1].startswith("「") and (m := _PREFECTURE.match(near[-2])):
        found = {m["name"]}
    labelled = bool(found)
    if not found and (m := _ABOVE.match(near[-1])):
        found = {m["pin"] or m["framed"]}
    names = {_clean(name) for name in found}
    name = names.pop() if len(names) == 1 else ""
    text = _letters(f"{title}\n{description}")
    for polite in ("さん", "様"):  # 餃子の王様 keeps it, 見本食堂さん does not
        bare = _letters(name.removesuffix(polite))
        if name.endswith(polite) and bare and text.count(bare) > text.count(_letters(name)):
            name = name.removesuffix(polite).strip()
    if not 2 <= len(name) <= 40 or _NO_NAME.search(name):
        return None
    # 【絶品つけ麺】 can stand above an address too. A name is also in the title or somewhere else in the text.
    return name if labelled or text.count(_letters(name)) > 1 else None


def is_doubtful(name: str) -> bool:
    """架空亭【新店 is broken, and a pop-up shop is soon gone. Both still say that the text is about another shop."""
    return bool(_POP_UP.search(name) or re.search("[【】]", re.sub("【[^【】]*】", "", name)))


def _letters(text: str) -> str:
    return re.sub(r"[\W_]+", "", nfkc(text)).lower()


def _clean(name: str) -> str:
    before, name = None, re.sub(r"^(?:名前|名称|店舗?名)\s*:\s*", "", name)
    while name != before:
        before, name = name, _BRANCH_IN_BRACKETS.sub(r" \1", name.strip(" 「」『』【】《》〈〉\"'"))
        name = _IN_FRONT.sub("", _BEHIND.sub("", name))
        area, _, rest = name.partition("【")  # 新宿【架空亭】, and 新宿 alone is no name
        name = rest if area.strip() in _AREAS else name
    for opening, closing in ("《》", "〈〉", "「」", "『』"):  # 見本ホテル「架空亭」 keeps its last mark
        if name.rfind(opening) > name.rfind(closing):
            name += closing
    return name
