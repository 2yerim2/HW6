"""웹 API 테스트. 임시 SQLite 파일과 가짜 LLM(또는 키 없음)을 쓴다."""
from datetime import datetime

from fastapi.testclient import TestClient

from app.main import create_app

NOW = datetime(2026, 12, 8, 12, 0, 0)
NOTICE = "[오픈소스SW] Homework 6 공지\nDue to : ~ 12/9 (Wed) 23:59:59\n[자료구조] 퀴즈 3은 12월 15일 18시까지"


def make_client(tmp_path, send=None, version="test-sha"):
    app = create_app(db_path=str(tmp_path / "app.db"), send=send, now=lambda: NOW, version=version)
    return TestClient(app)


def test_add_notice_without_key_uses_fallback_and_sorts(tmp_path):
    client = make_client(tmp_path)
    r = client.post("/api/notices", json={"text": NOTICE})
    assert r.status_code == 200
    assert r.json()["source"] == "fallback"
    assert r.json()["added"] == 2

    items = client.get("/api/deadlines").json()
    assert [i["course"] for i in items] == ["오픈소스SW", "자료구조"]
    assert items[0]["status"] == "임박"
    assert items[1]["status"] == "여유"


def test_empty_notice_is_rejected(tmp_path):
    client = make_client(tmp_path)
    assert client.post("/api/notices", json={"text": "   "}).status_code == 422


def test_same_notice_twice_is_merged(tmp_path):
    client = make_client(tmp_path)
    client.post("/api/notices", json={"text": NOTICE})
    client.post("/api/notices", json={"text": NOTICE})
    assert len(client.get("/api/deadlines").json()) == 2


def test_data_survives_app_restart(tmp_path):
    make_client(tmp_path).post("/api/notices", json={"text": NOTICE})
    assert len(make_client(tmp_path).get("/api/deadlines").json()) == 2


def test_delete_deadline(tmp_path):
    client = make_client(tmp_path)
    client.post("/api/notices", json={"text": NOTICE})
    first = client.get("/api/deadlines").json()[0]
    assert client.delete(f"/api/deadlines/{first['id']}").status_code == 200
    assert len(client.get("/api/deadlines").json()) == 1


def test_health_reports_db_llm_version_and_stats(tmp_path):
    client = make_client(tmp_path)
    client.post("/api/notices", json={"text": NOTICE})
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["db"] == "ok"
    assert body["llm"] == "fallback-only"
    assert body["version"] == "test-sha"
    assert body["stats"]["fallbacks"] == 1


def test_health_says_llm_configured_when_client_given(tmp_path):
    client = make_client(tmp_path, send=lambda messages: "[]")
    assert client.get("/health").json()["llm"] == "configured"


def test_home_page_shows_deadlines_and_status(tmp_path):
    client = make_client(tmp_path)
    r = client.post("/notices", data={"text": NOTICE}, follow_redirects=True)
    assert r.status_code == 200
    assert "Homework 6" in r.text or "오픈소스SW" in r.text
    assert "임박" in r.text


# 리뷰 지적 (보안 #2): 길이 제한이 없어 5MB 공지가 그대로 LLM에 전송됐다(비용·지연).
def test_too_long_notice_is_rejected_before_calling_llm(tmp_path):
    calls = []
    client = make_client(tmp_path, send=lambda messages: calls.append(1) or "[]")
    r = client.post("/api/notices", json={"text": "가" * 20_001})
    assert r.status_code == 422
    assert calls == []


def test_too_long_notice_from_form_is_rejected(tmp_path):
    client = make_client(tmp_path)
    assert client.post("/notices", data={"text": "가" * 20_001}).status_code == 422


def test_notice_at_the_limit_is_accepted(tmp_path):
    client = make_client(tmp_path)
    assert client.post("/api/notices", json={"text": "가" * 20_000}).status_code == 200
