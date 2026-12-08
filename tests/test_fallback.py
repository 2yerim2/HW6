from datetime import datetime

from app.fallback import extract_by_rules

NOW = datetime(2026, 12, 8, 12, 0, 0)


def test_finds_line_with_date_and_bracket_course():
    notice = "[자료구조] 퀴즈 3은 12월 15일 18시까지 응시하세요."
    result = extract_by_rules(notice, NOW)
    assert len(result) == 1
    d = result[0]
    assert d.course == "자료구조"
    assert d.due == datetime(2026, 12, 15, 18, 0)
    assert d.quote == notice


def test_course_comes_from_previous_header_line():
    notice = "[오픈소스SW] Homework 6 공지\n• Due to : ~ 12/9 (Wed) 23:59:59\n• Submission : e-campus"
    result = extract_by_rules(notice, NOW)
    assert len(result) == 1
    assert result[0].course == "오픈소스SW"
    assert result[0].due == datetime(2026, 12, 9, 23, 59, 59)


def test_title_is_line_text_without_date():
    result = extract_by_rules("기말 보고서 제출 12/20", NOW)
    assert result[0].title == "기말 보고서 제출"
    assert result[0].course == "미분류"


def test_title_falls_back_to_header_when_line_is_only_date():
    notice = "[선형대수] 중간 과제\n12/11 23:59"
    result = extract_by_rules(notice, NOW)
    assert result[0].title == "중간 과제"


def test_no_dates_returns_empty_list():
    assert extract_by_rules("이번 주는 휴강입니다.", NOW) == []


def test_every_fallback_item_passes_validation():
    from app.validate import check_item

    notice = "[자료구조] 퀴즈 3은 12월 15일 18시까지\n[오픈소스SW] HW6\n~ 12/9 (Wed) 23:59:59"
    for d in extract_by_rules(notice, NOW):
        item = {"course": d.course, "title": d.title, "due": d.due.isoformat(" "), "quote": d.quote}
        assert check_item(item, notice, NOW)[1] is None
