"""e-campus(Canvas) 과제 JSON을 마감 항목으로 바꾼다. (순수 로직)

Canvas는 마감 시각(due_at)을 UTC ISO 문자열로 준다. 앱은 한국 시간(시간대 정보 없는 값)을 쓴다.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from app.deadlines import Deadline

KST = timezone(timedelta(hours=9))
DONE_STATES = {"submitted", "graded", "pending_review"}


@dataclass(frozen=True)
class ExternalItem:
    external_id: str  # "canvas:<과제 id>" — 다시 동기화해도 같은 항목으로 알아보는 키
    deadline: Deadline


def _to_kst(due_at: str) -> datetime:
    dt = datetime.fromisoformat(due_at.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError("due_at without timezone")
    return dt.astimezone(KST).replace(tzinfo=None)


def assignments_to_items(course: str, assignments: list) -> tuple[list[ExternalItem], dict[str, int]]:
    items: list[ExternalItem] = []
    skipped: Counter[str] = Counter()
    for a in assignments:
        if not isinstance(a, dict) or a.get("id") is None or not isinstance(a.get("name"), str):
            skipped["bad_data"] += 1
            continue
        if a.get("published") is False:
            skipped["unpublished"] += 1
            continue
        sub = a.get("submission") or {}
        if sub.get("workflow_state") in DONE_STATES:
            skipped["submitted"] += 1
            continue
        if not a.get("due_at"):
            skipped["no_due"] += 1
            continue
        try:
            due = _to_kst(a["due_at"])
        except (ValueError, TypeError, AttributeError):
            skipped["bad_data"] += 1
            continue
        deadline = Deadline(course.strip(), a["name"].strip(), due, a.get("html_url") or "")
        items.append(ExternalItem(f"canvas:{a['id']}", deadline))
    return items, dict(skipped)
