"""Markdown report of the current database state, written to data/logs/."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from .config import Config
from .resolve import REASONS


def _cell(value) -> str:
    return "" if value is None else str(value).replace("|", "\\|").replace("\n", " ")


def _table(head: list[str], rows: list[list]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    return [*lines, *("| " + " | ".join(_cell(c) for c in r) + " |" for r in rows), ""]


def render(db: sqlite3.Connection, cfg: Config, job: dict | None = None) -> str:
    counts = dict(db.execute("SELECT status, COUNT(*) FROM branches GROUP BY status").fetchall())
    waiting = db.execute("SELECT * FROM review_queue WHERE status = 'open' ORDER BY item_key").fetchall()
    loose = sum(r["item_key"].startswith("mention:") for r in waiting)
    out = [f"# UmaMap pipeline report, {cfg.now_iso()}", ""]
    if job:
        out += [f"Status: **{job['status']}**" + (f" ({job['error']})" if job.get("error") else ""), ""]
    out += [
        f"- Published branches: {counts.get('published', 0)}",
        f"- Branches waiting for review: {counts.get('queued', 0)}",
        f"- Mentions without a known branch: {loose}",
        f"- Rejected by a person: {counts.get('rejected', 0)}",
        "",
    ]
    unconfirmed = db.execute(
        """SELECT DISTINCT p.url FROM posts p JOIN mentions m ON m.post_id = p.id JOIN branches b ON b.id = m.branch_id
           WHERE b.status = 'published' AND p.available = 1 AND p.embeddable = 0
             AND p.url LIKE 'https://www.youtube.com/shorts/%' ORDER BY p.id"""
    ).fetchall()
    if unconfirmed:
        error = ((job or {}).get("youtube_metadata") or {}).get("error")
        why = f" ({error})" if error else ""
        out[-1:] = [f"- Shorts shown although YouTube did not confirm them{why}: {len(unconfirmed)}"]
        out += [*(f"  - {r['url']}" for r in unconfirmed), ""]
    if job and job.get("adapters"):
        out += ["## Sources", ""] + _table(
            ["Adapter", "Status", "Posts", "Changed", "Detail"],
            [[a["adapter"], a["status"], a["posts"], a["changed"], a["detail"]] for a in job["adapters"]],
        )
    reasons: dict[str, int] = {}
    for r in waiting:
        for reason in r["reason"].split(","):
            reasons[reason] = reasons.get(reason, 0) + 1
    out += ["## Why items wait for review", ""] + _table(
        ["Reason", "Items"],
        [[REASONS.get(k, k), n] for k, n in sorted(reasons.items(), key=lambda t: (-t[1], t[0]))],
    )
    published = db.execute(
        """SELECT b.*, (SELECT GROUP_CONCAT(DISTINCT post_id) FROM mentions WHERE branch_id = b.id) AS posts
           FROM branches b WHERE status = 'published' ORDER BY b.id"""
    ).fetchall()
    out += ["## Published", ""] + _table(
        ["Branch", "Name", "Check", "OSM name", "OSM distance from address (m)", "Posts"],
        [[b["id"], " ".join(x for x in (b["name_ja"], b["branch_ja"]) if x), b["verification_status"],
          b["osm_name"], b["osm_distance_m"], b["posts"]] for b in published],
    )  # fmt: skip
    disagree = db.execute(
        "SELECT entity_id, source, value FROM provenance WHERE field = 'opening_hours_conflict' ORDER BY 1, 2"
    ).fetchall()
    out += ["## Opening hours not published because sources disagree", ""] + _table(
        ["Branch", "Source", "Hours"], [[r["entity_id"], r["source"], json.loads(r["value"])] for r in disagree]
    )
    rows = []
    for r in waiting:
        p = json.loads(r["payload"])
        rows.append([r["item_key"], " / ".join(p["names"]), p["address"], r["reason"]])
    out += ["## Review queue", ""] + _table(["Item", "Names", "Address", "Reasons"], rows)
    return "\n".join(out)


def write_report(db: sqlite3.Connection, cfg: Config, job: dict | None = None) -> Path:
    cfg.logs_dir.mkdir(parents=True, exist_ok=True)
    path = cfg.logs_dir / f"report-{cfg.now().strftime('%Y%m%dT%H%M%SZ')}.md"
    path.write_text(render(db, cfg, job), encoding="utf-8")
    return path
