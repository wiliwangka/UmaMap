"""The language of a reel, for the label on its card: from what the uploader set for the sound, and from the text."""

from __future__ import annotations

import re
import unicodedata

# Words that Chinese cannot do without and that Japanese does not write.
_ONLY_CHINESE = frozenset("吃很這这嗎吗妳們们还沒麼么讓让说啦嘅喺咗啲哋")
# Small words. With these, a Latin text is in Spanish, French, Italian, German, Portuguese or Indonesian.
_NOT_ENGLISH = frozenset(
    re.findall(
        r"\w+",
        "de la los las el en para con que una un del por le les des du et dans der die das und mit ein il di che per"
        " com em uma do da yang dan ini untuk",
    )
)
_ENGLISH = frozenset(
    re.findall(r"\w+", "the a an of to and is are this that for with you your my i we in at on it best most")
)
_NOISE = re.compile(r"https?://\S+|[#＃@＠][^\s#＃@＠]+")
_KANA, _HANGUL = re.compile(r"[ぁ-んァ-ヺ]"), re.compile(r"[가-힣]")
_HAN, _LATIN = re.compile(r"[一-鿿]"), re.compile(r"[A-Za-zÀ-ɏ]{2,}")
_THAI, _VIET = re.compile(r"[ก-๛]"), re.compile(r"[ăđơưạảấầẩậắằặẹẻẽếềểệỉịọỏốồổộớờởợụủứừửựỳỵỷỹ]", re.IGNORECASE)


def _writes(codec: str, char: str) -> bytes:
    return char.encode(codec, "ignore")


def chinese(text: str, tie: str = "zh") -> str:
    """zh-Hant or zh-Hans. The old national character sets hold only one of the two ways to write a character."""
    kinds = [(bool(_writes("big5", c)), bool(_writes("gb2312", c))) for c in _HAN.findall(text)]
    hant, hans = kinds.count((True, False)), kinds.count((False, True))
    return "zh-Hans" if hans > hant else "zh-Hant" if hant > hans else tie


def _is_chinese(text: str) -> bool:
    """Without kana it can still be Japanese, such as the name of a shop and its town."""
    # Below this code are the kanji that Japanese uses most.
    rare = sum(
        not (code := _writes("shift_jis", c)) or code >= b"\x98\x9f"
        for c in _HAN.findall(re.sub("[珈琲餃炒]", "", text))
    )
    return rare >= 2 or not _ONLY_CHINESE.isdisjoint(text)


def language_of(title: str, description: str = "", spoken: str | None = None) -> str | None:
    """`spoken` is YouTube's defaultAudioLanguage. Hashtags and links do not count: they are often in other languages.

    English is what many accounts have as their setting without speaking it, so there the text has the last word.
    """
    head, body = (_NOISE.sub(" ", unicodedata.normalize("NFKC", s or "")) for s in (title, description))
    code = (spoken or "").split("-")[0].lower()
    if code in ("zh", "yue", "cmn"):
        place = (spoken or "").lower()
        tie = (
            "zh-Hans"
            if re.search("hans|cn|sg", place)
            else "zh-Hant"
            if re.search("hant|hk|tw|mo|yue", place)
            else "zh"
        )
        return chinese(head + body, tie)
    text = _by_text(head, body)
    if code in ("", "zxx", "und", "mul"):
        return text
    return text if code == "en" and text else code


def _by_text(head: str, body: str) -> str | None:
    if len(_KANA.findall(head)) < 2 and len(_HAN.findall(head)) >= 2 and len(_LATIN.findall(head)) < 4:
        # 【竹沢商店】 can be the title of a Japanese video too. Then the kana are in the description.
        kana, han = len(_KANA.findall(head + body)), len(_HAN.findall(head + body))
        if kana > 0.2 * (kana + han):
            return "ja"
    return _by_script(head) or _by_script(body)


def _by_script(text: str) -> str | None:
    kana, hangul, han = (len(p.findall(text)) for p in (_KANA, _HANGUL, _HAN))
    words = _LATIN.findall(text)
    if hangul >= 4 and hangul >= kana:
        return "ko"
    if len(_THAI.findall(text)) >= 4:
        return "th"
    # The name of a restaurant inside an English sentence does not make it Japanese, but a sentence of its own does.
    if kana >= 2 and (kana + han >= 2 * len(words) or kana >= 8):
        return "ja"
    if len(words) >= 4 and len(words) * 3 > kana + han:
        if len(_VIET.findall(text)) >= 4:
            return "vi"
        lower = [w.lower() for w in words]
        other, english = (sum(w in some for w in lower) for some in (_NOT_ENGLISH, _ENGLISH))
        return "en" if other < 2 or english >= other else None
    # One の is common in Taiwan: 必吃の拉麵.
    if han >= 6 and kana < 2 and _is_chinese(text):
        return chinese(text)
    # Only Japan writes 駅 and 沢 this way: neither Chinese character set has them.
    if any(not _writes("big5", c) and not _writes("gb2312", c) and _writes("shift_jis", c) for c in _HAN.findall(text)):
        return "ja"
    return "ja" if kana >= 2 else None
