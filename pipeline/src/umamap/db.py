"""SQLite connection, numbered migrations and backups."""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path

from .config import Config

BACKUPS_KEPT = 14
BEFORE_REELS = "-before-reels"  # the last database with articles and long videos: never rotated away


def connect(cfg: Config) -> sqlite3.Connection:
    cfg.work_dir.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(cfg.db_path, isolation_level=None, timeout=30)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    done, waiting = pending(db, cfg.migrations_dir)
    if waiting:
        if done:
            backup(cfg, db, f"-before-{waiting[0].stem}")
        migrate(db, cfg.migrations_dir)
    return db


def pending(db: sqlite3.Connection, folder: Path) -> tuple[set[str], list[Path]]:
    """Applied versions, and the migration files still to apply."""
    db.execute("CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT)")
    done = {r[0] for r in db.execute("SELECT version FROM schema_migrations")}
    files = sorted(p for p in folder.glob("*.sql") if re.match(r"\d{4}_", p.name))
    return done, [p for p in files if p.stem not in done]


def migrate(db: sqlite3.Connection, folder: Path) -> list[str]:
    applied = []
    for path in pending(db, folder)[1]:
        if "'" in path.stem:
            raise ValueError(f"unsafe migration name: {path.name}")
        body = path.read_text(encoding="utf-8")
        record = f"INSERT INTO schema_migrations VALUES ('{path.stem}', datetime('now'));"  # noqa: S608
        try:
            db.executescript(f"BEGIN;\n{body}\n{record}\nCOMMIT;")
        except sqlite3.Error:
            if db.in_transaction:
                db.execute("ROLLBACK")
            raise
        applied.append(path.stem)
    return applied


class transaction:
    """All-or-nothing write, usable inside another transaction."""

    def __init__(self, db: sqlite3.Connection):
        self.db = db

    def __enter__(self) -> sqlite3.Connection:
        self.nested = self.db.in_transaction
        self.db.execute("SAVEPOINT tx" if self.nested else "BEGIN IMMEDIATE")
        return self.db

    def __exit__(self, exc_type, exc, tb) -> None:
        if self.nested:
            if exc_type:
                self.db.execute("ROLLBACK TO tx")
            self.db.execute("RELEASE tx")
        else:
            self.db.execute("ROLLBACK" if exc_type else "COMMIT")


def backup(cfg: Config, db: sqlite3.Connection, label: str = "") -> Path:
    cfg.backups_dir.mkdir(parents=True, exist_ok=True)
    stamp = cfg.now().strftime("%Y%m%dT%H%M%SZ")
    target = cfg.backups_dir / f"umamap-{stamp}{label}.sqlite3"
    partial = target.with_suffix(".partial")
    dest = sqlite3.connect(partial)
    try:
        db.backup(dest)
        # Copies are kept for longer than the 30 days that YouTube allows for its data. A refresh fills it in again.
        if dest.execute("SELECT 1 FROM sqlite_master WHERE name = 'reel_popularity'").fetchone():
            dest.execute("DELETE FROM reel_popularity")
            dest.execute("UPDATE posts SET title = NULL, metadata_checked_at = NULL WHERE platform = 'youtube'")
            dest.execute("UPDATE creators SET name = NULL, metadata_checked_at = NULL WHERE platform = 'youtube'")
            dest.commit()
    finally:
        dest.close()
    partial.replace(target)
    old = sorted(p for p in cfg.backups_dir.glob("umamap-*.sqlite3") if BEFORE_REELS not in p.name)[:-BACKUPS_KEPT]
    for path in old:
        path.unlink()
    return target
