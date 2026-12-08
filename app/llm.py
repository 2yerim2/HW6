"""LLM으로 마감 항목을 추출한다.

네트워크 함수(send)는 주입받는다. 테스트는 가짜 send를 넣으므로 실제 LLM을 부르지 않는다.
- 응답이 JSON이 아니면 한 번만 재시도
- 검증에 실패한 항목은 버리고 이유별 개수를 기록
- 키 없음 / 호출 실패 / 두 번 JSON 실패 / 남은 항목 없음 → 규칙 기반 fallback
"""
from __future__ import annotations

import json
import logging
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Callable, Mapping

import httpx

from app.deadlines import Deadline
from app.fallback import extract_by_rules
from app.validate import validate_items

log = logging.getLogger(__name__)

Send = Callable[[list[dict]], str]

DEFAULT_BASE_URL = "https://factchat-cloud.mindlogic.ai/v1/gateway"
DEFAULT_MODEL = "claude-haiku-5-5"

SYSTEM_PROMPT = """너는 공지문에서 과제·시험 마감일을 뽑는 도구다.
반드시 JSON 배열만 출력한다. 설명 문장, 마크다운을 쓰지 않는다.
각 항목: {"course": 과목명, "title": 과제명, "due": "YYYY-MM-DD HH:MM" 형식 마감, "quote": 마감일이 적힌 원문 문장을 한 글자도 바꾸지 않고 그대로 복사}
과목명을 모르면 "미분류". 마감일이 없는 항목은 넣지 않는다. 오늘은 {today}이다."""

FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


@dataclass
class Stats:
    calls: int = 0
    failures: int = 0
    discarded: int = 0
    fallbacks: int = 0

    def as_dict(self) -> dict[str, int]:
        return asdict(self)


@dataclass
class Result:
    deadlines: list[Deadline]
    source: str  # "llm" | "fallback"
    discarded: dict[str, int] = field(default_factory=dict)


def _parse_items(reply: str) -> list | None:
    text = FENCE.sub("", reply.strip())
    try:
        data = json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None
    if isinstance(data, dict):
        data = data.get("deadlines")
    return data if isinstance(data, list) else None


class Extractor:
    def __init__(self, send: Send | None, stats: Stats):
        self.send = send
        self.stats = stats

    def _fallback(self, notice: str, now: datetime, discarded: dict | None = None) -> Result:
        self.stats.fallbacks += 1
        return Result(extract_by_rules(notice, now), "fallback", discarded or {})

    def _ask(self, notice: str, now: datetime) -> list | None:
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT.replace("{today}", now.strftime("%Y-%m-%d"))},
            {"role": "user", "content": notice},
        ]
        for _ in range(2):  # 첫 시도 + 재시도 한 번
            self.stats.calls += 1
            items = _parse_items(self.send(messages))
            if items is not None:
                return items
        return None

    def extract(self, notice: str, now: datetime) -> Result:
        if self.send is None:
            return self._fallback(notice, now)
        try:
            items = self._ask(notice, now)
        except Exception as exc:  # 네트워크 오류, 타임아웃, 4xx/5xx
            log.warning("LLM call failed: %s", type(exc).__name__)
            items = None
        if items is None:
            self.stats.failures += 1
            return self._fallback(notice, now)

        kept, discarded = validate_items(items, notice, now)
        self.stats.discarded += sum(discarded.values())
        if not kept:
            return self._fallback(notice, now, discarded)
        return Result(kept, "llm", discarded)


class ChatKHUSend:
    """ChatKHU(OpenAI 호환) chat completions 호출. 키는 repr/로그에 남기지 않는다."""

    def __init__(self, api_key: str, base_url: str, model: str, timeout: float = 30.0):
        self._api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout

    def __repr__(self) -> str:
        return f"ChatKHUSend(base_url={self.base_url!r}, model={self.model!r}, api_key=***)"

    def __call__(self, messages: list[dict]) -> str:
        resp = httpx.post(
            f"{self.base_url}/chat/completions",
            headers={"Authorization": f"Bearer {self._api_key}"},
            json={"model": self.model, "messages": messages, "temperature": 0},
            timeout=self.timeout,
        )
        resp.raise_for_status()
        return resp.json()["choices"][0]["message"]["content"]


def build_send_from_env(env: Mapping[str, str]) -> Send | None:
    key = (env.get("FACTCHAT_API_KEY") or "").strip()
    if not key:
        return None
    return ChatKHUSend(
        key,
        env.get("LLM_BASE_URL") or DEFAULT_BASE_URL,
        env.get("LLM_MODEL") or DEFAULT_MODEL,
    )
