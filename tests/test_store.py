"""저장소의 e-campus 항목 규칙: 과제 id로 알아보고, 완료한 과제는 다시 나타나지 않는다."""
import sqlite3
from datetime import datetime

from app.deadlines import Deadline
from app.ecampus_map import ExternalItem
from app.store import Store

DUE = datetime(2026, 12, 9, 23, 59, 59)


def ext(id, title="HW6", due=DUE, course="오픈소스SW"):
    return ExternalItem(f"canvas:{id}", Deadline(course, title, due, f"https://e/a/{id}"))


def test_new_external_items_are_added(tmp_path):
    store = Store(str(tmp_path / "a.db"))
    assert store.upsert_external([ext(1), ext(2, "HW7")]) == (2, 0)
    rows = store.all()
    assert {d.title for _, d, _ in rows} == {"HW6", "HW7"}
    assert {src for _, _, src in rows} == {"ecampus"}


def test_resync_does_not_duplicate(tmp_path):
    store = Store(str(tmp_path / "a.db"))
    store.upsert_external([ext(1)])
    assert store.upsert_external([ext(1)]) == (0, 0)
    assert len(store.all()) == 1


def test_changed_due_or_title_updates_the_row(tmp_path):
    store = Store(str(tmp_path / "a.db"))
    store.upsert_external([ext(1)])
    later = datetime(2026, 12, 11, 23, 59, 59)
    assert store.upsert_external([ext(1, "HW6 (연장)", later)]) == (0, 1)
    [(_, d, _)] = store.all()
    assert (d.title, d.due) == ("HW6 (연장)", later)


def test_completed_external_item_does_not_come_back(tmp_path):
    store = Store(str(tmp_path / "a.db"))
    store.upsert_external([ext(1)])
    [(item_id, _, _)] = store.all()
    assert store.delete(item_id)
    assert store.upsert_external([ext(1)]) == (0, 0)
    assert store.all() == []


def test_pasted_notice_with_same_title_does_not_clash(tmp_path):
    store = Store(str(tmp_path / "a.db"))
    store.add([Deadline("오픈소스SW", "HW6", DUE, "공지 문장")], "llm")
    store.upsert_external([ext(1)])
    assert len(store.all()) == 2


def test_old_database_is_migrated_and_keeps_rows(tmp_path):
    path = str(tmp_path / "old.db")
    with sqlite3.connect(path) as c:  # 이번 변경 전의 스키마
        c.execute(
            "CREATE TABLE deadlines (id INTEGER PRIMARY KEY AUTOINCREMENT, course TEXT NOT NULL, "
            "title TEXT NOT NULL, due TEXT NOT NULL, quote TEXT NOT NULL DEFAULT '', "
            "source TEXT NOT NULL, match_key TEXT NOT NULL UNIQUE)"
        )
        c.execute(
            "INSERT INTO deadlines (course, title, due, quote, source, match_key) "
            "VALUES ('자료구조', '퀴즈', '2026-12-15T18:00:00', 'q', 'llm', '자료구조|퀴즈')"
        )
    store = Store(path)
    assert [d.title for _, d, _ in store.all()] == ["퀴즈"]
    assert store.upsert_external([ext(1)]) == (1, 0)
    assert len(store.all()) == 2
