"""LLM 클라이언트 테스트. 실제 네트워크는 절대 부르지 않고 가짜 send 함수를 주입한다."""
import json
from datetime import datetime

from app.llm import Extractor, Stats, build_send_from_env

NOW = datetime(2026, 12, 8, 12, 0, 0)
NOTICE = "[오픈소스SW] Homework 6 공지\nDue to : ~ 12/9 (Wed) 23:59:59"
GOOD = json.dumps(
    [
        {
            "course": "오픈소스SW",
            "title": "Homework 6",
            "due": "2026-12-09 23:59:59",
            "quote": "Due to : ~ 12/9 (Wed) 23:59:59",
        }
    ],
    ensure_ascii=False,
)


class FakeSend:
    """미리 정한 응답을 차례로 돌려주는 가짜 LLM."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls = 0

    def __call__(self, messages):
        self.calls += 1
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def test_valid_reply_is_used():
    send = FakeSend(GOOD)
    result = Extractor(send, Stats()).extract(NOTICE, NOW)
    assert result.source == "llm"
    assert [d.title for d in result.deadlines] == ["Homework 6"]
    assert send.calls == 1


def test_json_in_code_fence_is_accepted():
    send = FakeSend("```json\n" + GOOD + "\n```")
    result = Extractor(send, Stats()).extract(NOTICE, NOW)
    assert result.source == "llm"


def test_object_with_deadlines_key_is_accepted():
    send = FakeSend(json.dumps({"deadlines": json.loads(GOOD)}))
    assert Extractor(send, Stats()).extract(NOTICE, NOW).source == "llm"


# (1) JSON이 아니면 딱 한 번만 재시도
def test_non_json_reply_retries_once_then_succeeds():
    send = FakeSend("죄송하지만 마감일은 12/9입니다.", GOOD)
    stats = Stats()
    result = Extractor(send, stats).extract(NOTICE, NOW)
    assert result.source == "llm"
    assert send.calls == 2
    assert stats.calls == 2


def test_two_non_json_replies_fall_back_without_third_call():
    send = FakeSend("텍스트", "또 텍스트", GOOD)
    stats = Stats()
    result = Extractor(send, stats).extract(NOTICE, NOW)
    assert send.calls == 2
    assert result.source == "fallback"
    assert stats.failures == 1 and stats.fallbacks == 1
    assert result.deadlines[0].due == datetime(2026, 12, 9, 23, 59, 59)


# (2) 검증에 실패한 항목은 버리고 개수를 기록
def test_invalid_items_are_discarded_and_counted():
    items = json.loads(GOOD) + [
        {"course": "가짜", "title": "없는 과제", "due": "12/25", "quote": "지어낸 문장"}
    ]
    stats = Stats()
    result = Extractor(FakeSend(json.dumps(items, ensure_ascii=False)), stats).extract(NOTICE, NOW)
    assert len(result.deadlines) == 1
    assert result.discarded == {"no_evidence": 1}
    assert stats.discarded == 1


def test_all_items_discarded_falls_back_to_rules():
    bad = json.dumps([{"course": "x", "title": "y", "due": "12/25", "quote": "없음"}])
    stats = Stats()
    result = Extractor(FakeSend(bad), stats).extract(NOTICE, NOW)
    assert result.source == "fallback"
    assert result.discarded == {"no_evidence": 1}
    assert len(result.deadlines) == 1
    assert stats.fallbacks == 1


# (3) 키가 없거나 호출이 실패하면 규칙 기반 fallback으로 계속 동작
def test_no_key_uses_fallback_without_calling():
    stats = Stats()
    result = Extractor(None, stats).extract(NOTICE, NOW)
    assert result.source == "fallback"
    assert len(result.deadlines) == 1
    assert stats.calls == 0 and stats.fallbacks == 1


def test_network_error_or_timeout_uses_fallback():
    send = FakeSend(TimeoutError("timed out"))
    stats = Stats()
    result = Extractor(send, stats).extract(NOTICE, NOW)
    assert result.source == "fallback"
    assert send.calls == 1
    assert stats.failures == 1 and stats.fallbacks == 1


def test_build_send_without_key_returns_none():
    assert build_send_from_env({}) is None
    assert build_send_from_env({"FACTCHAT_API_KEY": "  "}) is None


def test_build_send_with_key_returns_callable_and_hides_key():
    send = build_send_from_env({"FACTCHAT_API_KEY": "sk-secret-123"})
    assert callable(send)
    assert "sk-secret-123" not in repr(send)
