"""Opening hours: checks on OSM opening_hours values and conversion of simple Chinese text."""

from __future__ import annotations

import re
import unicodedata

DAYS = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
_ZH_DAY = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}
_DAY = r"(?:Mo|Tu|We|Th|Fr|Sa|Su|PH)"
_DAYS = rf"{_DAY}(?:-{_DAY})?(?:, ?{_DAY}(?:-{_DAY})?)*"
_SPAN = r"\d{2}:\d{2}-\d{2}:\d{2}"
_RULE = re.compile(rf"(?:{_DAYS} )?(?:{_SPAN}(?:, ?{_SPAN})*|off)")
_SPAN_PARTS = re.compile(r"(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})")


def spans_plausible(value: str) -> bool:
    """False for typing errors such as 11:00-10:00, which would mean 23 hours a day."""
    for h1, m1, h2, m2 in _SPAN_PARTS.findall(value):
        start, end = int(h1) * 60 + int(m1), int(h2) * 60 + int(m2)
        if start >= 24 * 60 or int(m1) > 59 or int(m2) > 59 or end > 30 * 60:
            return False
        if end <= start and end > 6 * 60:
            return False
    return True


def is_valid_rule(value: str) -> bool:
    """Strict check for hours we write ourselves."""
    if value == "24/7":
        return True
    parts = [p.strip() for p in value.split(";")]
    return all(_RULE.fullmatch(p) for p in parts) and spans_plausible(value)


def usable_osm_tag(value: str | None) -> str | None:
    """An OSM opening_hours tag we are willing to publish, or None."""
    if not value or len(value) > 250 or not re.fullmatch(r"[A-Za-z0-9 :;,+/\-\[\]\"()]+", value):
        return None
    value = value.strip()
    if value != "24/7" and not _SPAN_PARTS.search(value):
        return None
    return value if spans_plausible(value) else None


def week_schedule(value: str) -> dict[str, frozenset[str]] | None:
    """Times per day, for comparing two values. None when the value is too complex to compare.

    "PH" is present only when the value mentions public holidays. Rules for single dates are ignored.
    """
    if value == "24/7":
        value = "Mo-Su 00:00-24:00"
    week: dict[str, frozenset[str]] = {day: frozenset() for day in DAYS}
    for rule in (part.strip() for part in value.split(";")):
        if not rule or re.match(r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b", rule):
            continue
        rule = re.sub(r"(\d{2}:\d{2})\s*-\s*(\d{2}:\d{2})", r"\1-\2", rule)
        m = re.fullmatch(rf"(?:({_DAYS}) )?((?:{_SPAN})(?:, ?{_SPAN})*|off|closed)", rule)
        if not m:
            return None
        spans = frozenset(re.findall(_SPAN, m.group(2).replace("-24:00", "-00:00")))
        days: list[str] = []
        for part in re.split(r", ?", m.group(1) or "Mo-Su"):
            first, _, last = part.partition("-")
            if "PH" in (first, last):
                if last:
                    return None
                days.append("PH")
            else:
                days += [DAYS[d] for d in _days(DAYS.index(first), DAYS.index(last or first))]
        week |= dict.fromkeys(days, spans)  # a later rule replaces an earlier one
    return week


def same_hours(a: str, b: str) -> bool:
    """Whether two sources state the same days and times. When it cannot be told, they do not agree."""
    if a == b:
        return True
    x, y = week_schedule(a), week_schedule(b)
    return x is not None and y is not None and all(x[day] == y[day] for day in x.keys() & y.keys())


def _days(first: int, last: int) -> list[int]:
    return [(first + i) % 7 for i in range((last - first) % 7 + 1)]


def _day_text(days: list[int]) -> str:
    """Compact day list in week order: [0,1,2,4] -> Mo-We,Fr."""
    days = sorted(set(days))
    runs: list[list[int]] = []
    for day in days:
        if runs and day == runs[-1][-1] + 1:
            runs[-1].append(day)
        else:
            runs.append([day])
    return ",".join(DAYS[r[0]] if len(r) == 1 else f"{DAYS[r[0]]}-{DAYS[r[-1]]}" for r in runs)


def from_chinese(text: str) -> str | None:
    """Convert e.g. '11:00-15:00、18:00-22:00 (周一至周五)；11:00-21:00 (周六日)'.

    Returns None unless the text states the days for every time and nothing is left over.
    """
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[‐‑‒–—―−～~〜]", "-", text).replace("週", "周").replace("星期", "周")
    if re.fullmatch(r"\s*24小時\s*", text):
        return "24/7"
    rules: list[tuple[list[int], str]] = []
    closed: list[int] = []
    group = re.compile(r"\s*((?:\d{1,2}:\d{2}\s*-\s*\d{1,2}:\d{2}[、,;\s]*)+)\(([^)]*)\)[、;,\s]*")
    pos = 0
    while pos < len(text):
        m = group.match(text, pos)
        if not m:
            return None
        pos = m.end()
        spans = ",".join(f"{int(a):02d}:{b}-{int(c):02d}:{d}" for a, b, c, d in _SPAN_PARTS.findall(m.group(1)))
        label = m.group(2).strip()
        if label.endswith("公休"):
            closed = _day_list(label.removesuffix("公休")) or []
            if not closed or rules or pos < len(text):
                return None
            rules.append(([d for d in range(7) if d not in closed], spans))
        else:
            days = _day_list(label)
            if not days:
                return None
            rules.append((days, spans))
    if not rules:
        return None
    seen = [d for days, _ in rules for d in days]
    if len(seen) != len(set(seen)):
        return None
    out = [f"{_day_text(days)} {spans}" for days, spans in rules]
    if closed:
        out.append(f"{_day_text(closed)} off")
    value = "; ".join(out)
    return value if is_valid_rule(value) else None


def _day_list(label: str) -> list[int] | None:
    label = label.strip()
    m = re.fullmatch(r"周([一二三四五六日天])[至到-]周?([一二三四五六日天])", label)
    if m:
        return _days(_ZH_DAY[m.group(1)], _ZH_DAY[m.group(2)])
    m = re.fullmatch(r"周([一二三四五六日天](?:[、,]?周?[一二三四五六日天])*)", label)
    if m:
        return [_ZH_DAY[c] for c in m.group(1) if c in _ZH_DAY]
    return None
