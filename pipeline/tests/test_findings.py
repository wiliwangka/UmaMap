"""Regression tests for the review findings on resolution, decisions and hours (findings 1-8 and 14)."""

import json
import re
from datetime import UTC, datetime

import pytest
from conftest import LAT, LNG, M, candidate, fake_poi, post
from test_adapters import oembed
from test_resolve import go
from test_review import FIELDS, SEEDS, Page

from umamap import db as database
from umamap.adapters.files import SeedsAdapter, UserSubmissionsAdapter
from umamap.export import export
from umamap.normalize import branches_agree
from umamap.run import run as run_pipeline

BOTH = [SeedsAdapter(), UserSubmissionsAdapter()]


def run(cfg, http, only):
    """Always replace the dataset, so no test reads a stale one after a refused export."""
    out = run_pipeline(cfg, http, force=True, only=only)
    assert out["status"] != "failed", out
    return out


def plain(**extra):
    """A candidate without a slug, as an automatic extractor would give it."""
    return candidate(**({"restaurantSlug": None} | extra))


def submit(world, n=1, **fields):
    folder = world.cfg.submissions_dir
    folder.mkdir(parents=True, exist_ok=True)
    body = {
        "id": f"fixture-{n}", "receivedAt": "2026-12-20T00:00:00Z", "url": f"https://www.tiktok.com/@visitor/video/90{n}",
        "restaurant": plain(**fields),
    }  # fmt: skip
    (folder / f"{n}.json").write_text(json.dumps(body, ensure_ascii=False))


def published(world):
    return {b["id"]: b for b in json.loads(world.cfg.dataset_path.read_text())["branches"]}


def queue(world):
    db = database.connect(world.cfg)
    rows = {r["item_key"]: r["reason"].split(",") for r in db.execute("SELECT * FROM review_queue WHERE status='open'")}
    db.close()
    return rows


@pytest.fixture
def opened(world):
    """Opens review pages and closes them after the test."""
    pages = []

    def start():
        pages.append(Page(world))
        return pages[-1]

    yield start
    for p in pages:
        p.server.shutdown()
        p.server.server_close()


# ---------------------------------------------------------------- 1


SUBMITTED = {
    "website": "https://visitor.example/shop", "reservationUrl": "https://visitor.example/book",
    "price": {"minJpy": 1}, "dishes": [{"nameJa": "偽の料理"}], "aliases": ["別の名"], "lastOrder": "23:00",
}  # fmt: skip


def test_1_submission_adds_nothing_to_a_published_branch(world):
    world.seed(post(1, [candidate()]))
    run(world.cfg, world.http, only=BOTH)
    before = published(world)
    submit(world, **SUBMITTED)
    run(world.cfg, world.http, only=BOTH)
    assert published(world) == before
    assert [r for r in queue(world).values() if "user_submission_only" in r]


def test_1_submitted_address_is_not_gate_evidence(world):
    world.seed(post(1, [candidate(numbers="8-8-8", branchJa="本店")]))  # GSI does not know this address
    submit(world, branchJa="本店")
    run(world.cfg, world.http, only=BOTH)
    assert published(world) == {}


def test_1_submitted_alias_is_not_gate_evidence(world):
    world.seed(post(1, [plain(name="真の名")]))  # no such place in OSM
    submit(world, name="真の名", aliases=["架空亭"])
    run(world.cfg, world.http, only=BOTH)
    assert published(world) == {}


def test_1_review_page_shows_every_submitted_field_and_approval_applies_them(world, opened):
    world.seed(post(1, [candidate()]))
    submit(world, **SUBMITTED)
    run(world.cfg, world.http, only=BOTH)
    page = opened()
    _, text = page.request("GET", "/")
    for shown in ("https://visitor.example/shop", "https://visitor.example/book", "偽の料理", "別の名", "23:00"):
        assert shown in text
    response, _ = page.decide({"action": "approve", "checked": "yes", "attachTo": "fixture-kakutei"})
    assert response.status == 200
    run(world.cfg, world.http, only=BOTH)
    branch = published(world)["fixture-kakutei"]
    assert branch["website"] == "https://visitor.example/shop" and len(branch["mentions"]) == 2
    # A changed submission is a new one: what was approved no longer covers it.
    submit(world, **SUBMITTED | {"website": "https://evil.example/"})
    run(world.cfg, world.http, only=BOTH)
    assert published(world)["fixture-kakutei"]["website"] is None
    assert any("changed_since_review" in r for r in queue(world).values())


# ---------------------------------------------------------------- 2


def test_2_stale_form_is_refused(world, opened):
    world.osm([])
    world.seed(post(1, [candidate()]))
    run(world.cfg, world.http, only=SEEDS)
    page = opened()
    version = page.version()
    world.seed(post(1, [candidate(website="https://changed.example/")]))
    run(world.cfg, world.http, only=SEEDS)
    response, text = page.decide(FIELDS, version=version)
    assert response.status == 409 and "changed" in text
    assert page.decisions() == []
    assert page.decide(FIELDS)[0].status == 200


# ---------------------------------------------------------------- 3


def test_3_osm_confirmation_holds_only_for_that_place(world, opened):
    clash = {"addr__housenumber": "9-9-9"}  # makes the match need a person
    world.osm([fake_poi(1, "架空亭", opening_hours="Mo-Su 10:00-20:00", website="https://one.example/", **clash)])
    world.seed(post(1, [candidate()]))
    run(world.cfg, world.http, only=SEEDS)
    page = opened()
    assert page.decide(FIELDS | {"osmRef": "node/2"})[0].status == 400  # not the place that was shown
    assert page.decide(FIELDS | {"osmRef": "node/1"})[0].status == 200
    run(world.cfg, world.http, only=SEEDS)
    branch = published(world)["fixture-kakutei"]
    assert branch["website"] == "https://one.example/" and branch["verification"]["osmUrl"].endswith("node/1")
    world.osm([fake_poi(2, "架空亭", opening_hours="Mo-Su 01:00-02:00", website="https://two.example/", **clash)])
    run(world.cfg, world.http, only=SEEDS)
    branch = published(world)["fixture-kakutei"]
    assert (branch["website"], branch["openingHours"], branch["verification"]["osmUrl"]) == (None, None, None)


# ---------------------------------------------------------------- 4


def test_4_id_survives_a_second_source(world):
    world.seed(post(5, [plain()]))
    (old,) = go(world)[0]
    # Sorts first, has another spelling and a slug: each used to change the id.
    world.seed(post(1, [candidate(name="カクウ亭", aliases=["架空亭"])]), post(5, [plain()]))
    branches, _ = go(world)
    assert list(branches) == [old] and len(branches[old]["mentions"]) == 2


def test_4_approval_survives_a_second_source_with_another_address(world, opened):
    world.osm([])
    world.places["4-5-6"] = (LAT + 20 * M, LNG)
    world.seed(post(5, [plain(branchJa="本店")]))
    run(world.cfg, world.http, only=SEEDS)
    assert opened().decide(FIELDS)[0].status == 200
    run(world.cfg, world.http, only=SEEDS)
    (old,) = published(world)
    world.seed(post(1, [plain(numbers="4-5-6", branchJa="本店")]), post(5, [plain(branchJa="本店")]))
    run(world.cfg, world.http, only=SEEDS)
    (branch,) = published(world).values()
    assert branch["id"] == old and branch["verification"]["status"] == "human_reviewed"
    # Once no source gives the approved address any more, a person must look again.
    world.seed(post(1, [plain(numbers="4-5-6", branchJa="本店")]))
    run(world.cfg, world.http, only=SEEDS)
    assert published(world) == {}


def test_4_unslugged_branches_of_one_restaurant_do_not_swap_ids(world):
    world.places["4-5-6"] = (LAT + 600 * M, LNG)
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "架空亭", 600)])
    first, second = post(5, [candidate()]), post(6, [candidate(numbers="4-5-6")])
    world.seed(first, second)
    ids = {b["address"]: i for i, b in go(world)[0].items()}
    assert len(ids) == 2
    # The holder of the bare slug leaves, then a branch in a new place arrives in front of the other.
    world.seed(second)
    assert {b["address"]: i for i, b in go(world)[0].items()}.items() <= ids.items()
    world.places["7-7-7"] = (LAT - 600 * M, LNG)
    world.osm([fake_poi(1, "架空亭"), fake_poi(2, "架空亭", 600), fake_poi(3, "架空亭", -600)])
    world.seed(post(1, [candidate(numbers="7-7-7")]), second)
    now = {b["address"]: i for i, b in go(world)[0].items()}
    assert now["東京都架空区見本町4-5-6"] == ids["東京都架空区見本町4-5-6"]
    assert now["東京都架空区見本町7-7-7"] not in ids.values()


@pytest.mark.parametrize("decided", [True, False])
def test_4_reviewed_mention_attaches_where_the_person_said(world, opened, decided):
    world.places["4-5-6"] = (LAT + 600 * M, LNG)
    world.osm([fake_poi(1, "架空亭", branch="本店"), fake_poi(2, "架空亭", 600, branch="別邸")])
    annex = post(2, [candidate(numbers="4-5-6", branchJa="別邸", branchSlug="b")])
    video = post(3, [candidate(numbers=None, branchJa="本店")])
    world.seed(annex, video)  # no 本店 is known yet, so the video waits
    run(world.cfg, world.http, only=SEEDS)
    if decided:
        form = {"action": "approve", "checked": "yes", "attachTo": "fixture-kakutei-b"}
        assert opened().decide(form)[0].status == 200
    world.seed(post(1, [candidate(branchJa="本店", branchSlug="a")]), annex, video)
    run(world.cfg, world.http, only=SEEDS)
    # Without a decision, automatic attachment chooses the branch named 本店.
    home = {i for i, b in published(world).items() if any(m["postId"] == "fixture-post-3" for m in b["mentions"])}
    assert home == {"fixture-kakutei-b" if decided else "fixture-kakutei-a"}
    assert queue(world) == {}


def test_4_located_mention_keeps_id_and_approval_when_a_blog_joins(world, opened):
    world.osm([])
    video = post(3, [plain(numbers=None, branchJa="見本店")])
    world.seed(video)
    run(world.cfg, world.http, only=SEEDS)
    assert opened().decide(FIELDS | {"branchJa": "見本店"})[0].status == 200
    run(world.cfg, world.http, only=SEEDS)
    (old,) = published(world)
    world.seed(post(1, [plain(branchJa="見本店")]), video)
    run(world.cfg, world.http, only=SEEDS)
    (branch,) = published(world).values()
    assert branch["id"] == old and len(branch["mentions"]) == 2
    assert branch["verification"]["status"] == "human_reviewed"


# ---------------------------------------------------------------- 5


@pytest.mark.parametrize("slug", [None, "fixture-kakutei"])
def test_5_unreadable_addresses_do_not_share_an_identity(world, opened, slug):
    def seed(address):
        world.seed(post(1, [plain(numbers=None, address=address, restaurantSlug=slug)]))
        run(world.cfg, world.http, only=SEEDS)

    seed("地下鉄の出口の前")
    assert opened().decide(FIELDS)[0].status == 200
    seed("地下鉄の出口の前")
    (old,) = published(world)
    seed("公園の裏")
    assert published(world) == {}
    ((key, reasons),) = queue(world).items()
    if slug:  # the slug keeps its id, but the approval does not cover the new address
        assert key == f"branch:{old}" and "changed_since_review" in reasons
    else:
        assert key != f"branch:{old}"


# ---------------------------------------------------------------- 6


def test_6_branch_names_that_only_contain_each_other_do_not_agree():
    assert branches_agree("新宿店", "新宿南口店") is False
    assert branches_agree("新宿店", "西新宿店") is False
    assert branches_agree("新宿店", "新宿") is True


def test_6_disagreeing_branches_at_one_address_are_queued_apart(world):
    world.seed(post(1, [plain(branchJa="新宿店")]), post(2, [plain(branchJa="新宿南口店")]))
    branches, waiting = go(world)
    assert branches == {} and len(waiting) == 2
    assert all("branch_name_conflict" in r for r in waiting.values())


def test_6_exact_branch_beats_a_nearer_containing_one(world):
    world.osm([fake_poi(1, "架空亭", 5, branch="新宿南口店"), fake_poi(2, "架空亭", 100, branch="新宿店")])
    world.seed(post(1, [candidate(branchJa="新宿店")]))
    branches, _ = go(world)
    assert branches["fixture-kakutei"]["verification"]["osmUrl"].endswith("node/2")


def test_6_containing_branch_does_not_settle_rivals(world):
    world.osm([fake_poi(1, "架空亭", 60, branch="新宿南口店"), fake_poi(2, "架空亭", -60)])
    world.seed(post(1, [candidate(branchJa="新宿店")]))
    branches, waiting = go(world)
    assert branches == {} and "osm_ambiguous" in waiting["branch:fixture-kakutei"]


# ---------------------------------------------------------------- 7


def test_7_export_alone_hides_expired_youtube_metadata(world):
    video = {"platform": "youtube", "title": "Old title",
             "checkedAt": "2026-12-22T00:00:00Z"}  # fmt: skip
    world.seed(post(1, [candidate()], title="TikTok title"), post(2, [candidate()], **video))
    world.routes["www.youtube.com"] = oembed("Old title")
    run(world.cfg, world.http, only=SEEDS)
    titles = {p["platform"]: p["title"] for p in json.loads(world.cfg.dataset_path.read_text())["posts"]}
    assert titles == {"tiktok": "TikTok title", "youtube": "Old title"}
    world.cfg.now = lambda: datetime(2027, 1, 22, tzinfo=UTC)
    db = database.connect(world.cfg)
    export(db, world.cfg)
    data = json.loads(world.cfg.dataset_path.read_text())
    assert {p["platform"]: p["title"] for p in data["posts"]} == {"tiktok": "TikTok title", "youtube": None}
    assert {c["platform"]: c["name"] for c in data["creators"]} == {"tiktok": "Creator 1", "youtube": "YouTube"}


# ---------------------------------------------------------------- 8


@pytest.mark.parametrize(
    ("osm", "blog", "expected"),
    [
        ("Mo-Su 11:00-22:00", "Mo-Su 11:00-22:00", "Mo-Su 11:00-22:00"),
        ("Tu-Su 11:00-14:00, 17:00-24:00", "Tu-Su 11:00-14:00,17:00-00:00; Mo off", "Tu-Su 11:00-14:00, 17:00-24:00"),
        ("Mo-Su 11:00-22:00; PH off", "Mo-Su 11:00-22:00", "Mo-Su 11:00-22:00; PH off"),
        ("Mo-Fr 17:00-24:00; Sa-Su 12:00-23:30", "Mo 17:00-23:30; Tu-Su 11:30-15:00,17:00-23:30", None),
        ("Mo-Su 11:00-22:00", "Mo-Sa 11:00-22:00; Su off", None),
    ],
)  # fmt: skip
def test_8_hours_are_published_only_when_sources_agree(world, osm, blog, expected):
    world.osm([fake_poi(1, "架空亭", opening_hours=osm)])
    world.seed(post(1, [candidate(openingHours=blog)]))
    out = run(world.cfg, world.http, only=SEEDS)
    hours = published(world)["fixture-kakutei"]["openingHours"]
    assert (hours and hours["osm"]) == expected
    if expected is None:
        db = database.connect(world.cfg)
        rows = db.execute("SELECT source, value FROM provenance WHERE field = 'opening_hours_conflict'").fetchall()
        assert {r["source"]: json.loads(r["value"]) for r in rows} == {"osm:node/1": osm, "post:fixture-post-1": blog}
        with open(out["report"]) as f:
            text = f.read()
        assert re.search("hours", text) and osm in text and blog in text


# ---------------------------------------------------------------- 14


def test_14_other_does_not_beat_a_real_category(world):
    world.seed(post(1, [candidate(category="other")]), post(2, [candidate(category="sushi")]))
    branches, _ = go(world)
    assert branches["fixture-kakutei"]["category"] == "sushi"
