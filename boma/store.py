"""What Boma remembers between restarts: the log, approvals, the chat and a few settings."""

from __future__ import annotations

import json
import secrets
import sqlite3
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS log (id INTEGER PRIMARY KEY, at REAL, who TEXT, what TEXT, result TEXT);
CREATE TABLE IF NOT EXISTS chat (id INTEGER PRIMARY KEY, at REAL, role TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS approvals (
  id TEXT PRIMARY KEY, kind TEXT, title TEXT, lines TEXT, payload TEXT, who TEXT,
  created REAL, expires REAL, status TEXT, result TEXT);
"""


@dataclass(frozen=True)
class Approval:
    id: str
    kind: str
    title: str
    lines: list[str]
    payload: dict[str, Any]
    who: str
    created: float
    expires: float
    status: str
    result: str

    def as_dict(self) -> dict[str, Any]:
        """For the web page. The payload stays on the server."""
        return {k: v for k, v in asdict(self).items() if k != "payload"}


class Store:
    def __init__(self, path: str | Path, keep: int = 5000) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self._keep = keep
        self._db = sqlite3.connect(path, isolation_level=None, timeout=5)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def recover(self) -> None:
        """Call once at start-up: anything mid-flight when Boma stopped did not finish cleanly."""
        self._db.execute("UPDATE approvals SET status='failed', result=? WHERE status='working'",
                         ("Boma restarted before this finished. Check the device.",))

    def close(self) -> None:
        self._db.close()

    # --- log and chat -------------------------------------------------

    def _add(self, table: str, columns: str, values: tuple[Any, ...]) -> None:
        marks = ",".join("?" * len(values))
        row = self._db.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", values).lastrowid or 0
        if row % 10 == 0:
            self._db.execute(f"DELETE FROM {table} WHERE id <= ?", (row - self._keep,))

    def log(self, who: str, what: str, result: str) -> None:
        self._add("log", "at,who,what,result", (time.time(), who, what, result))

    def entries(self, limit: int = 200) -> list[dict[str, Any]]:
        return [dict(r) for r in self._db.execute("SELECT * FROM log ORDER BY id DESC LIMIT ?", (limit,))]

    def say(self, role: str, text: str) -> None:
        self._add("chat", "at,role,text", (time.time(), role, text))

    def transcript(self, limit: int = 100) -> list[dict[str, Any]]:
        rows = self._db.execute("SELECT * FROM chat ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [dict(r) for r in reversed(rows)]

    # --- settings -----------------------------------------------------

    def get(self, key: str, default: Any = None) -> Any:
        row = self._db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def set(self, key: str, value: Any) -> None:
        self._db.execute("INSERT INTO settings VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                         (key, json.dumps(value)))

    # --- approvals ----------------------------------------------------

    @staticmethod
    def _approval(row: sqlite3.Row) -> Approval:
        return Approval(**{**dict(row), "lines": json.loads(row["lines"]), "payload": json.loads(row["payload"])})

    def add_approval(self, kind: str, title: str, lines: list[str], payload: dict[str, Any], ttl: float,
                     who: str = "") -> Approval:
        now, approval_id = time.time(), secrets.token_urlsafe(12)
        self._db.execute("INSERT INTO approvals VALUES (?,?,?,?,?,?,?,?,?,?)",
                         (approval_id, kind, title, json.dumps(lines), json.dumps(payload), who, now, now + ttl,
                          "waiting", ""))
        return self.approval(approval_id)  # type: ignore[return-value]

    def approval(self, approval_id: str) -> Approval | None:
        row = self._db.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
        return self._approval(row) if row else None

    def waiting(self) -> list[Approval]:
        rows = self._db.execute("SELECT * FROM approvals WHERE status='waiting' AND expires>? ORDER BY created",
                                (time.time(),))
        return [self._approval(r) for r in rows]

    def claim(self, approval_id: str) -> Approval | None:
        """Take an approval so it can be acted on. Only one caller ever gets it."""
        taken = self._db.execute("UPDATE approvals SET status='working' WHERE id=? AND status='waiting' AND expires>?",
                                 (approval_id, time.time())).rowcount
        return self.approval(approval_id) if taken == 1 else None

    def finish(self, approval_id: str, status: str, result: str) -> Approval:
        self._db.execute("UPDATE approvals SET status=?, result=? WHERE id=?", (status, result, approval_id))
        return self.approval(approval_id)  # type: ignore[return-value]

    def expire(self) -> list[Approval]:
        """Close every approval whose time has run out, returning them once."""
        rows = self._db.execute(
            "UPDATE approvals SET status='expired', result='Nobody answered in time' "
            "WHERE status='waiting' AND expires<=? RETURNING *", (time.time(),)).fetchall()
        return [self._approval(r) for r in rows]
