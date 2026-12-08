from datetime import datetime

from app.validate import validate_items

NOW = datetime(2026, 12, 8, 12, 0, 0)
NOTICE = """[오픈소스SW] Homework 6 공지
Due to : ~ 12/9 (Wed) 23:59:59
Submission : Online submission on e-campus
[자료구조] 퀴즈 3은 12월 15일 18시까지 응시하세요."""


def good(**over):
    item = {
        "course": "오픈소스SW",
        "title": "Homework 6",
        "due": "2026-12-09 23:59:59",
        "quote": "Due to : ~ 12/9 (Wed) 23:59:59",
    }
    item.update(over)
    return item


def test_valid_item_is_kept():
    kept, discarded = validate_items([good()], NOTICE, NOW)
    assert len(kept) == 1
    assert kept[0].due == datetime(2026, 12, 9, 23, 59, 59)
    assert discarded == {}


# 규칙 7: 근거 문장이 없거나 원문에 그대로 없으면 no_evidence
def test_missing_quote_is_no_evidence():
    kept, discarded = validate_items([good(quote="")], NOTICE, NOW)
    assert kept == []
    assert discarded == {"no_evidence": 1}


def test_invented_quote_is_no_evidence():
    kept, discarded = validate_items([good(quote="Due to : ~ 12/10 23:59")], NOTICE, NOW)
    assert kept == []
    assert discarded == {"no_evidence": 1}


def test_quote_whitespace_differences_are_allowed():
    kept, _ = validate_items([good(quote="Due to :  ~ 12/9 (Wed)\n23:59:59")], NOTICE, NOW)
    assert len(kept) == 1


# 규칙 8: 마감일이 근거 문장 속 날짜와 다르면 date_mismatch
def test_due_not_in_quote_is_date_mismatch():
    kept, discarded = validate_items([good(due="2026-12-10 23:59")], NOTICE, NOW)
    assert kept == []
    assert discarded == {"date_mismatch": 1}


# 규칙 9: 필수 필드가 비면 missing_field
def test_missing_course_is_missing_field():
    kept, discarded = validate_items([good(course=" ")], NOTICE, NOW)
    assert kept == []
    assert discarded == {"missing_field": 1}


def test_non_dict_item_is_missing_field():
    kept, discarded = validate_items(["HW6 내일까지"], NOTICE, NOW)
    assert discarded == {"missing_field": 1}


def test_unparseable_due_is_bad_date():
    kept, discarded = validate_items([good(due="내일 밤")], NOTICE, NOW)
    assert discarded == {"bad_date": 1}


def test_counts_each_reason_separately():
    items = [
        good(),
        good(quote="없는 문장"),
        good(title=""),
        {
            "course": "자료구조",
            "title": "퀴즈 3",
            "due": "12/15 18:00",
            "quote": "퀴즈 3은 12월 15일 18시까지 응시하세요.",
        },
    ]
    kept, discarded = validate_items(items, NOTICE, NOW)
    assert [d.course for d in kept] == ["오픈소스SW", "자료구조"]
    assert discarded == {"no_evidence": 1, "missing_field": 1}


# 실제 LLM 실행에서 배운 규칙: "12/20 자정까지"를 00:00으로 뽑으면 하루 일찍 마감된다.
# 근거 문장에 '자정'이 있고 마감 시각이 00:00이면 그날 23:59:59로 본다.
def test_midnight_in_quote_means_end_of_that_day():
    notice = "[선형대수] 기말 보고서는 12/20(일) 자정까지 제출."
    item = {
        "course": "선형대수",
        "title": "기말 보고서",
        "due": "2026-12-20 00:00",
        "quote": "[선형대수] 기말 보고서는 12/20(일) 자정까지 제출.",
    }
    kept, _ = validate_items([item], notice, NOW)
    assert kept[0].due == datetime(2026, 12, 20, 23, 59, 59)


def test_midnight_rule_does_not_touch_other_times():
    notice = "[선형대수] 기말 보고서는 12/20(일) 자정까지 제출."
    item = {
        "course": "선형대수",
        "title": "기말 보고서",
        "due": "2026-12-20 18:00",
        "quote": "[선형대수] 기말 보고서는 12/20(일) 자정까지 제출.",
    }
    kept, _ = validate_items([item], notice, NOW)
    assert kept[0].due == datetime(2026, 12, 20, 18, 0)


# 리뷰 지적 #3: 검증이 월/일만 대조해서, 근거 문장과 시각·연도가 다른 LLM 답도 통과했다.
def test_due_time_different_from_quote_is_date_mismatch():
    kept, discarded = validate_items([good(due="2026-12-09 09:00")], NOTICE, NOW)
    assert kept == []
    assert discarded == {"date_mismatch": 1}


def test_due_year_different_from_quote_is_date_mismatch():
    kept, discarded = validate_items([good(due="2025-12-09 23:59:59")], NOTICE, NOW)
    assert kept == []
    assert discarded == {"date_mismatch": 1}


def test_quote_time_wins_when_llm_drops_seconds():
    kept, _ = validate_items([good(due="2026-12-09 23:59")], NOTICE, NOW)
    assert kept[0].due == datetime(2026, 12, 9, 23, 59, 59)


def test_quote_with_two_dates_accepts_the_second_one():
    notice = "[선형대수] 기말 보고서는 12/20(일) 18시까지 제출. 단, 연장 신청 시 12/22 12시까지 가능."
    item = {
        "course": "선형대수",
        "title": "기말 보고서 (연장)",
        "due": "2026-12-22 12:00",
        "quote": notice,
    }
    kept, discarded = validate_items([item], notice, NOW)
    assert discarded == {}
    assert kept[0].due == datetime(2026, 12, 22, 12, 0)
