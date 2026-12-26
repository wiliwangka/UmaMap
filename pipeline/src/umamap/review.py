"""Local review page. Listens on 127.0.0.1 only.

Protection: the Host header must be this server (stops DNS rebinding), a decision needs a matching Origin
and a random token (stops other websites from submitting forms), and all output is escaped.
"""

from __future__ import annotations

import getpass
import hashlib
import hmac
import json
import secrets
import sqlite3
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import get_args
from urllib.parse import parse_qs, urlsplit

from pydantic import TypeAdapter

from . import db as database
from .config import Config
from .geo import distance_m
from .models import Category, Url
from .normalize import parse_address
from .osm import in_japan
from .reels import reel_platform
from .resolve import REASONS
from .run import Busy, JsonLog, lock, resolve

MAX_BODY = 20_000
FAR_M = 5_000  # more than the size of any block of houses

STYLE = """
body{font:16px/1.5 system-ui,sans-serif;max-width:60rem;margin:0 auto;padding:1rem;color:#222;background:#fafafa}
article{background:#fff;border:1px solid #ccc;border-radius:8px;padding:1rem;margin:1rem 0}
label{display:block;margin:.5rem 0}input[type=text],select{width:100%;font:inherit;padding:.4rem;box-sizing:border-box}
ul{overflow-wrap:anywhere}
button{font:inherit;padding:.5rem 1rem;margin:.5rem .5rem 0 0}.error{color:#a00;font-weight:600}
"""


class InvalidDecision(ValueError):
    pass


class StaleForm(InvalidDecision):
    """The item is not what the reviewer saw."""


def item_version(item: sqlite3.Row) -> str:
    """Changes whenever anything shown on the page for this item changes."""
    return hashlib.sha256(f"{item['item_key']}\n{item['reason']}\n{item['payload']}".encode()).hexdigest()


def parse_decision(db: sqlite3.Connection, item: sqlite3.Row, form: dict[str, str]) -> tuple[str, dict]:
    """Validate a submitted form. Returns (decision, corrected fields)."""
    action = form.get("action")
    if action == "reject":
        return "rejected", {}
    if action != "approve":
        raise InvalidDecision("Unknown action")
    if form.get("checked") != "yes":
        raise InvalidDecision("Confirm that you checked the place")
    attach = form.get("attachTo", "")
    if attach:
        if not item["item_key"].startswith("mention:"):
            raise InvalidDecision("Only a loose mention can be attached")
        if not db.execute("SELECT 1 FROM branches WHERE id = ?", (attach,)).fetchone():
            raise InvalidDecision("Unknown branch")
        return "approved", {"attachTo": attach}
    fields: dict = {}
    for key, label, required in (("nameJa", "Name", True), ("branchJa", "Branch", False), ("address", "Address", True)):
        value = " ".join(form.get(key, "").split())
        if (required and not value) or len(value) > 300:
            raise InvalidDecision(f"{label} is missing or too long")
        fields[key] = value or None
    if form.get("category") not in get_args(Category):
        raise InvalidDecision("Unknown category")
    fields["category"] = form["category"]
    try:
        fields |= {key: float(form.get(key, "")) for key in ("lat", "lng")}
    except ValueError:
        raise InvalidDecision("Latitude and longitude must be numbers") from None
    # A typing error in a coordinate should not put a restaurant in the sea.
    if not in_japan(fields["lat"], fields["lng"]):  # also refuses nan
        raise InvalidDecision("The coordinates are outside Japan")
    found = json.loads(item["payload"]).get("gsi") or {}
    said, meant = parse_address(found.get("title") or ""), parse_address(fields["address"])
    same = said and meant and said.same_town(meant)  # not when the address was corrected to another town
    if same and distance_m(fields["lat"], fields["lng"], found["lat"], found["lng"]) > FAR_M:
        raise InvalidDecision("The coordinates are far from the address that GSI found")
    ref = form.get("osmRef", "")
    if ref and ref != (json.loads(item["payload"])["osm"] or {}).get("ref"):
        raise InvalidDecision("Unknown OpenStreetMap place")
    fields["osmRef"] = ref or None
    return "approved", fields


def decide(cfg: Config, item_id: int, form: dict[str, str], reviewer: str) -> str:
    """Record one decision and recompute the branches. Uses no network."""
    with lock(cfg):
        db = database.connect(cfg)
        try:
            item = db.execute("SELECT * FROM review_queue WHERE id = ? AND status = 'open'", (item_id,)).fetchone()
            if not item:
                raise InvalidDecision("This item is no longer open")
            if not hmac.compare_digest(form.get("version", "").encode(), item_version(item).encode()):
                raise StaleForm("This item has changed since you opened the page. Check it again below.")
            decision, fields = parse_decision(db, item, form)
            now = cfg.now_iso()
            with database.transaction(db):
                db.execute(
                    """INSERT INTO verifications(item_key, decision, reviewer, decided_at, fields, source_fingerprint)
                       VALUES (?,?,?,?,?,?)""",
                    (item["item_key"], decision, reviewer, now, json.dumps(fields, ensure_ascii=False),
                     json.loads(item["payload"])["fingerprint"]),
                )  # fmt: skip
                db.execute(
                    "UPDATE review_queue SET status = 'decided', decision = ?, decided_at = ? WHERE id = ?",
                    (decision, now, item_id),
                )
            log = JsonLog(cfg)
            log("review", item=item["item_key"], decision=decision)
            resolve(db, cfg, None, log)
            return decision
        finally:
            db.close()


# ---------------------------------------------------------------- page


def _link(url: str | None, text: str) -> str:
    try:
        TypeAdapter(Url).validate_python(url)
    except ValueError:
        return escape(text)
    return f'<a href="{escape(url)}" target="_blank" rel="noopener noreferrer">{escape(text)}</a>'


def _input(label: str, name: str, value) -> str:
    return (
        f'<label>{label}<input type="text" name="{name}" value="{escape("" if value is None else str(value))}"></label>'
    )


def _checkbox(name: str, label: str, value: str = "yes") -> str:
    """`label` is HTML."""
    return f'<label><input type="checkbox" name="{name}" value="{escape(value)}"> {label}</label>'


def _claims(claims: list[dict]) -> str:
    """Every field each source stated. URLs are shown as text, so nothing is hidden behind a link."""
    out = []
    for claim in claims:
        rows = "".join(
            f"<li>{escape(k)}: {escape(v if isinstance(v, str) else json.dumps(v, ensure_ascii=False))}</li>"
            for k, v in claim["fields"].items()
        )
        out.append(f"<p>Stated by {escape(claim['postId'])} ({escape(claim['platform'])}):</p><ul>{rows}</ul>")
    return "".join(out)


def render_item(db: sqlite3.Connection, item: sqlite3.Row, token: str) -> str:
    p = json.loads(item["payload"])
    osm, gsi = p.get("osm"), p.get("gsi")
    point = osm or (gsi if gsi and gsi["level"] == "building" else {}) or {}
    posts = [db.execute("SELECT url, title, embeddable FROM posts WHERE id = ?", (i,)).fetchone() for i in p["posts"]]
    options = "".join(
        f"<option{' selected' if c == p['category'] else ''}>{escape(c)}</option>" for c in get_args(Category)
    )
    lines = [f"<li>{escape(REASONS.get(r, r))}</li>" for r in item["reason"].split(",")]
    for r in filter(None, posts):
        # YouTube is never asked about the Short of a visitor. It could be a landscape video.
        unsure = reel_platform(r["url"]) == "youtube" and not r["embeddable"]
        doubt = " (not confirmed as a Short)" if unsure else ""
        lines.append(f"<li>Source: {_link(r['url'], r['title'] or r['url'])}{doubt}</li>")
    lines += [f"<li>Note: {escape(n)}</li>" for n in p["notes"]]
    if gsi:
        lines.append(f"<li>GSI ({escape(gsi['level'])}): {escape(gsi['title'] or 'nothing')}</li>")
    for near in ([osm] if osm else []) + p["nearMisses"]:
        where = f"{near['distanceM']} m, {near['why']}, {near['lat']}, {near['lng']}"
        text = f"{near['name']} {near['branch'] or ''} ({where})"
        lines.append(f"<li>OpenStreetMap: {_link(near['url'], text)}</li>")
    attach = ""
    if item["item_key"].startswith("mention:"):
        rows = db.execute("SELECT id, name_ja, name_zh, branch_ja FROM branches ORDER BY id").fetchall()
        choices = []
        for b in rows:
            text = " ".join(x for x in (b["name_ja"] or b["name_zh"], b["branch_ja"], b["id"]) if x)
            choices.append(f'<option value="{escape(b["id"])}">{escape(text)}</option>')
        attach = (
            '<label>Belongs to an existing branch<select name="attachTo">'
            f'<option value="">No, use the fields below</option>{"".join(choices)}</select></label>'
        )
    fields = [
        _input("Japanese name", "nameJa", p["nameJa"] or (osm or {}).get("name")),
        _input("Branch", "branchJa", p["branchJa"]),
        _input("Address", "address", p["address"]),
        _input("Latitude", "lat", point.get("lat")),
        _input("Longitude", "lng", point.get("lng")),
        f'<label>Category<select name="category">{options}</select></label>',
    ]
    if osm:
        label = f"The OpenStreetMap place {escape(osm['name'])} ({escape(osm['ref'])}) is this branch"
        fields.append(_checkbox("osmRef", label, osm["ref"]))
    fields.append(_checkbox("checked", "I checked the name and location myself"))
    return f"""<article><h2>{escape(" / ".join(p["names"]) or item["item_key"])}</h2><ul>{"".join(lines)}</ul>
{_claims(p["claims"])}
<form method="post" action="/decide" autocomplete="off">
<input type="hidden" name="token" value="{escape(token)}">
<input type="hidden" name="item" value="{int(item["id"])}">
<input type="hidden" name="version" value="{item_version(item)}">
{attach}{"".join(fields)}
<button name="action" value="approve">Approve</button><button name="action" value="reject">Reject</button>
</form></article>"""


def render_page(db: sqlite3.Connection, token: str, message: str = "", error: bool = False) -> str:
    items = db.execute("SELECT * FROM review_queue WHERE status = 'open' ORDER BY id").fetchall()
    note = f'<p{" class=error" if error else ""} role="status">{escape(message)}</p>' if message else ""
    body = "".join(render_item(db, i, token) for i in items) or "<p>Nothing to review.</p>"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8"><title>UmaMap review</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><style>{STYLE}</style>
<h1>Review queue ({len(items)})</h1>{note}
<p>Decisions are saved at once. Run <code>uv run umamap export</code> to update the public dataset.</p>{body}</html>"""


def make_server(cfg: Config, port: int = 8765, reviewer: str | None = None) -> HTTPServer:
    token = secrets.token_urlsafe(32)
    who = reviewer or getpass.getuser()

    class Handler(BaseHTTPRequestHandler):
        server_version = "umamap"
        sys_version = ""
        timeout = 15

        def _hosts(self) -> set[str]:
            return {f"{name}:{self.server.server_address[1]}" for name in ("127.0.0.1", "localhost")}

        def _send(self, status: int, body: str, content_type: str = "text/html") -> None:
            data = body.encode()
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
                "frame-ancestors 'none'; base-uri 'none'",
            )
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _page(self, status: int = 200, message: str = "", error: bool = False) -> None:
            db = database.connect(cfg)
            try:
                self._send(status, render_page(db, token, message, error))
            finally:
                db.close()

        def _refuse(self, status: int, text: str) -> None:
            self.close_connection = True
            self._send(status, text, "text/plain")

        def do_GET(self) -> None:
            if self.headers.get("Host") not in self._hosts():
                return self._refuse(403, "Wrong host")
            if urlsplit(self.path).path != "/":
                return self._refuse(404, "Not found")
            self._page()

        def do_POST(self) -> None:
            if self.headers.get("Host") not in self._hosts():
                return self._refuse(403, "Wrong host")
            if self.headers.get("Origin") not in {f"http://{h}" for h in self._hosts()}:
                return self._refuse(403, "Wrong origin")
            if self.path != "/decide":
                return self._refuse(404, "Not found")
            length = self.headers.get("Content-Length", "")
            if not length.isdigit() or int(length) > MAX_BODY:
                return self._refuse(413, "Bad request size")
            try:
                raw = parse_qs(self.rfile.read(int(length)).decode("utf-8"), keep_blank_values=True, max_num_fields=30)
            except ValueError:
                return self._refuse(400, "Bad form")
            form = {k: v[0] for k, v in raw.items()}
            if not hmac.compare_digest(form.get("token", "").encode(), token.encode()):
                return self._refuse(403, "Wrong token")
            if not form.get("item", "").isdecimal():
                return self._refuse(400, "Bad item")
            try:
                decision = decide(cfg, int(form["item"]), form, who)
            except StaleForm as exc:
                return self._page(409, str(exc), error=True)
            except InvalidDecision as exc:
                return self._page(400, str(exc), error=True)
            except Busy as exc:
                return self._page(409, str(exc), error=True)
            self._page(200, f"Saved: {decision}")

        def log_message(self, *args) -> None:
            pass

    server = HTTPServer(("127.0.0.1", port), Handler)
    server.review_token = token
    return server


def serve(cfg: Config, port: int, reviewer: str | None) -> None:
    server = make_server(cfg, port, reviewer)
    print(f"Review page: http://127.0.0.1:{server.server_address[1]}/  (Ctrl-C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
