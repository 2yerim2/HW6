"""LLM 없이 규칙(정규식)으로 마감 항목을 뽑는다. (순수 로직)

LLM 키가 없거나, 호출이 실패하거나, 응답이 쓸모없을 때 서비스가 계속 동작하게 한다.
"""
from __future__ import annotations

import re
from datetime import datetime

from app.deadlines import Deadline, parse_due

HEADER = re.compile(r"^\[([^\]]+)\]\s*(.*)$")
DATE_TEXT = re.compile(r"(\d{4}\s*[-./년]\s*)?\d{1,2}\s*(?:/|월)\s*\d{1,2}\s*일?")
TIME_TEXT = re.compile(r"(오전|오후)?\s*\d{1,2}\s*(?::\d{2}(?::\d{2})?|시(\s*\d{1,2}\s*분)?)")
NOISE = re.compile(r"\([^)]*\)|\bdue( date)?( to)?\b|마감|까지", re.IGNORECASE)
BULLET = "•·-*~:, ."


def _clean_title(text: str) -> str:
    text = DATE_TEXT.sub(" ", text)
    text = TIME_TEXT.sub(" ", text)
    text = NOISE.sub(" ", text)
    return " ".join(text.split()).strip(BULLET)


def extract_by_rules(notice: str, now: datetime) -> list[Deadline]:
    results: list[Deadline] = []
    course, header_title = "미분류", ""
    for raw in notice.splitlines():
        line = raw.strip()
        if not line:
            continue
        body = line.lstrip(BULLET)
        line_course = None
        m = HEADER.match(body)
        if m:
            line_course, body = m.group(1).strip(), m.group(2)
            course, header_title = line_course, _clean_title(body)
        due = parse_due(body, now)
        if due is None:
            continue
        title = _clean_title(body) or header_title or "과제"
        results.append(Deadline(line_course or course, title, due, line))
    return results
