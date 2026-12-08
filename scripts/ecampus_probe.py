"""e-campus(Canvas) API 응답 모양을 확인하는 1회용 스크립트.

토큰은 환경변수 ECAMPUS_TOKEN에서만 읽고, 화면이나 파일에 남기지 않는다.
결과는 앱이 쓰는 필드만 골라 data/ecampus_sample.json에 저장한다 (data/는 git에 올라가지 않음).

사용법 (PowerShell):
    $env:ECAMPUS_BASE_URL = "https://<e-campus 주소>"
    $env:ECAMPUS_TOKEN = Read-Host "token"      # 화면에 남지 않게 입력
    python scripts/ecampus_probe.py
"""
from __future__ import annotations

import json
import os
import sys

import httpx

COURSE_KEYS = ("id", "name", "course_code")
ASSIGNMENT_KEYS = (
    "id", "name", "due_at", "lock_at", "unlock_at", "html_url", "course_id",
    "has_submitted_submissions", "published", "workflow_state",
)
SUBMISSION_KEYS = ("workflow_state", "submitted_at", "missing", "late")


def get_all(client: httpx.Client, url: str, params: dict | None = None) -> list:
    items: list = []
    while url:
        r = client.get(url, params=params)
        print(f"GET {r.request.url.path} -> {r.status_code}")
        r.raise_for_status()
        items += r.json()
        url, params = r.links.get("next", {}).get("url"), None
    return items


def main() -> int:
    base = os.environ.get("ECAMPUS_BASE_URL", "").rstrip("/")
    token = os.environ.get("ECAMPUS_TOKEN", "").strip()
    if not base or not token:
        print("ECAMPUS_BASE_URL과 ECAMPUS_TOKEN 환경변수를 먼저 설정하세요.")
        return 1

    with httpx.Client(base_url=base, headers={"Authorization": f"Bearer {token}"}, timeout=20) as client:
        try:
            courses = get_all(client, "/api/v1/courses", {"enrollment_state": "active", "per_page": 50})
        except httpx.HTTPStatusError as e:
            print(f"과목 목록 요청 실패: HTTP {e.response.status_code} {e.response.text[:200]}")
            return 1

        sample = {"base_url": base, "courses": []}
        for c in courses:
            course = {k: c.get(k) for k in COURSE_KEYS}
            try:
                raw = get_all(
                    client,
                    f"/api/v1/courses/{c['id']}/assignments",
                    {"include[]": "submission", "per_page": 50, "order_by": "due_at"},
                )
            except httpx.HTTPStatusError as e:
                course["assignments_error"] = e.response.status_code
                sample["courses"].append(course)
                continue
            course["assignments"] = []
            for a in raw:
                item = {k: a.get(k) for k in ASSIGNMENT_KEYS}
                sub = a.get("submission") or {}
                item["submission"] = {k: sub.get(k) for k in SUBMISSION_KEYS} if sub else None
                course["assignments"].append(item)
            sample["courses"].append(course)

    os.makedirs("data", exist_ok=True)
    with open("data/ecampus_sample.json", "w", encoding="utf-8") as f:
        json.dump(sample, f, ensure_ascii=False, indent=2)

    n = sum(len(c.get("assignments", [])) for c in sample["courses"])
    with_due = sum(1 for c in sample["courses"] for a in c.get("assignments", []) if a["due_at"])
    print(f"과목 {len(sample['courses'])}개, 과제 {n}개 (마감 있음 {with_due}개) → data/ecampus_sample.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
