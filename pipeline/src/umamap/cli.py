"""Command line: uv run umamap <command>."""

from __future__ import annotations

import argparse
import json
import sys

from . import db as database
from . import osm
from .area import run_area
from .channels import LOOKUPS, PAGES, link_shorts, look_up, scan
from .config import Config
from .export import ExportRefused, export
from .http import FetchError, Http, SourceBlocked
from .popularity import update as update_popularity
from .report import write_report
from .run import Busy, JsonLog, ingest, lock, resolve, run
from .shorts import find_shorts


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="umamap", description="UmaMap data pipeline")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (("run", "run everything"), ("export", "write the public dataset")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--force", action="store_true", help="replace the dataset even if it shrinks by over half")
    sub.add_parser("ingest", help="read all sources into the database")
    sub.add_parser("resolve", help="locate, merge and check restaurants")
    sub.add_parser("refresh-osm", help="download new OpenStreetMap extracts")
    sub.add_parser("report", help="write a Markdown report")
    sub.add_parser("backup", help="copy the database to data/backups")
    area = sub.add_parser("area", help="list every OpenStreetMap food place around a station")
    area.add_argument("id", help="an area id from areas.json, such as ueno")
    area.add_argument("--force", action="store_true", help="replace the file even if videos or branch ids are lost")
    shorts = sub.add_parser("find-shorts", help="search YouTube Shorts through the official API (needs a key)")
    shorts.add_argument("query", help='such as "上野 グルメ"')
    shorts.add_argument("--language", default="ja", help="what YouTube should prefer: ja, en, zh-Hant or zh-Hans")
    channels = sub.add_parser("scan-channels", help="read whole YouTube channels and match their Shorts (needs a key)")
    channels.add_argument("--pages", type=int, default=PAGES, help="pages of 50 videos per channel (%(default)s)")
    channels.add_argument("--searches", type=int, default=0, help="also search for new channels, this many times")
    channels.add_argument("--names", type=int, default=0, help="also search for the names of this many listed shops")
    waiting = sub.add_parser("look-up", help="look up the addresses that found Shorts wait for (one a second, no key)")
    waiting.add_argument("--lookups", type=int, default=LOOKUPS, help="at most this many (%(default)s)")
    link = sub.add_parser("link-shorts", help="write the certain matches of scan-channels to the seeds")
    link.add_argument(
        "--new", action="store_true", help="also places that only OpenStreetMap has. Search for closures first"
    )
    link.add_argument(
        "--labelled",
        action="store_true",
        help="also shops that only the description names. They wait in the review queue",
    )
    sub.add_parser(
        "popularity", help="renew views, likes and YouTube titles, which may be kept for 30 days (needs keys)"
    )
    review = sub.add_parser("review", help="open the local review page")
    review.add_argument("--port", type=int, default=8765)
    review.add_argument("--reviewer", help="name stored with your decisions (default: your login name)")
    return parser


def _step(cfg: Config, args: argparse.Namespace) -> object:
    # A failed search may still count against YouTube's daily limit, so it is not repeated.
    http = Http(retries=0) if args.command in ("find-shorts", "scan-channels", "popularity") else Http()
    if args.command == "refresh-osm":
        with lock(cfg):
            return osm.refresh(cfg.osm_dir, http)
    if args.command == "area":
        with lock(cfg):
            return run_area(cfg, http, args.id, args.force)
    if args.command == "look-up":
        with lock(cfg):
            return look_up(cfg, http, args.lookups)
    if args.command == "link-shorts":
        with lock(cfg):
            return link_shorts(cfg, args.new, args.labelled)
    with lock(cfg):
        db = database.connect(cfg)
        try:
            log = JsonLog(cfg)
            match args.command:
                case "ingest":
                    return ingest(db, cfg, http, log)
                case "resolve":
                    return resolve(db, cfg, http, log).as_dict()
                case "export":
                    return export(db, cfg, args.force)
                case "find-shorts":
                    return find_shorts(db, cfg, http, args.query, args.language)
                case "scan-channels":
                    return scan(db, cfg, http, Http(), args.pages, args.searches, args.names)
                case "popularity":
                    return update_popularity(db, cfg, http)
                case "report":
                    return str(write_report(db, cfg))
                case "backup":
                    return str(database.backup(cfg, db))
        finally:
            db.close()


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    cfg = Config()
    try:
        if args.command == "review":
            from .review import serve

            serve(cfg, args.port, args.reviewer)
            return 0
        result = run(cfg, Http(), args.force) if args.command == "run" else _step(cfg, args)
    except (Busy, ExportRefused, SourceBlocked, FetchError, FileNotFoundError, OSError) as exc:
        print(f"umamap: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if isinstance(result, dict) and result.get("status") == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
