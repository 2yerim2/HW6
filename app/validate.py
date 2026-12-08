"""LLM이 돌려준 항목을 원문과 대조해 검증한다. (순수 로직)

LLM의 말은 믿지 않는다. 원문에 그대로 있는 근거 문장과, 그 문장 속 날짜가
마감일과 일치하는 항목만 남긴다.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime

from app.deadlines import Deadline, find_dues, parse_due

REQUIRED = ("course", "title", "due")


def _norm(text: str) -> str:
    return " ".join(text.split())


def check_item(item: object, notice: str, now: datetime) -> tuple[Deadline | None, str | None]:
    if not isinstance(item, dict):
        return None, "missing_field"
    for field in REQUIRED:
        value = item.get(field)
        if not isinstance(value, str) or not value.strip():
            return None, "missing_field"

    quote = item.get("quote")
    if not isinstance(quote, str) or not quote.strip() or _norm(quote) not in _norm(notice):
        return None, "no_evidence"

    due = parse_due(item["due"], now)
    if due is None:
        return None, "bad_date"
    # 근거 문장 속 날짜 중 하나와 연·월·일이 같아야 하고, 그 날짜에 시각이 적혀 있으면 시·분도 같아야 한다.
    for candidate, has_time in find_dues(quote, now):
        if candidate.date() == due.date() and (
            not has_time or (candidate.hour, candidate.minute) == (due.hour, due.minute)
        ):
            break
    else:
        return None, "date_mismatch"
    if has_time:
        due = candidate  # 원문의 시각(초 포함)을 쓴다
    elif "자정" in quote and (due.hour, due.minute) == (0, 0):
        due = due.replace(hour=23, minute=59, second=59)

    return Deadline(item["course"].strip(), item["title"].strip(), due, _norm(quote)), None


def validate_items(items: list, notice: str, now: datetime) -> tuple[list[Deadline], dict[str, int]]:
    kept: list[Deadline] = []
    reasons: Counter[str] = Counter()
    for item in items:
        deadline, reason = check_item(item, notice, now)
        if deadline is None:
            reasons[reason] += 1
        else:
            kept.append(deadline)
    return kept, dict(reasons)
