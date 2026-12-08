# 📅 과제 마감일 공지기 (Deadline Notifier)

e-campus나 카톡 공지를 붙여넣으면 **과목·과제·마감일**을 뽑아서 **남은 시간 순**으로 정리하고,
`지남 / 긴급(24h 이내) / 임박(72h 이내) / 여유`로 보여주는 웹 서비스입니다.

- LLM(ChatKHU)이 공지문에서 마감 항목을 JSON으로 추출합니다.
- LLM의 답은 그대로 믿지 않습니다. **근거 문장이 원문에 그대로 있고, 그 문장 속 날짜가 마감일과 같은 항목만** 남깁니다.
- LLM 키가 없거나 LLM이 실패하면 **정규식 규칙 기반 추출**로 계속 동작합니다.
- **e-campus(Canvas) 연동:** 토큰을 설정하면 "e-campus 동기화" 버튼으로 수강 중인 과목의 과제 마감을 API로 정확하게 가져옵니다(LLM 사용 안 함). 이미 제출한 과제와 마감 없는 과제는 건너뛰고, 다시 동기화하면 연장된 마감만 갱신합니다.

## 실행 방법

### Docker (권장)
```bash
docker run -d --name deadline-notifier -p 127.0.0.1:8001:8000 -v deadline-data:/data \
  -e FACTCHAT_API_KEY=<your key, 생략 가능> <dockerhub-id>/deadline-notifier:latest
```
http://localhost:8001 접속. 키를 생략하면 규칙 기반으로만 동작합니다.

### 로컬 (Python 3.12+)
```bash
pip install -r requirements-dev.txt
pytest                       # 네트워크 없이 통과
DB_PATH=./data/app.db uvicorn app.main:app_from_env --factory --port 8000
```

### 환경변수
| 이름 | 설명 | 기본값 |
|---|---|---|
| `FACTCHAT_API_KEY` | ChatKHU API 키 (없으면 규칙 기반) | 없음 |
| `LLM_BASE_URL` | OpenAI 호환 엔드포인트 | `app/llm.py`의 `DEFAULT_BASE_URL` |
| `LLM_MODEL` | 모델 이름 | `claude-haiku-5-5` |
| `DB_PATH` | SQLite 파일 경로 | `/data/app.db` |
| `APP_VERSION` | `/health`에 표시할 버전(커밋 SHA) | `dev` |
| `ECAMPUS_BASE_URL` | e-campus 주소 (예: `https://<e-campus 주소>`) | 없음 (없으면 동기화 버튼 숨김) |
| `ECAMPUS_TOKEN` | e-campus 계정 → 설정에서 만든 액세스 토큰. **계정 전체 권한이므로 만료일을 정하고 Secrets에만 보관** | 없음 |

## API
| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/` | 웹 화면 |
| POST | `/api/sync/ecampus` | e-campus 과제 동기화 → found, added, updated, skipped (오류 시 502와 error) |
| POST | `/api/notices` | `{"text": "공지"}` → 추출 결과(source, added, discarded) |
| GET | `/api/deadlines` | 정렬된 마감 목록과 상태 |
| DELETE | `/api/deadlines/{id}` | 완료 처리 |
| GET | `/health` | DB, LLM 설정, 배포 버전, LLM 통계 |

## 구조
```
app/deadlines.py  순수 로직: 날짜 파싱, 상태, 정렬, 중복 병합
app/validate.py   순수 로직: LLM 항목 검증 (no_evidence / date_mismatch / missing_field / bad_date)
app/fallback.py   순수 로직: LLM 없이 정규식 추출
app/llm.py        주입형 LLM 클라이언트: JSON 재시도 1회, 실패 시 fallback, 통계
app/ecampus_map.py 순수 로직: Canvas 과제 JSON → 한국 시간 마감 항목
app/ecampus.py    주입형 e-campus 클라이언트: 페이지 따라가기, 토큰·네트워크 오류를 결과로 반환
app/store.py      SQLite (Docker 볼륨 /data), e-campus 항목은 과제 id로 저장
app/main.py       FastAPI 웹/API/health
tests/            pytest (실제 LLM·네트워크 호출 없음)
```

## 규칙과 테스트
| 규칙 (X이면 Y) | 테스트 |
|---|---|
| 마감이 지났으면 `지남` | `test_deadlines.py::test_past_due_is_overdue` |
| 24h 이하 `긴급`, 72h 이하 `임박`, 그 외 `여유` | `test_deadlines.py::test_within_*`, `test_more_than_72_hours_is_relaxed` |
| 마감 빠른 순, 같으면 과목명 순 | `test_deadlines.py::test_sorted_by_due_then_course` |
| 연도 없으면 올해, 6개월 넘게 과거면 내년 | `test_deadlines.py::test_parse_*_year` |
| 시각이 없으면 23:59 | `test_deadlines.py::test_parse_date_without_time_is_end_of_day` |
| 같은 과목·과제는 합치고 늦은 마감 유지 | `test_deadlines.py::test_duplicates_keep_later_due` |
| 근거 문장이 원문에 없으면 `no_evidence`로 버림 | `test_validate.py::test_*_no_evidence` |
| 마감일이 근거 문장 날짜와 다르면 `date_mismatch` | `test_validate.py::test_due_not_in_quote_is_date_mismatch` |
| 필수 필드가 비면 `missing_field` | `test_validate.py::test_missing_course_is_missing_field` |
| JSON이 아니면 딱 한 번만 재시도 | `test_llm.py::test_non_json_*` |
| 키 없음/타임아웃/전부 버려짐 → 규칙 기반 fallback | `test_llm.py::test_no_key_*`, `test_network_error_*`, `test_all_items_discarded_*` |
| 재시작해도 데이터 유지 | `test_api.py::test_data_survives_app_restart` |
| 근거 문장에 '자정'이 있고 마감이 00:00이면 그날 23:59:59 (실제 LLM 실행에서 발견) | `test_validate.py::test_midnight_*` |
| 상태 판정은 컨테이너(UTC)가 아니라 한국 시간 기준 (리뷰) | `test_clock.py` |
| '오후 11:59'는 23:59, '오전 12시'는 00:00, '5시간'은 시각이 아님 (리뷰) | `test_deadlines.py::test_parse_pm_*`, `test_parse_am_*`, `test_hours_of_duration_*` |
| LLM 마감의 연도·시각이 근거 문장과 다르면 `date_mismatch` (리뷰) | `test_validate.py::test_due_time_*`, `test_due_year_*` |
| 2/29가 평년으로 넘어가도 오류 없이 무시 (리뷰) | `test_deadlines.py::test_feb_29_*`, `test_api_survives_feb_29_notice` |
| 2만 자 넘는 공지는 LLM 호출 전에 422로 거절 (리뷰) | `test_api.py::test_too_long_notice_*` |
| e-campus `due_at`(UTC)은 한국 시간으로, 마감 없음·제출함·미공개 과제는 건너뜀 | `test_ecampus_map.py` |
| e-campus 다음 페이지를 따라가되 무한 반복하지 않음, 토큰 만료·네트워크 오류는 앱을 멈추지 않음 | `test_ecampus.py` |
| 다시 동기화해도 중복 없음, 연장된 마감은 갱신, 완료한 과제는 다시 나타나지 않음, 기존 DB 자동 변환 | `test_store.py` |
| 동기화 실패해도 기존 데이터 유지, 토큰이 없으면 버튼을 숨기고 API는 409 | `test_api_ecampus.py` |

## CI/CD
`.github/workflows/ci-cd.yml`: **push → test → build → deploy**

- `test`가 실패하면 `build`, `deploy`는 실행되지 않습니다. test 작업에는 API 키를 주지 않습니다.
- `deploy`는 self-hosted Windows runner에서 새 이미지를 띄우고, `/health`의 `version`이 새 커밋 SHA가 될 때까지 기다립니다.
  - 최신 main이 아닌 커밋(예전 실행의 Re-run)은 배포하지 않고 건너뜁니다.
  - 기존 컨테이너는 지우지 않고 이름을 바꿔 세워 두었다가, 새 버전이 실패하면 그대로 되살립니다.
  - 배포는 동시에 하나만 실행됩니다(`concurrency`). 서비스는 `127.0.0.1:8001`에만 열립니다.
- 데이터는 Docker 볼륨 `deadline-data`에 있어 재배포 후에도 남습니다.

필요한 GitHub Secrets: `DOCKERHUB_USERNAME`, `DOCKERHUB_TOKEN`, `FACTCHAT_API_KEY`, 선택 `ECAMPUS_BASE_URL`·`ECAMPUS_TOKEN` (키·토큰은 deploy에서만 사용)

## 개발 방식
`AGENTS.md`의 규칙에 따라 코딩 에이전트와 TDD로 개발했습니다. 계획은 `PLAN.md`에 있고,
`git log`에서 각 기능이 `test:` → `feat:` 커밋 쌍으로 나타납니다.
