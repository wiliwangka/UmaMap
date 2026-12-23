"""Paths and settings. Secrets come from the environment only."""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

PIPELINE_DIR = Path(__file__).resolve().parents[2]
PROJECT_DIR = PIPELINE_DIR.parent


def utc_now() -> datetime:
    return datetime.now(UTC).replace(microsecond=0)


@dataclass
class Config:
    project_dir: Path = PROJECT_DIR
    pipeline_dir: Path = PIPELINE_DIR
    env: Mapping[str, str] = field(default_factory=lambda: dict(os.environ))
    now: Callable[[], datetime] = utc_now
    # Only tests set this. There is deliberately no flag or environment variable for it.
    allow_fixtures: bool = False

    @property
    def data_dir(self) -> Path:
        return self.project_dir / "data"

    @property
    def work_dir(self) -> Path:
        return self.data_dir / "work"

    @property
    def db_path(self) -> Path:
        return self.work_dir / "umamap.sqlite3"

    @property
    def lock_path(self) -> Path:
        return self.work_dir / "umamap.lock"

    @property
    def gsi_cache_path(self) -> Path:
        return self.work_dir / "gsi_cache.json"

    @property
    def osm_dir(self) -> Path:
        return self.work_dir / "osm"

    @property
    def backups_dir(self) -> Path:
        return self.data_dir / "backups"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    @property
    def inputs_dir(self) -> Path:
        return self.data_dir / "inputs"

    @property
    def submissions_dir(self) -> Path:
        # Private: submissions may contain personal data, so they stay in the git-ignored folder.
        return self.work_dir / "user_submissions"

    @property
    def seeds_dir(self) -> Path:
        return self.pipeline_dir / "seeds"

    @property
    def migrations_dir(self) -> Path:
        return self.pipeline_dir / "migrations"

    @property
    def public_dir(self) -> Path:
        return self.project_dir / "web" / "public" / "data"

    @property
    def dataset_path(self) -> Path:
        return self.public_dir / "umamap.json"

    @property
    def schema_path(self) -> Path:
        return self.public_dir / "umamap.schema.json"

    def now_iso(self) -> str:
        return self.now().isoformat().replace("+00:00", "Z")

    def int_env(self, name: str, default: int) -> int:
        raw = self.env.get(name, "").strip()
        return int(raw) if raw else default


def json_files(folder: Path) -> list[Path]:
    """JSON files in a folder, ignoring the ._* files macOS creates on exFAT."""
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob("*.json") if not p.name.startswith("._"))
