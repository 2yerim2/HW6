"""e-campus(Canvas) API 클라이언트.

네트워크 함수(get)를 주입받는다. 테스트는 가짜 get을 넣으므로 실제 e-campus를 부르지 않는다.
- 페이지가 여러 개면 Link: rel="next"를 따라가되, 최대 페이지 수를 넘지 않는다.
- 토큰 오류(401)와 네트워크 오류는 예외 대신 error로 알려 앱이 멈추지 않게 한다.
- 과목 하나를 볼 수 없어도(403/404) 나머지 과목은 계속 가져온다.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Callable, Mapping, Protocol

import httpx

from app.ecampus_map import ExternalItem, assignments_to_items


class Response(Protocol):
    status_code: int
    links: dict

    def json(self): ...


Get = Callable[..., Response]


class HttpError(Exception):
    def __init__(self, status: int):
        super().__init__(status)
        self.status = status


@dataclass
class SyncResult:
    items: list[ExternalItem] = field(default_factory=list)
    skipped: dict[str, int] = field(default_factory=dict)
    courses: int = 0
    error: str | None = None  # None | "token_invalid" | "http_<code>" | "network"


class EcampusClient:
    def __init__(self, get: Get, max_pages: int = 50):
        self.get = get
        self.max_pages = max_pages

    def __repr__(self) -> str:
        return f"EcampusClient(get={self.get!r})"

    def _get_all(self, url: str, params: dict | None) -> list:
        items: list = []
        for _ in range(self.max_pages):
            resp = self.get(url, params=params)
            if resp.status_code >= 400:
                raise HttpError(resp.status_code)
            data = resp.json()
            if isinstance(data, list):
                items += data
            url = (resp.links.get("next") or {}).get("url")
            params = None  # next 링크에 쿼리가 이미 들어 있다
            if not url:
                break
        return items

    def fetch(self) -> SyncResult:
        result = SyncResult()
        skipped: Counter[str] = Counter()
        try:
            courses = self._get_all("/api/v1/courses", {"enrollment_state": "active", "per_page": 50})
        except HttpError as e:
            result.error = "token_invalid" if e.status == 401 else f"http_{e.status}"
            return result
        except Exception:  # 타임아웃, 연결 실패 등
            result.error = "network"
            return result

        result.courses = len(courses)
        for course in courses:
            if not isinstance(course, dict) or course.get("id") is None:
                continue
            try:
                raw = self._get_all(
                    f"/api/v1/courses/{course['id']}/assignments",
                    {"include[]": "submission", "per_page": 50},
                )
            except HttpError as e:
                if e.status == 401:
                    result.error = "token_invalid"
                    return result
                skipped["course_unavailable"] += 1
                continue
            except Exception:
                result.error = "network"
                return result
            items, why = assignments_to_items(str(course.get("name") or "e-campus"), raw)
            result.items += items
            skipped.update(why)
        result.skipped = dict(skipped)
        return result


class HttpxGet:
    """실제 e-campus 호출. 토큰은 repr/로그에 남기지 않는다."""

    def __init__(self, base_url: str, token: str, timeout: float = 20.0):
        self.base_url = base_url.rstrip("/")
        self._client = httpx.Client(
            base_url=self.base_url, headers={"Authorization": f"Bearer {token}"}, timeout=timeout
        )

    def __repr__(self) -> str:
        return f"HttpxGet(base_url={self.base_url!r}, token=***)"

    def __call__(self, url: str, params: dict | None = None) -> httpx.Response:
        return self._client.get(url, params=params)


def build_ecampus_from_env(env: Mapping[str, str]) -> EcampusClient | None:
    base = (env.get("ECAMPUS_BASE_URL") or "").strip()
    token = (env.get("ECAMPUS_TOKEN") or "").strip()
    if not base or not token:
        return None
    return EcampusClient(HttpxGet(base, token))
