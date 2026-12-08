"""e-campus 클라이언트 테스트. 실제 네트워크 대신 가짜 get 함수를 주입한다."""
from datetime import datetime

from app.ecampus import EcampusClient, build_ecampus_from_env


class FakeResponse:
    def __init__(self, status, data, next_url=None):
        self.status_code = status
        self._data = data
        self.links = {"next": {"url": next_url}} if next_url else {}

    def json(self):
        return self._data


class FakeGet:
    """경로별로 미리 정한 응답을 돌려준다. 호출된 경로를 기록한다."""

    def __init__(self, routes):
        self.routes = routes
        self.calls = []

    def __call__(self, url, params=None):
        self.calls.append(url)
        reply = self.routes[url]
        if isinstance(reply, Exception):
            raise reply
        return reply


def hw(id, name, due="2026-12-09T14:59:59Z"):
    return {"id": id, "name": name, "due_at": due, "html_url": f"https://e/a/{id}", "published": True, "submission": None}


COURSES = "/api/v1/courses"


def test_collects_assignments_of_every_active_course():
    get = FakeGet({
        COURSES: FakeResponse(200, [{"id": 7, "name": "오픈소스SW"}, {"id": 8, "name": "자료구조"}]),
        "/api/v1/courses/7/assignments": FakeResponse(200, [hw(1, "HW6")]),
        "/api/v1/courses/8/assignments": FakeResponse(200, [hw(2, "퀴즈", None)]),
    })
    result = EcampusClient(get).fetch()
    assert result.error is None
    assert [(i.deadline.course, i.deadline.title) for i in result.items] == [("오픈소스SW", "HW6")]
    assert result.items[0].deadline.due == datetime(2026, 12, 9, 23, 59, 59)
    assert result.skipped == {"no_due": 1}
    assert result.courses == 2


def test_follows_next_page_links():
    get = FakeGet({
        COURSES: FakeResponse(200, [{"id": 7, "name": "A"}]),
        "/api/v1/courses/7/assignments": FakeResponse(200, [hw(1, "1주차")], next_url="https://e/page2"),
        "https://e/page2": FakeResponse(200, [hw(2, "2주차")]),
    })
    result = EcampusClient(get).fetch()
    assert [i.deadline.title for i in result.items] == ["1주차", "2주차"]


def test_page_loop_is_bounded():
    loop = FakeResponse(200, [], next_url="https://e/again")
    get = FakeGet({COURSES: FakeResponse(200, [], next_url="https://e/again"), "https://e/again": loop})
    result = EcampusClient(get, max_pages=5).fetch()
    assert len(get.calls) == 5
    assert result.error is None


def test_invalid_token_is_reported_not_raised():
    get = FakeGet({COURSES: FakeResponse(401, {"errors": [{"message": "Invalid access token."}]})})
    result = EcampusClient(get).fetch()
    assert result.error == "token_invalid"
    assert result.items == []


def test_network_error_is_reported_not_raised():
    get = FakeGet({COURSES: TimeoutError("timed out")})
    assert EcampusClient(get).fetch().error == "network"


def test_one_unavailable_course_does_not_stop_the_others():
    get = FakeGet({
        COURSES: FakeResponse(200, [{"id": 7, "name": "A"}, {"id": 8, "name": "B"}]),
        "/api/v1/courses/7/assignments": FakeResponse(403, {"errors": []}),
        "/api/v1/courses/8/assignments": FakeResponse(200, [hw(2, "B과제")]),
    })
    result = EcampusClient(get).fetch()
    assert result.error is None
    assert [i.deadline.title for i in result.items] == ["B과제"]
    assert result.skipped == {"course_unavailable": 1}


def test_build_from_env_needs_both_url_and_token():
    assert build_ecampus_from_env({}) is None
    assert build_ecampus_from_env({"ECAMPUS_TOKEN": "t"}) is None
    assert build_ecampus_from_env({"ECAMPUS_BASE_URL": "https://e"}) is None


def test_build_from_env_hides_token():
    client = build_ecampus_from_env({"ECAMPUS_BASE_URL": "https://e", "ECAMPUS_TOKEN": "secret-token-123"})
    assert client is not None
    assert "secret-token-123" not in repr(client)
    assert "secret-token-123" not in repr(client.get)
