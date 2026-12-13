"""Local persistent state for the sync agent (SQLite).

Two things are stored:
- a hash cache so unchanged files are never re-read (fast rescans);
- a pending queue with retry timestamps/backoff for failed uploads/deletions.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from pathlib import Path
from typing import Optional

SCHEMA = """
PRAGMA journal_mode=WAL;
CREATE TABLE IF NOT EXISTS files (
    rel_path TEXT PRIMARY KEY,
    size INTEGER NOT NULL,
    mtime REAL NOT NULL,
    sha256 TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pending (
    key TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    rel_path TEXT NOT NULL,
    sha256 TEXT,
    move_from TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    next_at REAL NOT NULL DEFAULT 0,
    last_error TEXT,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT
);
"""


def _now_iso() -> str:
    from datetime import datetime

    return datetime.now().astimezone().isoformat(timespec="seconds")


class State:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(self.path), timeout=30, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self):
        with self._lock:
            self._conn.close()

    # ----- hash cache -------------------------------------------------
    def get_cached_sha(self, rel_path: str, size: int, mtime: float) -> Optional[str]:
        with self._lock:
            row = self._conn.execute(
                "SELECT sha256, size, mtime FROM files WHERE rel_path=?", (rel_path,)
            ).fetchone()
        if not row:
            return None
        if int(row["size"]) == int(size) and abs(float(row["mtime"]) - float(mtime)) < 0.000001:
            return row["sha256"]
        return None

    def set_file(self, rel_path: str, size: int, mtime: float, sha256: str):
        with self._lock:
            self._conn.execute(
                """INSERT INTO files(rel_path,size,mtime,sha256,updated_at) VALUES(?,?,?,?,?)
                   ON CONFLICT(rel_path) DO UPDATE SET
                     size=excluded.size, mtime=excluded.mtime, sha256=excluded.sha256, updated_at=excluded.updated_at""",
                (rel_path, int(size), float(mtime), sha256, _now_iso()),
            )
            self._conn.commit()

    def remove_file(self, rel_path: str):
        with self._lock:
            self._conn.execute("DELETE FROM files WHERE rel_path=?", (rel_path,))
            self._conn.commit()

    def all_files(self) -> list[str]:
        with self._lock:
            rows = self._conn.execute("SELECT rel_path FROM files").fetchall()
        return [row["rel_path"] for row in rows]

    # ----- retry queue ------------------------------------------------
    def get_pending(self, key: str):
        with self._lock:
            return self._conn.execute("SELECT * FROM pending WHERE key=?", (key,)).fetchone()

    def pending_count(self) -> int:
        with self._lock:
            return int(self._conn.execute("SELECT COUNT(*) FROM pending").fetchone()[0])

    def pending_items(self):
        with self._lock:
            return self._conn.execute("SELECT * FROM pending").fetchall()

    def can_attempt(self, key: str) -> bool:
        row = self.get_pending(key)
        return row is None or float(row["next_at"]) <= time.time()

    def record_failure(self, key: str, kind: str, rel_path: str, error: str,
                       sha256: str | None = None, move_from: str | None = None):
        with self._lock:
            row = self._conn.execute("SELECT attempts FROM pending WHERE key=?", (key,)).fetchone()
            attempts = (int(row["attempts"]) if row else 0) + 1
            delay = min(300.0, 5.0 * (2 ** min(attempts - 1, 6)))
            self._conn.execute(
                """INSERT INTO pending(key,kind,rel_path,sha256,move_from,attempts,next_at,last_error,updated_at)
                   VALUES(?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(key) DO UPDATE SET
                     kind=excluded.kind, rel_path=excluded.rel_path, sha256=excluded.sha256,
                     move_from=excluded.move_from, attempts=excluded.attempts,
                     next_at=excluded.next_at, last_error=excluded.last_error, updated_at=excluded.updated_at""",
                (key, kind, rel_path, sha256, move_from, attempts, time.time() + delay,
                 error[:1000], _now_iso()),
            )
            self._conn.commit()

    def clear_pending(self, key: str):
        with self._lock:
            self._conn.execute("DELETE FROM pending WHERE key=?", (key,))
            self._conn.execute("DELETE FROM pending WHERE key LIKE ?", (key + "|%",))
            self._conn.commit()

    def purge_pending_for(self, prefix: str):
        with self._lock:
            self._conn.execute("DELETE FROM pending WHERE key LIKE ?", (prefix + "%",))
            self._conn.commit()

    # ----- misc meta ---------------------------------------------------
    def set_meta(self, key: str, value: str):
        with self._lock:
            self._conn.execute(
                "INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )
            self._conn.commit()

    def get_meta(self, key: str, default: str = "") -> str:
        with self._lock:
            row = self._conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else default
