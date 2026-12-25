"""Turns mentions into branches: dedupe, location check, publishing gate, review queue, provenance.

Everything is recomputed from the stored mentions on each run, so results do not depend on run history.
Human decisions are read from `verifications` and always win.
"""

from __future__ import annotations

import json
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from pathlib import Path

from .db import transaction
from .geo import distance_m
from .gsi import Gsi, GsiResult
from .hours import same_hours, usable_osm_tag
from .models import Candidate
from .normalize import (
    SUB_UNITS,
    Address,
    NameMatcher,
    branch_key,
    branches_agree,
    branches_overlap,
    fold,
    name_key,
    parse_address,
)  # fmt: skip
from .osm import Osm, Poi, web_url
from .store import short_hash

MATCH_RADIUS_M = 150
SAME_PLACE_M = 80
BLOCK_DIFFERS_M = 50  # an OSM place tagged with another block counts as a conflict beyond this
AREA_RADIUS_M = 1300
STATION_RADIUS_M = 2000
# Before this time, places were approved in groups, and nobody chose the "other" that they came with.
CATEGORY_CHOSEN_SINCE = "2026-12-24T23:00:00Z"

REASONS = {
    "no_address": "The source gives no address",
    "address_unreadable": "The address is not a readable address in Tokyo, Kanagawa, Saitama or Chiba",
    "gsi_unavailable": "GSI geocoding was not reachable; will retry",
    "gsi_no_result": "GSI does not know the address",
    "gsi_mismatch": "GSI returned a different place",
    "gsi_block_level": "GSI confirmed only the block, not the building number",
    "outside_osm_extent": "Outside the downloaded OpenStreetMap area",
    "no_osm_match": "No similarly named OpenStreetMap place within 150 m",
    "osm_ambiguous": "Several separate OpenStreetMap places match equally well",
    "osm_branch_differs": "The nearest OpenStreetMap place names another branch",
    "osm_address_conflict": "The matching OpenStreetMap place has a different address",
    "osm_place_shared": "Two branches match the same OpenStreetMap place",
    "shared_address": "Two different restaurants are given the same address",
    "source_address_conflict": "Sources give different addresses for this branch",
    "branch_unspecified": "The branch is not named and could be one of several",
    "branch_name_conflict": "Sources name different branches at the same address",
    "user_submission_only": "Sent in by a visitor; nothing from it is used until a person approves it",
    "changed_since_review": "What a person decided on has changed since",
}


@dataclass
class Mention:
    id: str
    post_id: str
    platform: str
    checked_at: str
    candidate: Candidate
    address: Address | None
    content_hash: str = ""
    gsi: GsiResult | None = None
    attached: bool = False  # a person put it on this branch; it is not evidence for the publishing gate
    branch: str | None = None  # for comparing only: branch_ja, or else the branch inside the names
    branch_clear: bool = True

    @property
    def building(self) -> bool:
        return self.gsi is not None and self.gsi.level == "building"

    @property
    def address_key(self) -> str:
        """Identifies the address, also when it cannot be parsed. Empty only when there is none."""
        if self.address:
            return self.address.key
        return "raw:" + name_key(self.candidate.address) if self.candidate.address else ""


@dataclass
class Match:
    poi: Poi
    distance: float
    similarity: float
    branch_agrees: bool | None
    address_verdict: str


@dataclass
class Cluster:
    mentions: list[Mention]
    id: str = ""
    restaurant_id: str = ""
    reasons: list[str] = field(default_factory=list)
    match: Match | None = None
    near_misses: list[dict] = field(default_factory=list)
    human: dict | None = None
    rejected: bool = False

    @property
    def evidence(self) -> list[Mention]:
        return [m for m in self.mentions if not m.attached] or self.mentions

    @property
    def located(self) -> Mention | None:
        with_address = [m for m in self.evidence if m.address]
        return next((m for m in with_address if m.building), with_address[0] if with_address else None)

    def names(self) -> list[str]:
        return list(dict.fromkeys(n for m in self.evidence for n in m.candidate.names()))

    def first(self, attr: str) -> tuple[object, Mention] | tuple[None, None]:
        found = (None, None)
        for m in sorted(self.mentions, key=lambda m: m.attached):
            value = getattr(m.candidate, attr)
            if value in (None, []):
                continue
            if attr != "category" or value != "other":
                return value, m
            if found[1] is None:  # "other" counts only when nobody knows better
                found = (value, m)
        return found

    @property
    def stated_branch(self) -> str | None:
        """For ids and display. A branch inside the name is already shown there."""
        return self.first("branch_ja")[0]

    @property
    def branch_name(self) -> str | None:
        """For comparing."""
        by_trust = sorted(self.mentions, key=lambda m: m.attached)
        return self.stated_branch or next((m.branch for m in by_trust if m.branch), None)

    @property
    def branch_names(self) -> set[str]:
        return {m.branch for m in self.evidence if m.branch}

    @property
    def branch_clear(self) -> bool:
        return all(m.branch_clear for m in self.evidence)

    @property
    def single_branch(self) -> bool:
        return any(m.candidate.single_branch for m in self.evidence)

    @property
    def address_keys(self) -> set[str]:
        return {m.address_key for m in self.evidence if m.address_key}

    @property
    def shown_address_key(self) -> str:
        """The address a reviewer sees and approves."""
        if self.located:
            return self.located.address_key
        return next((m.address_key for m in self.evidence if m.address_key), "")


@dataclass
class Summary:
    published: int = 0
    queued: int = 0
    rejected: int = 0
    unattached: int = 0
    reasons: dict[str, int] = field(default_factory=dict)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def _listed(m: Mention) -> tuple | None:
    """What our own list says the place is."""
    c = m.candidate
    return (c.restaurant_slug, c.branch_slug, m.address.key) if c.restaurant_slug and m.address else None


class Resolver:
    def __init__(self, db: sqlite3.Connection, osm: Osm, gsi: Gsi, now_iso: str, previous_added: dict[str, str]):
        self.db, self.osm, self.gsi, self.now_iso = db, osm, gsi, now_iso
        self.previous_added = previous_added
        self.names = NameMatcher({s.name_ja.split("〈")[0] for s in osm.stations})
        self.decisions: dict[str, sqlite3.Row] = {
            r["item_key"]: r for r in db.execute("SELECT * FROM verifications ORDER BY id")
        }

    # ------------------------------------------------------------ clustering

    def load_mentions(self) -> list[Mention]:
        rows = self.db.execute(
            """SELECT m.id, m.post_id, m.extracted_json, p.platform, p.checked_at FROM mentions m
               JOIN posts p ON p.id = m.post_id WHERE p.available = 1
               ORDER BY CASE p.platform WHEN 'official' THEN 0 WHEN 'blog' THEN 1 WHEN 'user' THEN 9 ELSE 5 END,
                        p.id, m.id"""
        )
        out = []
        for r in rows:
            c = Candidate.model_validate_json(r["extracted_json"])
            address = parse_address(c.address) if c.address else None
            digest = short_hash(r["extracted_json"])
            m = Mention(r["id"], r["post_id"], r["platform"], r["checked_at"], c, address, digest)
            m.branch, m.branch_clear = (c.branch_ja, True) if c.branch_ja else self.names.own_branch(c.names())
            out.append(m)
        return out

    def closeness(self, mention: Mention, cluster: Cluster) -> int:
        """How a mention belongs to a branch: 3 same address, 2 same branch name, 1 within 80 m, 0 not at all.

        The name must always be similar, and two different branch names never belong together.
        """
        # Our own list says which shop it is, so 矢来町123 is enough, although GSI knows it only roughly.
        # Joined with a name that leaves the branch open, a clear one would go to review too.
        agreement = {branches_agree(mention.branch, name) for name in cluster.branch_names}
        key = _listed(mention)
        alike = mention.branch_clear == cluster.branch_clear and False not in agreement
        if key and alike and key in map(_listed, cluster.evidence):
            return 3
        if not (mention.branch_clear and cluster.branch_clear):
            return 0
        if not self.names.similar(mention.candidate.names(), cluster.names(), mention.branch, cluster.branch_name):
            return 0
        if False in agreement:
            return 0
        near = False
        for other in cluster.evidence:
            if mention.address and other.address:
                if mention.address.key == other.address.key and len(mention.address.numbers) >= 2:
                    return 3
                if mention.building and other.building:
                    a, b = mention.gsi, other.gsi
                    near = near or distance_m(a.lat, a.lng, b.lat, b.lng) <= SAME_PLACE_M
        return 2 if True in agreement else int(near)

    def _homes(self, mention: Mention, clusters: list[Cluster]) -> list[Cluster]:
        """The branches that fit best; more than one means it cannot be decided automatically."""
        scored = [(self.closeness(mention, c), c) for c in clusters]
        best = max((score for score, _ in scored), default=0)
        return [c for score, c in scored if best and score == best]

    def _fits_approval(self, mention: Mention, human: dict, cluster: Cluster) -> bool:
        """Whether a branch is the place a person approved: same address, or within 80 m of the point."""
        branch = mention.branch
        if not cluster.branch_clear or any(branches_agree(branch, name) is False for name in cluster.branch_names):
            return False
        names = [human["nameJa"], *mention.candidate.names()]
        if not self.names.similar(names, cluster.names(), branch, cluster.branch_name):
            return False
        address = parse_address(human["address"])
        return (address is not None and address.key in cluster.address_keys) or any(
            distance_m(human["lat"], human["lng"], m.gsi.lat, m.gsi.lng) <= SAME_PLACE_M
            for m in cluster.evidence
            if m.building
        )

    def group(self, mentions: list[Mention]) -> tuple[list[Cluster], list[Cluster]]:
        """Returns branches and loose mentions (as one-mention clusters with reasons)."""
        clusters: list[Cluster] = []
        loose: list[Cluster] = []
        free: list[Mention] = []
        attach: list[tuple[Mention, str]] = []
        locate: list[tuple[Mention, dict]] = []
        for m in mentions:
            decision = self.decisions.get(f"mention:{m.id}")
            # A submission can be edited by its sender, so its approval covers only the reviewed content.
            stale = decision and m.platform == "user" and decision["source_fingerprint"] != m.content_hash
            if decision and not stale:
                if decision["decision"] == "rejected":
                    continue
                fields = json.loads(decision["fields"])
                if fields.get("attachTo"):
                    attach.append((m, fields["attachTo"]))
                else:
                    locate.append((m, self._human(decision)))
            elif m.platform == "user":
                loose.append(Cluster([m], reasons=["user_submission_only"] + ["changed_since_review"] * bool(stale)))
            elif not m.candidate.address:
                free.append(m)
            else:
                homes = self._homes(m, clusters)
                if len(homes) == 1:
                    homes[0].mentions.append(m)
                else:
                    clusters.append(Cluster([m], reasons=["branch_unspecified"] if homes else []))
        # Decisions of a person come before automatic attachment.
        for m, human in locate:
            approved = human.get("branchJa") or self.names.own_branch([human["nameJa"]])[0]
            m.branch, m.branch_clear = approved or m.branch, True
            homes = [c for c in clusters if self.closeness(m, c) or self._fits_approval(m, human, c)]
            if len(homes) == 1:
                m.attached = m.platform == "user"
                homes[0].mentions.append(m)
                homes[0].human = human
            elif homes:
                loose.append(Cluster([m], reasons=["branch_unspecified"]))
            else:
                clusters.append(Cluster([m], human=human))
        self.identify(clusters)
        by_id = {c.id: c for c in clusters}
        for m, target in attach:
            seen: set[str] = set()
            while target not in by_id and target in self.aliases and target not in seen:
                seen.add(target)
                target = self.aliases[target]
            home = by_id.get(target)
            if home:
                m.attached = True
                home.mentions.append(m)
            else:
                loose.append(Cluster([m], reasons=["changed_since_review"]))
        for m in free:
            similar = [
                c for c in clusters if self.names.similar(m.candidate.names(), c.names(), m.branch, c.branch_name)
            ]
            homes = self._homes(m, similar)
            if not homes and not m.branch and m.branch_clear and len(similar) == 1 and similar[0].single_branch:
                homes = similar
            if len(homes) == 1:
                homes[0].mentions.append(m)
            else:
                loose.append(Cluster([m], reasons=["branch_unspecified" if similar else "no_address"]))
        return clusters, loose

    @staticmethod
    def _human(decision: sqlite3.Row) -> dict:
        who = {"decidedAt": decision["decided_at"], "reviewer": decision["reviewer"]}
        return json.loads(decision["fields"]) | who

    # ------------------------------------------------------------ ids

    def _decision_for(self, branch_id: str, cluster: Cluster) -> tuple[sqlite3.Row | None, bool]:
        """The decision stored for a branch id, and whether it still covers this cluster."""
        row = self.decisions.get(f"branch:{branch_id}")
        if row is None:
            return None, False
        approved = row["source_fingerprint"]
        return row, approved in cluster.address_keys or (not approved and not cluster.address_keys)

    def identify(self, clusters: list[Cluster]) -> None:
        """Keep the id a branch already has. A new branch gets its seed slug, or a hash of what identifies it."""
        db = self.db
        assigned = {r["mention_id"]: r for r in db.execute("SELECT * FROM branch_assignments")}
        self.aliases = {r["alias"]: r["branch_id"] for r in db.execute("SELECT * FROM branch_aliases")}
        posts_of: dict[str, set[str]] = {}
        for r in assigned.values():
            posts_of.setdefault(r["branch_id"], set()).add(r["post_id"])

        # Every id wants to stay with the cluster that has a valid decision for it, then the most mentions. When several
        # become one, what is on the map keeps its id, and the rejection of a duplicate does not take it away. Then the
        # oldest wins: it may have been on the map before.
        shown = {r["id"] for r in db.execute("SELECT id FROM branches WHERE status = 'published'")}
        since = {r["id"]: r["added_at"] or "" for r in db.execute("SELECT id, added_at FROM branches")}
        claims = []
        for n, c in enumerate(clusters):
            for branch_id, count in Counter(
                assigned[m.id]["branch_id"] for m in c.mentions if m.id in assigned
            ).items():
                row, valid = self._decision_for(branch_id, c)
                approved = valid and row["decision"] == "approved"
                rank = 0 if approved else 1 if branch_id in shown else 2 if valid else 3
                claims.append((rank, -(row["id"] if valid else 0), since.get(branch_id, "~"), -count, n, branch_id))
        taken: set[str] = set()
        for *_, n, branch_id in sorted(claims):
            c = clusters[n]
            if branch_id in taken:
                continue
            taken.add(branch_id)
            self.aliases.pop(branch_id, None)
            if c.id:
                self.aliases[branch_id] = c.id  # two branches turned out to be one
            else:
                c.id = branch_id

        stored = {
            c.id: r["restaurant_id"] for c in clusters for m in c.mentions
            if (r := assigned.get(m.id)) and r["branch_id"] == c.id
        }  # fmt: skip
        self._name_restaurants(clusters, stored)
        for c in clusters:
            if c.id:
                continue
            slugged = next((m.candidate for m in c.mentions if m.candidate.restaurant_slug), None)
            keys = sorted({name_key(n) for n in c.names()}) or [c.mentions[0].id]
            identity = (c.shown_address_key, branch_key(c.stated_branch))
            if slugged:
                branch_slug = next((m.candidate.branch_slug for m in c.mentions if m.candidate.branch_slug), None)
                base = "-".join(x for x in (c.restaurant_id, branch_slug) if x)
            else:
                branch_slug = None
                base = f"b-{short_hash(keys[0], *identity)}"
            # An id used before may return only to the same thing: a named slug, or an entry of the same post.
            same_thing = (
                branch_slug
                or (slugged and c.single_branch)
                or posts_of.get(base, set()) & {m.post_id for m in c.mentions}
            )
            used = set(posts_of) | set(self.aliases)
            c.id = base
            if base in taken or (base in used and not same_thing):
                c.id = f"{base}-{short_hash(*identity)}"
            if c.id in taken or (c.id != base and c.id in used):
                c.id = f"{base}-{short_hash(c.mentions[0].id)}"
            taken.add(c.id)
            self.aliases.pop(c.id, None)
        self.assignments = [(m.id, m.post_id, c.id, c.restaurant_id) for c in clusters for m in c.mentions]

    @staticmethod
    def _name_restaurants(clusters: list[Cluster], stored: dict[str, str]) -> None:
        """Worked out on every run: a slug in the branch, a slug by name, the stored value, then a hash."""
        by_name: dict[str, str] = {}

        def keys(c: Cluster) -> list[str]:
            return sorted({name_key(n) for n in c.names()}) or [c.mentions[0].id]

        def give(c: Cluster, restaurant_id: str) -> None:
            c.restaurant_id = restaurant_id
            for k in keys(c):
                by_name.setdefault(k, restaurant_id)

        for c in clusters:
            if slug := next((s for m in c.mentions if (s := m.candidate.restaurant_slug)), None):
                give(c, slug)
        # Then branches that already have a stored value, so that new ones can join them by name.
        for c in sorted((c for c in clusters if not c.restaurant_id), key=lambda c: c.id not in stored):
            named = next((by_name[k] for k in keys(c) if k in by_name), None)
            give(c, named or stored.get(c.id) or f"r-{short_hash(keys(c)[0])}")

    def _write_ids(self) -> None:
        self.db.executemany("INSERT OR REPLACE INTO branch_assignments VALUES (?,?,?,?)", self.assignments)
        self.db.execute("DELETE FROM branch_aliases")
        self.db.executemany("INSERT INTO branch_aliases VALUES (?,?)", self.aliases.items())

    # ------------------------------------------------------------ gate

    def find_osm(self, cluster: Cluster, where: GsiResult, address: Address) -> tuple[Match | None, str | None]:
        names, branch = cluster.names(), cluster.branch_name
        found: list[Match] = []
        for poi, d in self.osm.near(where.lat, where.lng, MATCH_RADIUS_M):
            # A branch read from a name can rule a place out, but never makes more places match.
            score = self.names.similarity(names, poi.names, cluster.stated_branch, poi.branch)
            if score < NameMatcher.THRESHOLD:
                continue
            agrees = branches_agree(branch, poi.branch or self.names.branch_in(poi.tags["name"], names, branch))
            # 新宿店 and 新宿南口店 may be two ways to write one branch. Only a matching address settles that.
            # A tag for a clearly different branch rules the place out. A name only counts against it below.
            if agrees is False and poi.branch and not branches_overlap(branch, poi.branch):
                cluster.near_misses.append(self._describe(poi, d, "different branch"))
                continue
            found.append(Match(poi, d, score, agrees, poi.address_verdict(address)))
        if not found:
            return None, "no_osm_match"
        usable = [
            m for m in found
            if m.address_verdict != "conflict"
            and not (m.address_verdict == "block_differs" and m.distance > BLOCK_DIFFERS_M)
        ]  # fmt: skip
        if not usable:
            cluster.near_misses += [self._describe(m.poi, m.distance, "different address") for m in found]
            return found[0], "osm_address_conflict"
        usable.sort(key=lambda m: (m.branch_agrees is not True, m.address_verdict != "agree", m.distance, m.poi.id))
        best = usable[0]
        if best.branch_agrees or best.address_verdict == "agree":
            return best, None
        rivals = [
            m for m in usable[1:]
            if distance_m(best.poi.lat, best.poi.lng, m.poi.lat, m.poi.lng) > SAME_PLACE_M
        ]  # fmt: skip
        if rivals:
            cluster.near_misses += [self._describe(m.poi, m.distance, "also matches") for m in rivals]
            return best, "osm_ambiguous"
        if best.branch_agrees is False:
            return best, "osm_branch_differs"
        return best, None

    @staticmethod
    def _describe(poi: Poi, distance: float, why: str) -> dict:
        return {"ref": poi.ref, "name": poi.tags["name"], "branch": poi.branch, "url": poi.url,
                "lat": poi.lat, "lng": poi.lng, "distanceM": round(distance), "why": why}  # fmt: skip

    def _wider_search(self, cluster: Cluster, where: GsiResult) -> None:
        """For the reviewer only: similarly named places further away."""
        for poi, d in self.osm.near(where.lat, where.lng, 1500):
            if d > MATCH_RADIUS_M and len(cluster.near_misses) < 5:
                score = self.names.similarity(cluster.names(), poi.names, cluster.branch_name, poi.branch)
                if score >= NameMatcher.THRESHOLD:
                    cluster.near_misses.append(self._describe(poi, d, "too far from the address"))

    def evaluate(self, cluster: Cluster) -> None:
        reasons = cluster.reasons
        if not cluster.branch_clear:
            reasons.append("branch_unspecified")
        points = [m.gsi for m in cluster.evidence if m.building]
        if any(distance_m(points[0].lat, points[0].lng, p.lat, p.lng) > MATCH_RADIUS_M for p in points[1:]):
            reasons.append("source_address_conflict")
        anchor = cluster.located
        if anchor is None:
            reasons.append("address_unreadable")
            return
        where = anchor.gsi
        problem = {
            "none": "gsi_no_result", "mismatch": "gsi_mismatch", "block": "gsi_block_level",
            "unavailable": "gsi_unavailable",
        }.get(where.level)  # fmt: skip
        if problem:
            reasons.append(problem)
        if where.level in ("none", "mismatch", "unavailable"):
            return
        if not self.osm.covers(where.lat, where.lng):
            reasons.append("outside_osm_extent")
            return
        cluster.match, trouble = self.find_osm(cluster, where, anchor.address)
        if trouble:
            reasons.append(trouble)
            if trouble == "no_osm_match":
                self._wider_search(cluster, where)

    def cross_check(self, clusters: list[Cluster]) -> None:
        plain_address: dict[str, list[Cluster]] = {}
        by_address: dict[str, list[Cluster]] = {}
        by_poi: dict[str, list[Cluster]] = {}
        for c in clusters:
            for key in {m.address.key for m in c.evidence if m.address and not m.address.rest}:
                plain_address.setdefault(key, []).append(c)
            approved = parse_address(c.human["address"]) if c.human else None
            for key in {a.key for a in (approved, *(m.address for m in c.evidence)) if a}:
                by_address.setdefault(key, []).append(c)
            if c.match:
                by_poi.setdefault(c.match.poi.ref, []).append(c)
        for group in plain_address.values():
            if len({c.restaurant_id for c in group}) > 1:
                for c in group:
                    c.reasons.append("shared_address")
        for group in by_address.values():
            for a, b in combinations(group, 2):
                differ = any(branches_agree(x, y) is False for x in a.branch_names for y in b.branch_names)
                if differ and self.names.similar(a.names(), b.names(), a.branch_name, b.branch_name):
                    a.reasons.append("branch_name_conflict")
                    b.reasons.append("branch_name_conflict")
        for group in by_poi.values():
            if len(group) > 1:
                for c in group:
                    c.reasons.append("osm_place_shared")

    def apply_decision(self, cluster: Cluster) -> None:
        decision, valid = self._decision_for(cluster.id, cluster)
        if decision is None:
            return
        if not valid:
            cluster.reasons.append("changed_since_review")
        elif decision["decision"] == "rejected":
            cluster.rejected = True
        else:
            cluster.human = self._human(decision)

    # ------------------------------------------------------------ main

    def run(self) -> Summary:
        mentions = self.load_mentions()
        for m in mentions:  # network first, so no write lock is held while waiting
            if m.address:
                m.gsi = self.gsi.locate(m.address)
        clusters, loose = self.group(mentions)
        for c in clusters:
            self.evaluate(c)
        self.cross_check(clusters)
        for c in clusters:
            self.apply_decision(c)
        for c in loose:  # only to help the reviewer
            if c.mentions[0].address:
                self.evaluate(c)
        summary = Summary()
        with transaction(self.db):
            self._write_ids()
            self._write_places()
            self._write(clusters, loose, summary)
        return summary

    def _write_places(self) -> None:
        for s in self.osm.stations:
            self.db.execute(
                """INSERT INTO stations VALUES (?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                   name_ja=excluded.name_ja, name_en=excluded.name_en, name_zh=excluded.name_zh,
                   lat=excluded.lat, lng=excluded.lng, osm_ids=excluded.osm_ids""",
                (s.id, s.name_ja, s.name_en, s.name_zh, s.lat, s.lng, json.dumps(s.osm_ids)),
            )
        self.areas = []
        for a in json.loads((Path(__file__).parent / "areas.json").read_text(encoding="utf-8")):
            station = next((s for s in self.osm.stations if s.name_ja == a["station"]), None)
            if not station:
                continue
            self.areas.append((a["id"], station.lat, station.lng))
            self.db.execute(
                """INSERT INTO areas VALUES (?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
                   name_ja=excluded.name_ja, name_en=excluded.name_en, name_zh=excluded.name_zh,
                   lat=excluded.lat, lng=excluded.lng, zoom=excluded.zoom, priority=excluded.priority""",
                (a["id"], a["ja"], a["en"], a["zh"], station.lat, station.lng, a["zoom"], a["priority"]),
            )

    def _area(self, lat: float, lng: float) -> str | None:
        best = min(((distance_m(lat, lng, y, x), i) for i, y, x in self.areas), default=None)
        return best[1] if best and best[0] <= AREA_RADIUS_M else None

    def _write(self, clusters: list[Cluster], loose: list[Cluster], summary: Summary) -> None:
        db = self.db
        added = {r["id"]: r["added_at"] for r in db.execute("SELECT id, added_at FROM branches")}
        db.execute("UPDATE mentions SET branch_id = NULL, confidence = NULL")
        for table in ("branch_dishes", "opening_hours", "reservation_policies", "dishes", "branches"):
            db.execute(f"DELETE FROM {table}")  # noqa: S608
        db.execute("DELETE FROM provenance WHERE entity_type = 'branch'")
        db.execute("DELETE FROM restaurants")
        open_items: set[str] = set()
        for c in clusters:
            status = self._write_branch(c, added.get(c.id) or self.previous_added.get(c.id) or self.now_iso)
            setattr(summary, status, getattr(summary, status) + 1)
            key = f"branch:{c.id}"
            if status == "queued":
                open_items.add(key)
                for r in c.reasons:
                    summary.reasons[r] = summary.reasons.get(r, 0) + 1
                self._enqueue(key, c.reasons, self._payload(c, c.shown_address_key))
        for c in loose:
            key = f"mention:{c.mentions[0].id}"
            c.reasons = list(dict.fromkeys(c.reasons))
            open_items.add(key)
            summary.unattached += 1
            for r in c.reasons:
                summary.reasons[r] = summary.reasons.get(r, 0) + 1
            self._enqueue(key, c.reasons, self._payload(c, c.mentions[0].content_hash))
        for r in db.execute("SELECT item_key FROM review_queue WHERE status = 'open'").fetchall():
            if r["item_key"] not in open_items:
                db.execute("UPDATE review_queue SET status = 'resolved' WHERE item_key = ?", (r["item_key"],))

    def _enqueue(self, key: str, reasons: list[str], payload: dict) -> None:
        self.db.execute(
            """INSERT INTO review_queue(item_key, reason, payload, status, created_at) VALUES (?,?,?,'open',?)
               ON CONFLICT(item_key) DO UPDATE SET reason = excluded.reason, payload = excluded.payload,
                 status = 'open', decision = NULL, decided_at = NULL""",
            (key, ",".join(reasons), json.dumps(payload, ensure_ascii=False), self.now_iso),
        )

    def _payload(self, c: Cluster, fingerprint: str) -> dict:
        anchor = c.located
        gsi = anchor.gsi if anchor else None
        category, _ = c.first("category")
        return {
            "names": c.names(), "nameJa": c.first("name_ja")[0], "nameZh": c.first("name_zh")[0],
            "branchJa": c.stated_branch, "category": category, "fingerprint": fingerprint,
            "address": anchor.address.display if anchor else c.first("address")[0],
            "posts": sorted({m.post_id for m in c.mentions}),
            "notes": [m.candidate.review_note for m in c.mentions if m.candidate.review_note],
            "gsi": gsi and {"level": gsi.level, "title": gsi.title, "lat": gsi.lat, "lng": gsi.lng},
            "osm": c.match and self._describe(c.match.poi, c.match.distance, "best match"),
            "nearMisses": c.near_misses,
            # Everything the sources claim, so that nothing is approved unseen.
            "claims": [
                {"postId": m.post_id, "platform": m.platform,
                 "fields": m.candidate.model_dump(by_alias=True, mode="json", exclude_defaults=True)}
                for m in c.mentions
            ],
        }  # fmt: skip

    def _confidence(self, c: Cluster) -> float:
        """Orders the review queue. It never decides whether something is published."""
        anchor, m = c.located, c.match
        score = 0.35 if anchor and anchor.building else 0.1 if anchor and anchor.gsi.level == "block" else 0.0
        if m:
            score += 0.3 * m.similarity / 100 + 0.1 * (1 - m.distance / MATCH_RADIUS_M)
            score += 0.05 * bool(m.branch_agrees) + 0.1 * (m.address_verdict == "agree")
        score += 0.05 * (min(len({x.post_id for x in c.mentions}), 3) - 1)
        conflicts = {
            "shared_address",
            "branch_name_conflict",
            "osm_place_shared",
            "osm_address_conflict",
            "source_address_conflict",
        }
        return round(score * (0.5 if conflicts & set(c.reasons) else 1.0), 3)

    def _write_branch(self, c: Cluster, added_at: str) -> str:
        db, human, match, anchor = self.db, c.human, c.match, c.located
        c.reasons = list(dict.fromkeys(c.reasons))
        status = "rejected" if c.rejected else "published" if human or not c.reasons else "queued"
        prov: list[tuple[str, object, str, str]] = []  # field, value, source, retrieved_at

        def from_post(attr: str, name: str | None = None):
            value, m = c.first(attr)
            if m is not None:
                raw = [d.model_dump() for d in value] if attr == "dishes" else value
                raw = raw.model_dump() if hasattr(raw, "model_dump") else raw
                prov.append((name or attr, raw, f"post:{m.post_id}", m.checked_at))
            return value, m

        osm_src = f"osm:{match.poi.ref}" if match else None
        # OSM values are used only when the OSM place is the confirmed one.
        # After a human decision that is the exact place the reviewer confirmed, not any later match.
        trusted = match is not None and (human.get("osmRef") == match.poi.ref if human else not c.reasons)
        tags = match.poi.tags if trusted else {}

        def from_osm(name: str, value):
            if value:
                prov.append((name, value, osm_src, self.osm.timestamp))
            return value or None

        name_zh, _ = from_post("name_zh")
        branch_ja, _ = from_post("branch_ja")
        name_ja, _ = from_post("name_ja")
        if not name_ja:
            name_ja = from_osm("name_ja", tags.get("name:ja") or tags.get("name"))
        if not branch_ja:
            branch_ja = from_osm("branch_ja", tags.get("branch"))
        name_en = from_osm("name_en", tags.get("name:en"))
        if not name_en:
            name_en, _ = from_post("name_en")
        category, _ = from_post("category")
        secondary, _ = from_post("secondary_categories")
        dishes, _ = from_post("dishes")
        price, price_mention = from_post("price")
        last_order, _ = from_post("last_order")
        walk_in, _ = from_post("walk_in")
        reservation, _ = from_post("reservation")
        reservation_url, _ = from_post("reservation_url")
        payment, _ = from_post("payment")
        solo, _ = from_post("solo_friendly")
        ticket, _ = from_post("ticket_machine")
        website, _ = from_post("website")
        if not website:
            website = from_osm("website", web_url(tags.get("website")) or web_url(tags.get("contact:website")))
        # Hours: every source that states them must agree. OSM is skipped when its place is only a part of
        # the shop, such as its tea room.
        part_only = match is not None and any(u in fold(match.poi.tags["name"]) for u in SUB_UNITS)
        stated: list[tuple[str, str, str, str]] = []  # value, kind, provenance source, checked at
        tag = None if part_only else tags.get("opening_hours")
        if tag:
            stated.append((tag.strip(), "osm", osm_src, self.osm.timestamp))
        for m in sorted(c.mentions, key=lambda m: m.attached):
            if m.candidate.opening_hours:
                kind = "official" if m.platform == "official" else "post"
                stated.append((m.candidate.opening_hours, kind, f"post:{m.post_id}", m.checked_at))
        hours = None
        readable = not tag or usable_osm_tag(tag) is not None
        if stated and readable and all(same_hours(stated[0][0], other[0]) for other in stated[1:]):
            value, kind, source, at = stated[0]
            hours = (value, kind, at)
            prov.append(("opening_hours", value, source, at))
        else:
            for source, at in dict.fromkeys((source, at) for _, _, source, at in stated):
                # One post can state two different values; keep both.
                values = dict.fromkeys(value for value, _, origin, _ in stated if origin == source)
                prov.append(("opening_hours_conflict", " | ".join(values), source, at))

        address = lat = lng = verified_at = None
        verification = None
        if anchor:
            address = anchor.address.display
            prov.append(("address", address, f"post:{anchor.post_id}", anchor.checked_at))
        if match and not c.reasons and not human:
            lat, lng = match.poi.lat, match.poi.lng
            prov.append(("location", [lat, lng], osm_src, self.osm.timestamp))
            prov.append(("location", anchor.gsi.title, "gsi", anchor.gsi.retrieved_at))
            verification, verified_at = "two_sources", self.osm.timestamp
        if human:
            who = f"human:{human['reviewer']}"
            lat, lng = float(human["lat"]), float(human["lng"])
            address, name_ja, branch_ja = human["address"], human["nameJa"], human.get("branchJa") or None
            chosen = {"address": address, "location": [lat, lng], "name_ja": name_ja, "branch_ja": branch_ja}
            if human["category"] != "other" or human["decidedAt"] >= CATEGORY_CHOSEN_SINCE:
                category = chosen["category"] = human["category"]
            prov = [p for p in prov if p[0] not in chosen]
            prov += [(f, v, who, human["decidedAt"]) for f, v in chosen.items() if v]
            verification, verified_at = "human_reviewed", human["decidedAt"]
            if not trusted:
                match = None  # the reviewer did not confirm this OSM place, so do not link to it

        station = self.osm.nearest_station(lat, lng) if lat is not None else None
        if station and station[1] > STATION_RADIUS_M:
            station = None
        area = self._area(lat, lng) if lat is not None else None
        if station:
            prov.append(("nearest_station", [station[0].id, station[1]], "derived:osm-stations", self.osm.timestamp))
        if area:
            prov.append(("area_id", area, "derived:nearest-area", self.osm.timestamp))

        db.execute(
            """INSERT INTO restaurants VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET
               name_ja=COALESCE(name_ja, excluded.name_ja), name_zh=COALESCE(name_zh, excluded.name_zh)""",
            (c.restaurant_id, name_ja, name_zh, name_en, int(c.single_branch)),
        )
        confidence = self._confidence(c)
        gsi = anchor.gsi if anchor else None
        row = {
            "id": c.id, "restaurant_id": c.restaurant_id, "status": status, "name_ja": name_ja,
            "name_zh": name_zh, "name_en": name_en, "branch_ja": branch_ja, "category": category or "other",
            "secondary_categories": json.dumps(secondary or []), "address": address,
            "address_key": c.shown_address_key or None, "lat": lat, "lng": lng, "area_id": area,
            "station_id": station[0].id if station else None,
            "station_distance_m": station[1] if station else None,
            "price_min": price.min_jpy if price else None, "price_max": price.max_jpy if price else None,
            "price_note": price.note if price else None,
            "price_post_id": price_mention.post_id if price else None,
            "payment": json.dumps(payment) if payment else None, "solo_friendly": solo,
            "ticket_machine": ticket, "website": website,
            "gsi_title": gsi and gsi.title, "gsi_level": gsi and gsi.level,
            "gsi_lat": gsi and gsi.lat, "gsi_lng": gsi and gsi.lng,
            "osm_type": match and match.poi.type, "osm_id": match and match.poi.id,
            "osm_name": match and match.poi.tags["name"],
            "osm_distance_m": match and round(match.distance, 1),
            "osm_similarity": match and round(match.similarity, 1), "confidence": confidence,
            "verification_status": verification, "verified_at": verified_at, "added_at": added_at,
        }  # fmt: skip
        db.execute(
            f"INSERT INTO branches({','.join(row)}) VALUES ({','.join('?' * len(row))})",  # noqa: S608
            tuple(row.values()),
        )
        for position, dish in enumerate(dishes or []):
            key = "|".join(name_key(n) if n else "" for n in (dish.name_ja, dish.name_zh, dish.name_en))
            db.execute("INSERT OR IGNORE INTO dishes(name_ja, name_zh, name_en, dish_key) VALUES (?,?,?,?)",
                       (dish.name_ja, dish.name_zh, dish.name_en, key))  # fmt: skip
            dish_id = db.execute("SELECT id FROM dishes WHERE dish_key = ?", (key,)).fetchone()[0]
            db.execute("INSERT OR IGNORE INTO branch_dishes VALUES (?,?,?)", (c.id, dish_id, position))
        if hours or last_order:
            db.execute("INSERT INTO opening_hours VALUES (?,?,?,?,?)",
                       (c.id, *(hours or (None, None, None)), last_order))  # fmt: skip
        if walk_in is not None or reservation or reservation_url:
            db.execute("INSERT INTO reservation_policies VALUES (?,?,?,?)",
                       (c.id, walk_in, reservation, reservation_url))  # fmt: skip
        for f, value, source, at in prov:
            db.execute(
                "INSERT OR REPLACE INTO provenance(entity_type, entity_id, field, value, source, retrieved_at) "
                "VALUES ('branch',?,?,?,?,?)",
                (c.id, f, json.dumps(value, ensure_ascii=False), source, at),
            )
        for m in c.mentions:
            db.execute("UPDATE mentions SET branch_id = ?, confidence = ? WHERE id = ?",
                       (c.id, row["confidence"], m.id))  # fmt: skip
        return status
