from datetime import datetime, timedelta

from app.deadlines import Deadline, merge_duplicates, parse_due, sort_deadlines, status

NOW = datetime(2026, 12, 8, 12, 0, 0)


# 규칙 1: 마감이 now보다 과거이면 '지남'
def test_past_due_is_overdue():
    assert status(NOW - timedelta(minutes=1), NOW) == "지남"


# 규칙 2: 24시간 이하 '긴급', 72시간 이하 '임박', 그 외 '여유'
def test_within_24_hours_is_urgent():
    assert status(NOW + timedelta(hours=24), NOW) == "긴급"


def test_within_72_hours_is_soon():
    assert status(NOW + timedelta(hours=24, minutes=1), NOW) == "임박"
    assert status(NOW + timedelta(hours=72), NOW) == "임박"


def test_more_than_72_hours_is_relaxed():
    assert status(NOW + timedelta(hours=72, minutes=1), NOW) == "여유"


# 규칙 3: 마감이 빠른 순, 같으면 과목명 순
def test_sorted_by_due_then_course():
    due = datetime(2026, 12, 9, 23, 59)
    items = [
        Deadline("자료구조", "HW5", due + timedelta(days=1)),
        Deadline("오픈소스", "HW6", due),
        Deadline("선형대수", "퀴즈", due),
    ]
    result = sort_deadlines(items)
    assert [d.course for d in result] == ["선형대수", "오픈소스", "자료구조"]


# 규칙 4: 연도가 없으면 now의 연도, 6개월 넘게 과거이면 다음 해
def test_parse_without_year_uses_current_year():
    assert parse_due("~ 12/9 (Wed) 23:59:59", NOW) == datetime(2026, 12, 9, 23, 59, 59)


def test_parse_far_past_date_rolls_to_next_year():
    assert parse_due("1/5 10:00", NOW) == datetime(2027, 1, 5, 10, 0)


def test_parse_korean_month_day():
    assert parse_due("12월 15일 18시", NOW) == datetime(2026, 12, 15, 18, 0)


def test_parse_full_date():
    assert parse_due("2026-12-20 09:30", NOW) == datetime(2026, 12, 20, 9, 30)


# 규칙 5: 시각이 없으면 그날 23:59
def test_parse_date_without_time_is_end_of_day():
    assert parse_due("12/9(수)", NOW) == datetime(2026, 12, 9, 23, 59)


def test_parse_no_date_returns_none():
    assert parse_due("다음 주에 공지 예정", NOW) is None


def test_parse_invalid_date_returns_none():
    assert parse_due("13/45", NOW) is None


# 규칙 6: 같은 과목·과제명은 합치고 더 늦은 마감을 남긴다
def test_duplicates_keep_later_due():
    first = Deadline("오픈소스", "HW6", datetime(2026, 12, 9, 23, 59))
    extended = Deadline("오픈소스", " hw6 ", datetime(2026, 12, 11, 23, 59))
    other = Deadline("자료구조", "HW6", datetime(2026, 12, 10, 23, 59))
    result = merge_duplicates([first, extended, other])
    assert len(result) == 2
    assert extended in result and other in result


# 리뷰 지적 #2: '오후 11:59'가 오전 11:59로 읽혀 마감이 12시간 일찍 잡혔다.
def test_parse_pm_with_clock_time():
    assert parse_due("12/9(수) 오후 11:59", NOW) == datetime(2026, 12, 9, 23, 59)


def test_parse_am_12_is_midnight_start():
    assert parse_due("12/9 오전 12시", NOW) == datetime(2026, 12, 9, 0, 0)


def test_parse_pm_12_is_noon():
    assert parse_due("12/9 오후 12:30", NOW) == datetime(2026, 12, 9, 12, 30)


def test_hours_of_duration_are_not_a_time():
    assert parse_due("12/9 제출, 영상은 5시간 이내", NOW) == datetime(2026, 12, 9, 23, 59)


# 리뷰 지적 #4: 2/29가 다음 해로 넘어가면 ValueError로 500 오류가 났다.
def test_feb_29_rolling_into_non_leap_year_does_not_crash():
    assert parse_due("2/29", datetime(2028, 9, 1)) is None


def test_feb_29_in_leap_year_still_parses():
    assert parse_due("2/29", datetime(2028, 1, 10)) == datetime(2028, 2, 29, 23, 59)


def test_api_survives_feb_29_notice(tmp_path):
    from fastapi.testclient import TestClient

    from app.main import create_app

    client = TestClient(create_app(db_path=str(tmp_path / "a.db"), now=lambda: datetime(2028, 9, 1), version="t"))
    assert client.post("/api/notices", json={"text": "[수학] 과제 2/29"}).status_code == 200
