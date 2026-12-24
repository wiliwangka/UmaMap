"""Geocoding with the Geospatial Information Authority of Japan (GSI) address search."""

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from .http import FetchError, Http, SourceBlocked
from .normalize import Address, parse_address

URL = "https://msearch.gsi.go.jp/address-search/AddressSearch"


@dataclass(frozen=True)
class GsiResult:
    # building: every number asked for is in the answer. block: fewer numbers.
    # mismatch: another place. none: no answer. unavailable: the service was not reached.
    level: str
    title: str | None = None
    lat: float | None = None
    lng: float | None = None
    retrieved_at: str | None = None


class Gsi:
    def __init__(self, cache_path: Path, http: Http | None, now_iso):
        self.cache_path = cache_path
        self.http = http  # None means offline: cache only
        self.now_iso = now_iso
        self.cache: dict = {}
        self.error: str | None = None  # the last failure, also when later addresses were answered
        self.failures = 0  # in a row
        if cache_path.exists():
            self.cache = json.loads(cache_path.read_text(encoding="utf-8"))

    def locate(self, address: Address) -> GsiResult:
        entry = self.cache.get(address.query)
        if entry is None:
            entry = self._fetch(address.query)
            if entry is None:
                return GsiResult("unavailable")
        return judge(address, entry["results"], entry["retrievedAt"])

    def _fetch(self, query: str) -> dict | None:
        if self.http is None or self.failures >= 3:
            return None
        try:
            response = self.http.get(URL, params={"q": query})
            if response.status_code != 200:
                raise FetchError(f"status {response.status_code}")
            results = [
                {
                    "title": str(f["properties"]["title"]),
                    "lat": float(f["geometry"]["coordinates"][1]),
                    "lng": float(f["geometry"]["coordinates"][0]),
                }
                for f in response.json()[:20]
            ]
        except (SourceBlocked, FetchError, ValueError, KeyError, TypeError, IndexError) as exc:
            # Do not cache failures. One address may be the problem, but after three in a row it is the service.
            self.error = str(exc) or type(exc).__name__
            self.failures = 3 if isinstance(exc, SourceBlocked) else self.failures + 1
            return None
        self.failures = 0
        entry = {"retrievedAt": self.now_iso(), "results": results}
        self.cache[query] = entry
        self._save()
        return entry

    def _save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.cache_path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(json.dumps(self.cache, ensure_ascii=False, indent=0))
            f.flush()
            os.fsync(f.fileno())  # thousands of times on a drive that can be unplugged
        os.replace(tmp, self.cache_path)


def judge(asked: Address, results: list[dict], retrieved_at: str) -> GsiResult:
    """Compare the returned address with the one asked for. GSI often answers with a wider area."""
    if not results:
        return GsiResult("none", retrieved_at=retrieved_at)
    best = GsiResult("mismatch", results[0]["title"], results[0]["lat"], results[0]["lng"], retrieved_at)
    for r in results:
        title = r["title"]
        got = parse_address(title)
        if not got or not got.same_town(asked):
            continue
        found = GsiResult("block", title, r["lat"], r["lng"], retrieved_at)
        if got.numbers == asked.numbers and _names_a_building(title, got.numbers):
            return GsiResult("building", title, r["lat"], r["lng"], retrieved_at)
        if got.numbers == asked.numbers[: len(got.numbers)] and best.level == "mismatch":
            best = found
    return best


def _names_a_building(title: str, numbers: tuple[int, ...]) -> bool:
    if re.search(r"号\s*$", title):
        return True
    # Towns without chome use lot numbers such as 1番地19, where two numbers name the building.
    return "丁目" not in title and len(numbers) >= 2
