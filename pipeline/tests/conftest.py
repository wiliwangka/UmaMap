"""Synthetic world for tests. No network: every HTTP client here uses a mock transport."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest

from umamap.config import PIPELINE_DIR, Config
from umamap.http import Http

LAT, LNG = 35.7000, 139.7000
M = 1 / 111_195  # degrees of latitude per metre


def fake_poi(osm_id, name, metres_north=0.0, **tags):
    tags = {k.replace("__", ":"): v for k, v in tags.items()}
    return {"type": "node", "id": osm_id, "lat": LAT + metres_north * M, "lon": LNG,
            "tags": {"name": name, "amenity": "restaurant", **tags}}  # fmt: skip


def candidate(name="架空亭", numbers="1-2-3", **extra):
    out = {"nameJa": name, "category": "ramen", "restaurantSlug": "fixture-kakutei"}
    if numbers:
        out["address"] = f"東京都架空区見本町{numbers}"
    return {k: v for k, v in (out | extra).items() if v is not None}


REELS = {
    "tiktok": "https://www.tiktok.com/@fixture{0}/video/{0}", "youtube": "https://www.youtube.com/shorts/fixture-v{:02d}",
    "instagram": "https://www.instagram.com/reel/fixture-{}/", "facebook": "https://www.facebook.com/reel/{}",
}  # fmt: skip


def post(n, candidates, platform="tiktok", **extra):
    """A reel, unless the platform has none. TikTok ids this small hold no usable date."""
    return {
        "platform": platform, "id": f"fixture-post-{n}",
        "url": REELS.get(platform, "https://example.com/{}").format(n),
        "creator": {"id": f"fixture-creator-{n}", "name": f"Creator {n}"},
        "checkedAt": "2026-12-01T00:00:00Z", "candidates": candidates,
    } | extra  # fmt: skip


def title_for(query: str) -> str:
    """What GSI would answer for 東京都架空区見本町1-2-3."""
    town, numbers = query.split("見本町")
    units = zip(numbers.split("-"), ("丁目", "番", "号"), strict=False)
    return f"{town}見本町" + "".join(n + unit for n, unit in units)


class World:
    def __init__(self, root: Path):
        self.root = root
        self.cfg = Config(
            project_dir=root, pipeline_dir=root / "pipeline", env={},
            now=lambda: datetime(2026, 12, 22, 12, 0, tzinfo=UTC), allow_fixtures=True,
        )  # fmt: skip
        self.cfg.seeds_dir.mkdir(parents=True)
        self.cfg.migrations_dir.symlink_to(PIPELINE_DIR / "migrations")
        self.requests: list[httpx.Request] = []
        self.places = {"1-2-3": (LAT, LNG)}
        self.routes = {}  # host -> handler
        self.resolver = lambda host: [host if host[0].isdigit() else "93.184.215.14"]
        self.osm([fake_poi(1, "架空亭")])

    def osm(self, elements):
        # A distant place on each side keeps the test area inside the covered bounds.
        edges = [fake_poi(900, "端北", 5000), fake_poi(901, "端南", -5000)]
        edges[0]["lon"], edges[1]["lon"] = LNG + 0.05, LNG - 0.05
        station = {"type": "node", "id": 77, "lat": LAT, "lon": LNG, "tags": {"name": "見本", "railway": "station"}}
        self.cfg.osm_dir.mkdir(parents=True, exist_ok=True)
        stamp = {"timestamp_osm_base": "2026-12-20T00:00:00Z"}
        for name, items in (("food", elements + edges), ("stations", [station])):
            (self.cfg.osm_dir / f"{name}.json").write_text(json.dumps({"osm3s": stamp, "elements": items}))

    def seed(self, *posts, name="fixture-seeds"):
        body = {"collection": name, "posts": list(posts)}
        (self.cfg.seeds_dir / f"{name}.json").write_text(json.dumps(body, ensure_ascii=False))

    def _handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        host = request.url.host
        if host in self.routes and (answer := self.routes[host](request)) is not None:
            return answer
        if host == "msearch.gsi.go.jp":
            query = request.url.params["q"]
            where = self.places.get(query.split("見本町")[-1])
            if not where:
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=[{
                "geometry": {"coordinates": [where[1], where[0]]}, "properties": {"title": title_for(query)},
            }])  # fmt: skip
        raise AssertionError(f"unexpected request to {host}")

    @property
    def http(self) -> Http:
        return Http(0, 2, httpx.MockTransport(self._handle), sleep=lambda s: None, resolver=self.resolver)

    @property
    def http_once(self) -> Http:
        return Http(0, 0, httpx.MockTransport(self._handle), sleep=lambda s: None, resolver=self.resolver)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """A test that forgets the mock transport fails instead of reaching the internet."""

    def refuse(*args, **kwargs):
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", refuse)
