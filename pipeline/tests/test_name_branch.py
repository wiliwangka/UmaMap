"""A branch that a source writes only inside the restaurant's name: 架空亭 仮町店 without branch_ja.

仮町, 西仮町 and 夢町 are invented station names.
"""

import httpx
import pytest
from conftest import LAT, LNG, M, candidate, fake_poi, post
from test_adapters import gather, inputs
from test_findings import plain, published, queue, run
from test_findings2 import approve
from test_review import FIELDS

from umamap import db as database
from umamap import resolve
from umamap.adapters import Result
from umamap.adapters.blog import BlogAdapter
from umamap.models import Candidate, SourcePost
from umamap.normalize import NameMatcher, branches_agree
from umamap.store import candidate_key

PLACES = {"仮町", "西仮町", "夢町"}
ONE, OTHER = "架空亭 仮町店", "架空亭 夢町店"


@pytest.fixture(autouse=True)
def invented_stations(monkeypatch):
    class WithPlaces(NameMatcher):
        def __init__(self, places):
            super().__init__(places | PLACES)

    monkeypatch.setattr(resolve, "NameMatcher", WithPlaces)


class Given:
    """A source that writes names as it likes. Our own files must put the branch in branchJa (test_reels.py)."""

    name = "fixture"

    def __init__(self, posts):
        self.posts = posts

    def collect(self, ctx):
        return Result(posts=[SourcePost.model_validate(p) for p in self.posts], complete=True)


def go(world, *posts):
    run(world.cfg, world.http, only=[Given(posts)])
    return published(world)


def reasons(world):
    return sorted(queue(world).values())


# ---------------------------------------------------------------- the publishing gate


@pytest.mark.parametrize("name", [ONE, "架空亭仮町店", "架空亭　仮町店", "架空亭（仮町店）", "架空亭 仮町駅店"])
def test_osm_place_tagged_with_another_branch_is_not_used(world, name):
    world.osm([fake_poi(1, "架空亭", 40, branch="夢町店", opening_hours="Mo-Su 11:00-22:00")])
    assert go(world, post(1, [plain(nameJa=name)])) == {}
    assert reasons(world) == [["no_osm_match"]]


@pytest.mark.parametrize("name", [ONE, "架空亭仮町店"])
def test_osm_place_named_after_another_branch_is_queued(world, name):
    world.osm([fake_poi(1, OTHER, 40, opening_hours="Mo-Su 11:00-22:00")])
    assert go(world, post(1, [plain(nameJa=name)])) == {}
    assert reasons(world) == [["osm_branch_differs"]]


@pytest.mark.parametrize("poi", [{"name": ONE}, {"name": "架空亭", "branch": "仮町"}, {"name": "架空亭"}])
def test_same_or_unnamed_osm_branch_still_publishes(world, poi):
    world.osm([fake_poi(1, metres_north=40, **poi) if "branch" in poi else fake_poi(1, poi["name"], 40)])
    (branch,) = go(world, post(1, [plain(nameJa=ONE)])).values()
    assert branch["nameJa"] == ONE


def test_a_branch_from_the_name_does_not_widen_the_osm_match(world):
    """架空亭 南口店 did not match a plain 架空亭 before, and still waits for a person."""
    world.osm([fake_poi(1, "架空亭", 40)])
    assert go(world, post(1, [plain(nameJa="架空亭 南口店")])) == {}
    assert reasons(world) == [["no_osm_match"]]


# ---------------------------------------------------------------- grouping


def test_two_branches_at_one_address_are_not_merged(world):
    assert go(world, post(1, [plain(nameJa=ONE)]), post(2, [plain(nameJa=OTHER)])) == {}
    assert len(queue(world)) == 2
    assert all("branch_name_conflict" in r for r in reasons(world))


def test_two_branches_within_80_m_are_not_merged(world):
    world.places["4-5-6"] = (LAT + 50 * M, LNG)
    world.osm([fake_poi(1, "架空亭", 0, branch="仮町店"), fake_poi(2, "架空亭", 50, branch="夢町店")])
    found = go(world, post(1, [plain(nameJa=ONE)]), post(2, [plain(nameJa=OTHER, numbers="4-5-6")]))
    assert sorted((b["nameJa"], len(b["mentions"])) for b in found.values()) == sorted([(ONE, 1), (OTHER, 1)])


@pytest.mark.parametrize("name", [ONE, "架空亭仮町店"])
@pytest.mark.parametrize("explicit_has_address", [True, False])
def test_same_branch_in_the_name_and_in_branch_ja_joins(world, name, explicit_has_address):
    explicit, named = plain(branchJa="仮町店"), plain(nameJa=name)
    del (named if explicit_has_address else explicit)["address"]
    (branch,) = go(world, post(1, [explicit]), post(2, [named])).values()
    assert len(branch["mentions"]) == 2 and queue(world) == {}


def test_another_branch_without_address_is_not_added_to_an_only_branch(world):
    known = candidate(singleBranch=True, branchJa="仮町店")
    (branch,) = go(world, post(1, [known]), post(2, [plain(nameJa=OTHER, numbers=None)])).values()
    assert len(branch["mentions"]) == 1
    assert reasons(world) == [["branch_unspecified"]]


def test_explicit_branch_wins_over_the_name(world):
    world.osm([fake_poi(1, "架空亭", 40, branch="仮町店")])
    (branch,) = go(world, post(1, [plain(nameJa=OTHER, branchJa="仮町店")])).values()
    assert branch["branchJa"] == "仮町店"


# ---------------------------------------------------------------- approvals


@pytest.mark.parametrize("approved", [{"nameJa": "架空亭", "branchJa": ""}, {"nameJa": ONE, "branchJa": ""}])
def test_another_branch_does_not_join_an_approved_place(world, approved):
    video = post(3, [plain(nameJa=ONE, numbers=None)])
    go(world, video)
    approve(world, "mention:", **FIELDS | approved)
    found = go(world, post(1, [plain(nameJa=OTHER)]), video)
    assert [[m["postId"] for m in b["mentions"]] for b in found.values()] == [["fixture-post-3"]]
    assert any("branch_name_conflict" in r for r in reasons(world))


def test_the_branch_in_an_approved_name_counts(world):
    video = post(3, [plain(numbers=None)])
    go(world, video)
    approve(world, "mention:", **FIELDS | {"nameJa": ONE})
    # Similar name and the same address, but the person said 仮町店.
    found = go(world, post(1, [plain(nameJa=OTHER, numbers="1-2-3 見本ビル")]), video)
    assert all(len(b["mentions"]) == 1 for b in found.values())


# ---------------------------------------------------------------- unclear names go to review


@pytest.mark.parametrize(
    "extra",
    [
        {"nameJa": ONE, "aliases": [OTHER]},  # the names disagree
        {"nameJa": "架空亭南口店"},  # a branch, but where does the name end?
    ],
)
def test_unclear_branch_is_queued(world, extra):
    world.osm([fake_poi(1, extra["nameJa"], 10)])
    assert go(world, post(1, [plain(**extra)])) == {}
    assert reasons(world) == [["branch_unspecified"]]


def test_unclear_branches_are_never_merged(world):
    go(world, post(1, [plain(nameJa="架空亭架空南口店")]), post(2, [plain(nameJa="架空亭架空東口店")]))
    assert len(queue(world)) == 2


# ---------------------------------------------------------------- reading the name

UNCLEAR = object()


@pytest.mark.parametrize(
    ("names", "expected"),
    [
        (["架空亭 仮町店"], "仮町店"),
        (["架空亭　仮町店"], "仮町店"),
        (["架空亭 南口店"], "南口店"),
        (["架空亭仮町店"], "仮町店"),
        (["架空亭仮町駅店"], "仮町駅店"),
        (["架空亭・仮町店"], "仮町店"),
        (["架空亭【仮町店】"], "仮町店"),
        (["架空亭 仮町店（2F）"], "仮町店"),
        (["架空亭 仮町店 拉麵"], "仮町店"),
        (["架空亭 澀谷店"], "渋谷店"),
        (["架空亭西仮町店"], "西仮町店"),
        (["架空亭東仮町店"], "東仮町店"),  # 東仮町 is unknown, but it is not 仮町
        (["麺屋 架空仮町店"], "仮町店"),  # the last word holds the name too
        (["架空亭 本店"], "本店"),
        (["架空亭本店"], "本店"),
        (["架空亭 総本店"], "総本店"),
        (["架空亭仮町本店"], "仮町本店"),
        (["架空亭別館"], "別館"),
        (["架空亭 仮町店", "架空亭仮町店"], "仮町店"),
        (["架空亭", "架空亭 仮町店"], "仮町店"),
        (["架空亭 南口店", "架空亭南口店"], "南口店"),
        # No branch.
        (["架空亭"], None),
        (["仮町店"], None),
        (["本店"], None),
        (["架空 店"], None),
        (["星乃珈琲店"], None),
        (["架空 珈琲店"], None),
        (["架空商店"], None),
        (["仮町商店"], None),
        (["架空 飯店"], None),
        (["架空飯店"], None),
        (["架空そば店"], None),
        (["架空 ラーメン店"], None),
        (["架空の店"], None),
        (["架空日本館"], None),
        # A branch that cannot be read with confidence.
        (["架空亭南口店"], UNCLEAR),
        (["架空亭 仮町店", "架空亭 夢町店"], UNCLEAR),
    ],
)
def test_which_names_hold_a_branch(names, expected):
    branch, clear = NameMatcher(PLACES).own_branch(names)
    assert clear is (expected is not UNCLEAR)
    if clear:
        assert (branch is None) if expected is None else branches_agree(branch, expected)


def test_head_shop_and_other_branches_differ():
    own = NameMatcher(PLACES).own_branch
    head, _ = own(["架空亭本店"])
    assert branches_agree(head, "本店") is True
    assert branches_agree(head, "総本店") is False
    assert branches_agree(head, own([ONE])[0]) is False
    assert branches_agree(head, None) is None


# ---------------------------------------------------------------- what must not change


def test_ids_and_fingerprints_do_not_change(world):
    go(world, post(1, [plain(nameJa=ONE), plain(nameJa="架空亭別館", numbers="7-7-7")]))
    db = database.connect(world.cfg)
    mentions = [tuple(r) for r in db.execute("SELECT id, candidate_key FROM mentions ORDER BY id")]
    branches = [r[0] for r in db.execute("SELECT id FROM branches ORDER BY id")]
    db.close()
    assert (mentions, branches) == RECORDED
    assert candidate_key(Candidate(name_ja=ONE)) != candidate_key(Candidate(name_ja=ONE, branch_ja="仮町店"))


# Recorded with the code from before branches were read from names.
RECORDED = (
    [("fixture-post-1-9c6b5b43e93c", "9c6b5b43e93c"), ("fixture-post-1-df91266bac6b", "df91266bac6b")],
    ["b-63f23786b249", "b-818ddedb5429"],
)


# ---------------------------------------------------------------- from blog text


@pytest.mark.parametrize(
    ("poi", "expected"),
    [
        (fake_poi(1, "架空亭", 40, branch="夢町店"), [["no_osm_match"]]),
        (fake_poi(1, OTHER, 40), [["osm_branch_differs"]]),
        (fake_poi(1, "架空亭", 40, branch="仮町店"), []),
    ],
)
def test_blog_text_to_dataset(world, poi, expected):
    text = ["架空拉麵推薦", "1. 架空亭　仮町店", "地址:東京都架空区見本町1-2-3", "營業時間:11:00-22:00"]
    page = "".join(f"<p>{t}</p>" for t in text)
    world.routes["blog.example"] = lambda r: (
        httpx.Response(404) if r.url.path == "/robots.txt" else httpx.Response(200, html=page)
    )
    creator = {"id": "fixture-blogger", "name": "Blogger"}
    inputs(world, "blogs.json", {"blogs": [{"url": "https://blog.example/1", "creator": creator}]})
    world.osm([poi])
    (article,) = gather(world, BlogAdapter())[1].posts
    go(world, post(1, [c.model_dump(by_alias=True) for c in article.candidates]))  # the same words under a reel
    assert reasons(world) == expected
    assert len(published(world)) == (0 if expected else 1)
