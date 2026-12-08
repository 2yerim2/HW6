"""SQLite 저장소. Docker에서는 /data 볼륨에 두어 재배포 후에도 유지한다."""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime

from app.deadlines import Deadline

SCHEMA = """
CREATE TABLE IF NOT EXISTS deadlines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    course TEXT NOT NULL,
    title TEXT NOT NULL,
    due TEXT NOT NULL,
    quote TEXT NOT NULL DEFAULT '',
    source TEXT NOT NULL,
    match_key TEXT NOT NULL UNIQUE
)
"""


def _match_key(d: Deadline) -> str:
    norm = lambda s: " ".join(s.split()).lower()  # noqa: E731
    return f"{norm(d.course)}|{norm(d.title)}"


class Store:
    def __init__(self, path: str):
        self.path = path
        folder = os.path.dirname(path)
        if folder:
            os.makedirs(folder, exist_ok=True)
        with self._conn() as c:
            c.execute(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        return conn

    def ping(self) -> bool:
        try:
            with self._conn() as c:
                c.execute("SELECT 1")
            return True
        except sqlite3.Error:
            return False

    def add(self, items: list[Deadline], source: str) -> int:
        """새 항목 수를 돌려준다. 같은 과목·과제명은 더 늦은 마감으로만 갱신한다."""
        added = 0
        with self._conn() as c:
            for d in items:
                key = _match_key(d)
                row = c.execute("SELECT id, due FROM deadlines WHERE match_key = ?", (key,)).fetchone()
                if row is None:
                    c.execute(
                        "INSERT INTO deadlines (course, title, due, quote, source, match_key) VALUES (?,?,?,?,?,?)",
                        (d.course, d.title, d.due.isoformat(), d.quote, source, key),
                    )
                    added += 1
                elif d.due > datetime.fromisoformat(row["due"]):
                    c.execute(
                        "UPDATE deadlines SET due = ?, quote = ?, source = ? WHERE id = ?",
                        (d.due.isoformat(), d.quote, source, row["id"]),
                    )
        return added

    def all(self) -> list[tuple[int, Deadline, str]]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM deadlines").fetchall()
        return [
            (r["id"], Deadline(r["course"], r["title"], datetime.fromisoformat(r["due"]), r["quote"]), r["source"])
            for r in rows
        ]

    def delete(self, item_id: int) -> bool:
        with self._conn() as c:
            return c.execute("DELETE FROM deadlines WHERE id = ?", (item_id,)).rowcount > 0
