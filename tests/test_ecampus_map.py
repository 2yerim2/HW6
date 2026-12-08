"""e-campus(Canvas) 과제 JSON → 마감 항목 변환 규칙. 데이터는 Canvas 형식을 흉내 낸 가짜 값이다."""
from datetime import datetime

from app.ecampus_map import assignments_to_items


def assignment(**over):
    a = {
        "id": 101,
        "name": "Homework 6",
        "due_at": "2026-12-09T14:59:59Z",
        "html_url": "https://ecampus.example/courses/7/assignments/101",
        "published": True,
        "submission": {"workflow_state": "unsubmitted", "submitted_at": None},
    }
    a.update(over)
    return a


def test_due_at_in_utc_becomes_korea_time():
    items, skipped = assignments_to_items("오픈소스SW", [assignment()])
    assert len(items) == 1
    d = items[0].deadline
    assert d.course == "오픈소스SW"
    assert d.title == "Homework 6"
    assert d.due == datetime(2026, 12, 9, 23, 59, 59)
    assert d.quote == "https://ecampus.example/courses/7/assignments/101"
    assert items[0].external_id == "canvas:101"
    assert skipped == {}


def test_offset_timestamp_is_converted_too():
    items, _ = assignments_to_items("x", [assignment(due_at="2026-12-09T23:59:59+09:00")])
    assert items[0].deadline.due == datetime(2026, 12, 9, 23, 59, 59)


def test_assignment_without_due_is_skipped():
    items, skipped = assignments_to_items("x", [assignment(due_at=None)])
    assert items == []
    assert skipped == {"no_due": 1}


def test_submitted_or_graded_assignment_is_skipped():
    done = [
        assignment(id=1, submission={"workflow_state": "submitted", "submitted_at": "2026-12-01T00:00:00Z"}),
        assignment(id=2, submission={"workflow_state": "graded", "submitted_at": "2026-12-01T00:00:00Z"}),
    ]
    items, skipped = assignments_to_items("x", done)
    assert items == []
    assert skipped == {"submitted": 2}


def test_missing_submission_info_counts_as_not_submitted():
    items, _ = assignments_to_items("x", [assignment(submission=None)])
    assert len(items) == 1


def test_unpublished_assignment_is_skipped():
    items, skipped = assignments_to_items("x", [assignment(published=False)])
    assert skipped == {"unpublished": 1}


def test_broken_due_at_is_skipped_not_crash():
    items, skipped = assignments_to_items("x", [assignment(due_at="내일"), assignment(name=None)])
    assert items == []
    assert skipped == {"bad_data": 2}
