"""e-campus 동기화 API 테스트. 가짜 클라이언트를 넣어 실제 e-campus를 부르지 않는다."""
from datetime import datetime

from fastapi.testclient import TestClient

from app.deadlines import Deadline
from app.ecampus import SyncResult
from app.ecampus_map import ExternalItem
from app.main import create_app

NOW = datetime(2026, 12, 8, 12, 0, 0)


class FakeEcampus:
    def __init__(self, *results):
        self.results = list(results)
        self.calls = 0

    def fetch(self):
        self.calls += 1
        return self.results.pop(0)


def item(id, title, due):
    return ExternalItem(f"canvas:{id}", Deadline("오픈소스SW", title, due, f"https://e/a/{id}"))


def ok(*items, skipped=None):
    return SyncResult(items=list(items), skipped=skipped or {}, courses=1)


def make(tmp_path, ecampus):
    return TestClient(create_app(db_path=str(tmp_path / "a.db"), now=lambda: NOW, version="t", ecampus=ecampus))


def test_sync_adds_assignments_and_lists_them_with_status(tmp_path):
    fake = FakeEcampus(ok(item(1, "HW6", datetime(2026, 12, 9, 23, 59, 59)), skipped={"no_due": 2}))
    client = make(tmp_path, fake)
    r = client.post("/api/sync/ecampus")
    assert r.status_code == 200
    assert r.json() == {"error": None, "courses": 1, "found": 1, "added": 1, "updated": 0, "skipped": {"no_due": 2}}
    [d] = client.get("/api/deadlines").json()
    assert (d["title"], d["status"], d["source"]) == ("HW6", "임박", "ecampus")


def test_second_sync_updates_extended_due_without_duplicates(tmp_path):
    fake = FakeEcampus(
        ok(item(1, "HW6", datetime(2026, 12, 9, 23, 59, 59))),
        ok(item(1, "HW6", datetime(2026, 12, 20, 23, 59, 59))),
    )
    client = make(tmp_path, fake)
    client.post("/api/sync/ecampus")
    assert client.post("/api/sync/ecampus").json()["updated"] == 1
    [d] = client.get("/api/deadlines").json()
    assert d["status"] == "여유"


def test_sync_error_is_reported_and_keeps_existing_data(tmp_path):
    fake = FakeEcampus(ok(item(1, "HW6", datetime(2026, 12, 9, 23, 59, 59))), SyncResult(error="token_invalid"))
    client = make(tmp_path, fake)
    client.post("/api/sync/ecampus")
    r = client.post("/api/sync/ecampus")
    assert r.status_code == 502
    assert r.json()["error"] == "token_invalid"
    assert len(client.get("/api/deadlines").json()) == 1


def test_sync_without_configuration_is_rejected(tmp_path):
    client = make(tmp_path, None)
    assert client.post("/api/sync/ecampus").status_code == 409


def test_health_reports_ecampus_configuration_and_last_sync(tmp_path):
    client = make(tmp_path, FakeEcampus(ok()))
    assert client.get("/health").json()["ecampus"] == "configured"
    client.post("/api/sync/ecampus")
    assert client.get("/health").json()["ecampus_last_sync"]["error"] is None
    assert make(tmp_path, None).get("/health").json()["ecampus"] == "not-configured"


def test_home_page_has_sync_button_only_when_configured(tmp_path):
    assert "e-campus 동기화" in make(tmp_path, FakeEcampus()).get("/").text
    assert "e-campus 동기화" not in make(tmp_path, None).get("/").text


def test_sync_form_redirects_home_and_shows_result(tmp_path):
    client = make(tmp_path, FakeEcampus(ok(item(1, "HW6", datetime(2026, 12, 9, 23, 59, 59)))))
    r = client.post("/sync/ecampus", follow_redirects=True)
    assert r.status_code == 200
    assert "e-campus에서 1개" in r.text
