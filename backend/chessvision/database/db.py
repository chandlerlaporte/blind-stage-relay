"""SQLite connection management, migrations and backups."""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from importlib import resources
from pathlib import Path
from typing import Any, Iterator

log = logging.getLogger(__name__)

SCHEMA_VERSION = "1"


class Database:
    """Thin thread-safe wrapper around a single SQLite connection.

    The backend is a single-user local service, so one serialized connection in
    WAL mode is simple and fast enough; every public method holds the lock.
    """

    def __init__(self, path: Path | str):
        self.path = Path(path) if str(path) != ":memory:" else path
        self._lock = threading.RLock()
        if isinstance(self.path, Path):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        if isinstance(self.path, Path):
            self._conn.execute("PRAGMA journal_mode = WAL")
            self._conn.execute("PRAGMA synchronous = NORMAL")
        self.migrate()

    # -- lifecycle -----------------------------------------------------------------
    def migrate(self) -> None:
        sql = resources.files("chessvision.database").joinpath("schema.sql").read_text("utf-8")
        with self._lock:
            self._conn.executescript(sql)
            self._conn.execute(
                "INSERT INTO schema_meta(key, value) VALUES('version', ?) "
                "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (SCHEMA_VERSION,),
            )

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.execute("PRAGMA optimize")
            except sqlite3.Error:
                pass
            self._conn.close()

    def integrity_ok(self) -> bool:
        with self._lock:
            row = self._conn.execute("PRAGMA quick_check").fetchone()
            return bool(row) and row[0] == "ok"

    # -- query helpers --------------------------------------------------------------
    def execute(self, sql: str, params: tuple | dict = ()) -> sqlite3.Cursor:
        with self._lock:
            return self._conn.execute(sql, params)

    def fetchone(self, sql: str, params: tuple | dict = ()) -> sqlite3.Row | None:
        with self._lock:
            return self._conn.execute(sql, params).fetchone()

    def fetchall(self, sql: str, params: tuple | dict = ()) -> list[sqlite3.Row]:
        with self._lock:
            return self._conn.execute(sql, params).fetchall()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            self._conn.execute("BEGIN")
            try:
                yield self._conn
            except BaseException:
                self._conn.execute("ROLLBACK")
                raise
            else:
                self._conn.execute("COMMIT")

    # -- backups -------------------------------------------------------------------
    def backup_to(self, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self._lock:
            target = sqlite3.connect(str(dest))
            try:
                self._conn.backup(target)
            finally:
                target.close()
        return dest

    def rotate_backup(self, backup_dir: Path, keep: int = 7) -> Path | None:
        """Create a timestamped backup and keep only the newest ``keep`` files."""
        if not isinstance(self.path, Path):
            return None
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        dest = backup_dir / f"chessvision-{stamp}.sqlite3"
        self.backup_to(dest)
        backups = sorted(backup_dir.glob("chessvision-*.sqlite3"))
        for old in backups[:-keep]:
            try:
                old.unlink()
            except OSError:
                log.warning("Could not remove old backup %s", old)
        return dest

    def last_backup_age_hours(self, backup_dir: Path) -> float | None:
        backups = sorted(backup_dir.glob("chessvision-*.sqlite3"))
        if not backups:
            return None
        age = datetime.now().timestamp() - backups[-1].stat().st_mtime
        return age / 3600.0


def dumps(obj: Any) -> str:
    """Deterministic JSON encoding (sorted keys) used for hashing and storage."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
