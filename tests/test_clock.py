"""리뷰 지적 #1: 컨테이너는 UTC인데 공지의 마감 시각은 한국 시간이다."""
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import main


def test_kst_now_is_utc_plus_9():
    expected = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(hours=9)
    assert abs(main.kst_now() - expected) < timedelta(seconds=5)


def test_app_judges_status_in_korea_time_by_default(tmp_path, monkeypatch):
    # 한국 시간 12/10 00:30 = UTC 12/9 15:30. 12/9 23:59 마감은 이미 '지남'이어야 한다.
    monkeypatch.setattr(main, "kst_now", lambda: datetime(2026, 12, 10, 0, 30))
    client = TestClient(main.create_app(db_path=str(tmp_path / "a.db"), send=None, version="t"))
    client.post("/api/notices", json={"text": "[오픈소스SW] HW6 12/9 23:59까지"})
    assert client.get("/api/deadlines").json()[0]["status"] == "지남"
