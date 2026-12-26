import http.client
import json
import re
import threading
from urllib.parse import urlencode

import pytest
from conftest import LAT, LNG, candidate, post

from umamap import adapters
from umamap import db as database
from umamap.export import export
from umamap.review import make_server
from umamap.run import run

SEEDS = [adapters.registry()[0]]
EVIL = '<script>alert("x")</script>'
FIELDS = {"action": "approve", "checked": "yes", "nameJa": "架空亭", "branchJa": "", "category": "ramen",
          "address": "東京都架空区見本町1-2-3", "lat": str(LAT), "lng": str(LNG)}  # fmt: skip


class Page:
    def __init__(self, world):
        self.world = world
        self.server = make_server(world.cfg, 0, "fixture-reviewer")
        self.port = self.server.server_address[1]
        self.token = self.server.review_token
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def request(self, method, path, body=None, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body, {k.replace("_", "-"): v for k, v in headers.items()})
        response = conn.getresponse()
        text = response.read().decode()
        conn.close()
        return response, text

    def version(self):
        """The version of the open item, as the page would send it back."""
        found = re.search('name="version" value="([^"]+)"', self.request("GET", "/")[1])
        return found.group(1) if found else ""

    def decide(self, fields, token=None, version=None, **headers):
        db = self.db()
        item = db.execute("SELECT id FROM review_queue WHERE status = 'open' ORDER BY id").fetchone()
        db.close()
        form = fields | {
            "token": self.token if token is None else token,
            "item": item["id"] if item else 1,
            "version": self.version() if version is None else version,
        }
        headers = {"Origin": f"http://127.0.0.1:{self.port}"} | headers
        headers = {k: v for k, v in headers.items() if v is not None}
        return self.request(
            "POST", "/decide", urlencode(form), Content_Type="application/x-www-form-urlencoded", **headers
        )

    def db(self):
        return database.connect(self.world.cfg)

    def decisions(self):
        db = self.db()
        rows = db.execute("SELECT * FROM verifications").fetchall()
        db.close()
        return rows


@pytest.fixture
def page(world):
    world.osm([])
    world.seed(post(1, [candidate(reviewNote=EVIL)], title=EVIL))
    run(world.cfg, world.http, only=SEEDS)
    p = Page(world)
    yield p
    p.server.shutdown()
    p.server.server_close()


def test_listens_on_loopback_and_escapes(page):
    assert page.server.server_address[0] == "127.0.0.1"
    response, text = page.request("GET", "/")
    assert response.status == 200
    assert EVIL not in text and "&lt;script&gt;" in text
    assert "default-src 'none'" in response.headers["Content-Security-Policy"]
    assert response.headers["X-Frame-Options"] == "DENY"


def test_wrong_host_is_refused(page):
    response, text = page.request("GET", "/", Host="evil.example")
    assert response.status == 403 and page.token not in text


@pytest.mark.parametrize(
    "attack",
    [
        {"token": "wrong"}, {"token": ""}, {"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": None},
        {"Host": "evil.example"},
    ],
)  # fmt: skip
def test_cross_site_decisions_are_refused(page, attack):
    response, _ = page.decide(FIELDS, **attack)
    assert response.status == 403
    assert page.decisions() == []


@pytest.mark.parametrize(
    "bad",
    [{"lat": "nan"}, {"lat": "0"}, {"lat": str(LAT - 1)}, {"lng": "x"}, {"nameJa": " "}, {"category": "pizza"},
     {"checked": ""}, {"attachTo": "x"}, {"action": "delete"}],
)  # fmt: skip
def test_invalid_corrections_are_refused(page, bad):
    response, _ = page.decide(FIELDS | bad)
    assert response.status == 400
    assert page.decisions() == []


def test_a_place_in_yokohama_can_be_approved(page):
    response, _ = page.decide(FIELDS | {"address": "神奈川県横浜市中区見本町1-2-3", "lat": "35.4437", "lng": "139.638"})
    assert response.status == 200
    assert len(page.decisions()) == 1


def test_approval_publishes_as_human_reviewed(page):
    world = page.world
    response, _ = page.decide(FIELDS | {"nameJa": "架空亭 改"})
    assert response.status == 200
    (row,) = page.decisions()
    assert row["reviewer"] == "fixture-reviewer" and row["decided_at"] == "2026-12-22T12:00:00Z"
    db = page.db()
    export(db, world.cfg)
    (branch,) = json.loads(world.cfg.dataset_path.read_text())["branches"]
    assert branch["nameJa"] == "架空亭 改" and branch["verification"]["status"] == "human_reviewed"
    assert branch["verification"]["osmUrl"] is None
    assert run(world.cfg, world.http, only=SEEDS)["export"]["branches"] == 1  # survives the next run
    world.seed(post(1, [candidate(numbers="4-5-6")]))
    run(world.cfg, world.http, only=SEEDS)
    reason = db.execute("SELECT reason FROM review_queue WHERE status = 'open'").fetchone()["reason"]
    assert "changed_since_review" in reason


def test_rejection_is_remembered(page):
    page.decide({"action": "reject"})
    out = run(page.world.cfg, page.world.http, only=SEEDS)
    assert out["resolve"]["rejected"] == 1 and out["resolve"]["queued"] == 0


@pytest.mark.parametrize(("since", "approved", "shown", "source"), [
    ("2026-12-25", "other", "chinese", "post:"),  # a group approval: nobody chose "other"
    ("2026-12-25", "sushi", "sushi", "human:"),
    ("2026-12-22", "other", "other", "human:"),  # chosen on the review page
])  # fmt: skip
def test_the_category_of_an_approved_place(world, monkeypatch, since, approved, shown, source):
    monkeypatch.setattr("umamap.resolve.CATEGORY_CHOSEN_SINCE", since)  # it is 2026-12-22 here
    world.osm([])
    world.seed(post(1, [candidate(category="chinese")]))
    run(world.cfg, world.http, only=SEEDS)
    page = Page(world)
    try:
        assert page.decide(FIELDS | {"category": approved})[0].status < 400
    finally:
        page.server.shutdown()
        page.server.server_close()
    run(world.cfg, world.http, only=SEEDS)
    (branch,) = json.loads(world.cfg.dataset_path.read_text(encoding="utf-8"))["branches"]
    assert branch["category"] == shown
    db = database.connect(world.cfg)
    rows = db.execute("SELECT * FROM provenance WHERE field = 'category'").fetchall()
    db.close()
    assert [r["source"].startswith(source) for r in rows] == [True]
