"""SQLite 저장소. Docker에서는 /data 볼륨에 두어 재배포 후에도 유지한다."""
from __future__ import annotations

import os
import sqlite3
from datetime import datetime

from app.deadlines import Deadline
from app.ecampus_map import ExternalItem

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

# 이전 버전 DB에도 안전하게 추가하는 열들 (재배포 후 기존 데이터를 그대로 쓰기 위해)
MIGRATIONS = {
    "external_id": "ALTER TABLE deadlines ADD COLUMN external_id TEXT",
    "done": "ALTER TABLE deadlines ADD COLUMN done INTEGER NOT NULL DEFAULT 0",
}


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
            columns = {r["name"] for r in c.execute("PRAGMA table_info(deadlines)")}
            for name, sql in MIGRATIONS.items():
                if name not in columns:
                    c.execute(sql)
            c.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_deadlines_external ON deadlines(external_id)")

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

    def upsert_external(self, items: list[ExternalItem]) -> tuple[int, int]:
        """e-campus 항목을 과제 id로 넣거나 갱신한다. (추가 수, 갱신 수)를 돌려준다.

        완료(삭제)한 항목은 done=1로 남아 있으므로 다시 동기화해도 나타나지 않는다.
        """
        added = updated = 0
        with self._conn() as c:
            for item in items:
                d = item.deadline
                row = c.execute(
                    "SELECT id, course, title, due, quote FROM deadlines WHERE external_id = ?", (item.external_id,)
                ).fetchone()
                values = (d.course, d.title, d.due.isoformat(), d.quote)
                if row is None:
                    c.execute(
                        "INSERT INTO deadlines (course, title, due, quote, source, match_key, external_id) "
                        "VALUES (?,?,?,?, 'ecampus', ?, ?)",
                        (*values, f"ext:{item.external_id}", item.external_id),
                    )
                    added += 1
                elif (row["course"], row["title"], row["due"], row["quote"]) != values:
                    c.execute(
                        "UPDATE deadlines SET course = ?, title = ?, due = ?, quote = ? WHERE id = ?",
                        (*values, row["id"]),
                    )
                    updated += 1
        return added, updated

    def all(self) -> list[tuple[int, Deadline, str]]:
        with self._conn() as c:
            rows = c.execute("SELECT * FROM deadlines WHERE done = 0").fetchall()
        return [
            (r["id"], Deadline(r["course"], r["title"], datetime.fromisoformat(r["due"]), r["quote"]), r["source"])
            for r in rows
        ]

    def delete(self, item_id: int) -> bool:
        """완료 처리. e-campus 항목은 다시 동기화돼도 나타나지 않도록 지우지 않고 done으로 표시한다."""
        with self._conn() as c:
            if c.execute(
                "UPDATE deadlines SET done = 1 WHERE id = ? AND external_id IS NOT NULL AND done = 0", (item_id,)
            ).rowcount:
                return True
            return c.execute(
                "DELETE FROM deadlines WHERE id = ? AND external_id IS NULL", (item_id,)
            ).rowcount > 0
