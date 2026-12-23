"""Ranking: how many creators recommend a place, how recent, how fresh the data. Not food quality."""

from __future__ import annotations

from datetime import datetime

CREATORS_SATURATE_AT = 4
RECENCY_ZERO_DAYS = 730  # a post this old adds nothing
FRESH_FULL_DAYS = 30
FRESH_ZERO_DAYS = 365
RECENT_DAYS = 180


def _age_days(iso: str, now: datetime) -> int:
    return max(0, (now.date() - datetime.fromisoformat(iso[:10]).date()).days)


def rank(
    creators: set[str], platforms: set[str], published: list[str | None], verified_at: str, now: datetime
) -> tuple[float, list[dict]]:
    creator_signal = min(len(creators), CREATORS_SATURATE_AT) / CREATORS_SATURATE_AT
    ages = [_age_days(p, now) for p in published if p]
    recency = max(0.0, 1 - min(ages) / RECENCY_ZERO_DAYS) if ages else 0.0
    checked = _age_days(verified_at, now)
    freshness = min(1.0, max(0.0, 1 - (checked - FRESH_FULL_DAYS) / (FRESH_ZERO_DAYS - FRESH_FULL_DAYS)))
    reasons: list[dict] = []
    if len(creators) > 1:
        reasons.append({"code": "creators", "value": len(creators)})
    else:
        reasons.append({"code": "single_source", "value": 1})
    if len(platforms) > 1:
        reasons.append({"code": "platforms", "value": len(platforms)})
    if ages and min(ages) <= RECENT_DAYS:
        reasons.append({"code": "recent", "value": min(ages)})
    reasons.append({"code": "verified", "value": None})
    return round(0.6 * creator_signal + 0.2 * recency + 0.2 * freshness, 4), reasons
