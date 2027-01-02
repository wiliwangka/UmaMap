"""The whole pipeline run: lock, backup, ingest, metadata refresh, resolve, export, report."""

from __future__ import annotations

import fcntl
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from . import adapters, channels, osm
from . import db as database
from .config import Config
from .export import ExportRefused, export, read_current
from .extract import choose
from .gsi import Gsi
from .http import FetchError, Http
from .oembed import refresh_youtube
from .popularity import forget_old
from .report import write_report
from .resolve import Resolver, Summary
from .shorts import purge


class Busy(Exception):
    pass


@contextmanager
def lock(cfg: Config):
    """Only one run or review decision at a time. The OS releases the lock if the process dies."""
    cfg.work_dir.mkdir(parents=True, exist_ok=True)
    with open(cfg.lock_path, "w") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise Busy("another umamap run is in progress") from exc
        yield


class JsonLog:
    def __init__(self, cfg: Config):
        self.cfg = cfg
        cfg.logs_dir.mkdir(parents=True, exist_ok=True)
        self.path: Path = cfg.logs_dir / f"umamap-{cfg.now().date().isoformat()}.jsonl"

    def __call__(self, event: str, **fields) -> None:
        line = json.dumps({"at": self.cfg.now_iso(), "event": event, **fields}, ensure_ascii=False, default=str)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def ingest(db: sqlite3.Connection, cfg: Config, http: Http, log, only=None) -> list[dict]:
    ctx = adapters.Context(cfg, db, http, choose(cfg, http))
    return adapters.run_all(ctx, only if only is not None else adapters.registry(), log)


def resolve(db: sqlite3.Connection, cfg: Config, http: Http | None, log) -> Summary:
    """`http=None` works offline from the GSI cache."""
    places = osm.load(cfg.osm_dir)
    gsi = Gsi(cfg.gsi_cache_path, http, cfg.now_iso)
    current = read_current(cfg) or {}
    added = {b["id"]: b["addedAt"] for b in current.get("branches", [])}
    summary = Resolver(db, places, gsi, cfg.now_iso(), added).run()
    if gsi.error:
        log("gsi_error", detail=gsi.error)
    log("resolve", **summary.as_dict())
    return summary


def run(cfg: Config, http: Http, force: bool = False, only=None) -> dict:
    """Returns the job summary. Status: ok, partial (a source had a problem) or failed."""
    with lock(cfg):
        log = JsonLog(cfg)
        existed = cfg.db_path.exists()
        db = database.connect(cfg)
        try:
            if existed:
                log("backup", file=database.backup(cfg, db).name)
            job = db.execute(
                "INSERT INTO jobs(command, started_at, status) VALUES ('run', ?, 'running')", (cfg.now_iso(),)
            ).lastrowid
            log("start", job=job)
            out: dict = {"job": job, "status": "failed"}
            try:
                try:
                    purge(cfg)  # YouTube data may be kept for 30 days only, so this comes first
                    channels.purge(cfg)
                except FetchError as exc:
                    out["shorts"] = str(exc)
                forget_old(db, cfg)
                out["adapters"] = ingest(db, cfg, http, log, only)
                out["youtube_metadata"] = refresh_youtube(db, http, cfg)
                log("youtube_metadata", **out["youtube_metadata"])
                out["resolve"] = resolve(db, cfg, http, log).as_dict()
                out["export"] = export(db, cfg, force)
                log("export", **out["export"])
                troubled = any(a["status"] in ("failed", "blocked", "partial") for a in out["adapters"])
                out["status"] = "partial" if troubled or out["youtube_metadata"]["error"] or "shorts" in out else "ok"
            except ExportRefused as exc:
                out["error"] = f"export refused: {exc}"
            except Exception as exc:  # noqa: BLE001 - record the failure in the job, then report it
                out["error"] = f"{type(exc).__name__}: {exc}"
            db.execute(
                "UPDATE jobs SET finished_at = ?, status = ?, summary = ? WHERE id = ?",
                (cfg.now_iso(), out["status"], json.dumps(out, ensure_ascii=False), job),
            )
            out["report"] = str(write_report(db, cfg, out))
            log("finish", job=job, status=out["status"], error=out.get("error"))
            return out
        finally:
            db.close()
