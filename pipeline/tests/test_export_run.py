import copy
import json

import pytest
from conftest import LAT, LNG, M, candidate, fake_poi, post
from pydantic import ValidationError

from umamap import adapters
from umamap import db as database
from umamap.export import ExportRefused, build, check, export
from umamap.run import Busy, lock, run

SEEDS = [adapters.registry()[0]]


def dataset(world):
    return json.loads(world.cfg.dataset_path.read_text())


def test_running_twice_changes_nothing(world):
    world.seed(post(1, [candidate()]), post(2, [candidate("無い亭", "9-9-9", restaurantSlug="fixture-none")]))
    assert run(world.cfg, world.http, only=SEEDS)["status"] == "ok"
    first, calls = dataset(world), len(world.requests)
    db = database.connect(world.cfg)
    tables = ("posts", "creators", "mentions", "branches", "review_queue", "provenance", "dishes")
    count = lambda: [db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables]  # noqa: E731
    before = count()
    out = run(world.cfg, world.http, only=SEEDS)
    assert out["adapters"][0]["changed"] == 0
    assert dataset(world) | {"generatedAt": 0} == first | {"generatedAt": 0}
    assert count() == before
    assert len(world.requests) == calls  # geocoding is cached
    assert db.execute("SELECT COUNT(*) FROM jobs WHERE status = 'ok'").fetchone()[0] == 2


def test_the_newest_reel_of_a_place_comes_first(world):
    days = {1: "2026-01-05", 2: None, 3: "2026-11-05"}
    world.seed(*(post(n, [candidate()], publishedAt=d and f"{d}T00:00:00Z") for n, d in days.items()))
    run(world.cfg, world.http, only=SEEDS)
    assert [m["postId"][-1] for m in dataset(world)["branches"][0]["mentions"]] == ["3", "1", "2"]


def test_removed_seed_disappears(world):
    world.seed(post(1, [candidate(price={"minJpy": 500})]), post(2, [candidate()]))
    run(world.cfg, world.http, only=SEEDS)
    world.seed(post(2, [candidate()]))
    assert run(world.cfg, world.http, only=SEEDS)["status"] == "ok"
    assert [p["id"] for p in dataset(world)["posts"]] == ["fixture-post-2"]


def test_fixture_ids_are_refused(world):
    world.seed(post(1, [candidate()]))
    world.cfg.allow_fixtures = False
    out = run(world.cfg, world.http, only=SEEDS)
    assert out["status"] == "failed" and "fixture" in out["error"]
    assert not world.cfg.dataset_path.exists()


def test_only_stations_near_a_place_are_exported(world):
    world.seed(post(1, [candidate()]))
    path = world.cfg.osm_dir / "stations.json"
    body = json.loads(path.read_text())
    far = {"type": "node", "id": 78, "lat": LAT - 1, "lon": LNG, "tags": {"name": "遠方", "railway": "station"}}
    path.write_text(json.dumps(body | {"elements": [*body["elements"], far]}))
    run(world.cfg, world.http, only=SEEDS)
    assert [s["nameJa"] for s in dataset(world)["stations"]] == ["見本"]


def test_shrinking_dataset_is_refused_without_force(world):
    for n in range(1, 4):
        world.places[f"{n}-1-1"] = (LAT + n * 300 * M, LNG)
    world.osm([fake_poi(n, f"架空{n}号亭", n * 300) for n in range(1, 4)])
    many = [candidate(f"架空{n}号亭", f"{n}-1-1", restaurantSlug=f"fixture-{n}") for n in range(1, 4)]
    world.seed(post(1, many))
    run(world.cfg, world.http, only=SEEDS)
    assert len(dataset(world)["branches"]) == 3
    world.seed(post(1, many[:1]))
    out = run(world.cfg, world.http, only=SEEDS)
    assert out["status"] == "failed" and "--force" in out["error"]
    assert len(dataset(world)["branches"]) == 3
    assert run(world.cfg, world.http, force=True, only=SEEDS)["status"] == "ok"
    assert len(dataset(world)["branches"]) == 1


def test_invalid_data_is_refused(world):
    world.seed(post(1, [candidate()]))
    run(world.cfg, world.http, only=SEEDS)
    good = dataset(world)
    check(good, allow_fixtures=True)
    broken = copy.deepcopy(good)
    broken["branches"][0]["mentions"] = [{"postId": "missing", "timestampSeconds": None}]
    with pytest.raises(ExportRefused):
        check(broken, allow_fixtures=True)
    broken = copy.deepcopy(good)
    broken["branches"][0]["googleRating"] = 4.5
    with pytest.raises(ValidationError):
        check(broken, allow_fixtures=True)


def test_missing_provenance_is_refused(world):
    world.seed(post(1, [candidate()]))
    run(world.cfg, world.http, only=SEEDS)
    db = database.connect(world.cfg)
    db.execute("DELETE FROM provenance WHERE field = 'address'")
    with pytest.raises(ExportRefused, match="provenance"):
        build(db, world.cfg)


def test_failed_write_keeps_the_old_dataset(world, monkeypatch):
    world.seed(post(1, [candidate()]))
    run(world.cfg, world.http, only=SEEDS)
    old = world.cfg.dataset_path.read_bytes()
    monkeypatch.setattr("umamap.export.os.replace", lambda *a: (_ for _ in ()).throw(OSError("disk full")))
    db = database.connect(world.cfg)
    with pytest.raises(OSError):
        export(db, world.cfg)
    assert world.cfg.dataset_path.read_bytes() == old


def test_lock_and_backups(world):
    world.seed(post(1, [candidate()]))
    with lock(world.cfg), pytest.raises(Busy):
        run(world.cfg, world.http, only=SEEDS)
    db = database.connect(world.cfg)
    base = world.cfg.now()
    from datetime import timedelta

    for i in range(17):
        world.cfg.now = lambda i=i: base + timedelta(minutes=i)
        database.backup(world.cfg, db)
    names = sorted(p.name for p in world.cfg.backups_dir.glob("*.sqlite3"))
    assert len(names) == 14 and names[-1] == "umamap-20261222T121600Z.sqlite3"


def test_ranking_counts_creators_not_posts():
    from umamap.rank import rank

    now = __import__("datetime").datetime(2026, 12, 22)
    one, _ = rank({"a"}, {"blog"}, [None, None, None], "2026-12-20T00:00:00Z", now)
    two, _ = rank({"a", "b"}, {"blog"}, [None, None], "2026-12-20T00:00:00Z", now)
    many, _ = rank(set("abcdefg"), {"blog"}, ["2026-12-22"], "2026-12-20T00:00:00Z", now)
    assert (one, two, many) == (0.35, 0.5, 1.0)
