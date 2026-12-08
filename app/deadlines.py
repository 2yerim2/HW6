"""마감일 순수 로직: 파싱, 상태 판정, 정렬, 중복 병합.

DB, 네트워크, 현재 시각에 의존하지 않는다. 현재 시각은 항상 `now` 인자로 받는다.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta

URGENT = timedelta(hours=24)
SOON = timedelta(hours=72)
ROLLOVER = timedelta(days=183)

FULL_DATE = re.compile(r"(\d{4})\s*[-./년]\s*(\d{1,2})\s*[-./월]\s*(\d{1,2})")
MONTH_DAY = re.compile(r"(?<![\d/])(\d{1,2})\s*(?:/|월\s*)(\d{1,2})(?![\d/])")
CLOCK = re.compile(r"(오전|오후)?\s*(\d{1,2}):(\d{2})(?::(\d{2}))?")
KOREAN_HOUR = re.compile(r"(오전|오후)?\s*(\d{1,2})\s*시(?!간)(?:\s*(\d{1,2})\s*분)?")


@dataclass(frozen=True)
class Deadline:
    course: str
    title: str
    due: datetime
    quote: str = ""


def status(due: datetime, now: datetime) -> str:
    left = due - now
    if left < timedelta(0):
        return "지남"
    if left <= URGENT:
        return "긴급"
    if left <= SOON:
        return "임박"
    return "여유"


def sort_deadlines(items: list[Deadline]) -> list[Deadline]:
    return sorted(items, key=lambda d: (d.due, d.course, d.title))


def _key(d: Deadline) -> tuple[str, str]:
    return (" ".join(d.course.split()).lower(), " ".join(d.title.split()).lower())


def merge_duplicates(items: list[Deadline]) -> list[Deadline]:
    kept: dict[tuple[str, str], Deadline] = {}
    for d in items:
        k = _key(d)
        if k not in kept or d.due > kept[k].due:
            kept[k] = d
    return list(kept.values())


def _apply_ampm(ampm: str | None, hour: int) -> int:
    if ampm == "오후" and hour < 12:
        return hour + 12
    if ampm == "오전" and hour == 12:
        return 0
    return hour


def _time_in(text: str) -> tuple[int, int, int] | None:
    m = CLOCK.search(text)
    if m:
        return _apply_ampm(m.group(1), int(m.group(2))), int(m.group(3)), int(m.group(4) or 0)
    m = KOREAN_HOUR.search(text)
    if m:
        return _apply_ampm(m.group(1), int(m.group(2))), int(m.group(3) or 0), 0
    return None


def find_month_days(text: str) -> list[tuple[int, int]]:
    """텍스트에 나오는 (월, 일)을 모두 찾는다. 검증용."""
    found = [(int(m.group(2)), int(m.group(3))) for m in FULL_DATE.finditer(text)]
    stripped = FULL_DATE.sub(" ", text)
    found += [(int(m.group(1)), int(m.group(2))) for m in MONTH_DAY.finditer(stripped)]
    return found


def _date_matches(text: str) -> list[tuple[int, int, int | None, int, int]]:
    """(시작, 끝, 연도 또는 None, 월, 일)을 텍스트 순서대로 돌려준다."""
    found = [(m.start(), m.end(), int(m.group(1)), int(m.group(2)), int(m.group(3))) for m in FULL_DATE.finditer(text)]
    blanked = FULL_DATE.sub(lambda m: " " * len(m.group(0)), text)
    found += [(m.start(), m.end(), None, int(m.group(1)), int(m.group(2))) for m in MONTH_DAY.finditer(blanked)]
    return sorted(found)


def find_dues(text: str, now: datetime) -> list[tuple[datetime, bool]]:
    """텍스트 속 모든 마감 후보를 (일시, 시각이 적혀 있었는지) 목록으로 돌려준다.

    각 날짜의 시각은 그 날짜 뒤부터 다음 날짜 앞까지에서만 찾는다.
    """
    matches = _date_matches(text)
    dues: list[tuple[datetime, bool]] = []
    for i, (_, end, year, month, day) in enumerate(matches):
        stop = matches[i + 1][0] if i + 1 < len(matches) else len(text)
        clock = _time_in(text[end:stop])
        hour, minute, second = clock or (23, 59, 0)
        try:
            due = datetime(year or now.year, month, day, hour, minute, second)
        except ValueError:
            continue
        if year is None and due < now - ROLLOVER:
            try:
                due = due.replace(year=due.year + 1)
            except ValueError:  # 2/29 → 윤년이 아닌 다음 해
                continue
        dues.append((due, clock is not None))
    return dues


def parse_due(text: str, now: datetime) -> datetime | None:
    dues = find_dues(text, now)
    return dues[0][0] if dues else None
