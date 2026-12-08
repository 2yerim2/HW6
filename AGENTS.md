# AGENTS.md — 과제 마감일 공지기 (Deadline Notifier)

에이전트는 세션을 시작할 때마다 이 파일을 먼저 읽고 아래 규칙을 지킨다.

## 프로젝트
- 공지 텍스트(e-campus, 카톡 등)를 붙여넣으면 과제·마감일을 뽑아 남은 시간 순으로 보여주는 웹 서비스.
- Python 3.12, FastAPI, SQLite(`/data` 볼륨), pytest.
- LLM: ChatKHU (OpenAI 호환). 키는 환경변수 `FACTCHAT_API_KEY`로만 받는다.

## TDD 순서 (반드시 지킬 것)
1. 새 규칙은 먼저 `tests/`에 **실패하는 테스트만** 추가한다.
2. `pytest`를 실행해 **기대한 이유로** 실패하는지 보여준다 (RED).
3. 테스트를 통과시키는 **가장 작은 변경**만 구현한다 (GREEN).
4. 커밋은 두 개로 나눈다: `test: ...` → `feat: ...` (버그 수정은 `test: ...` → `fix: ...`).
   테스트와 구현을 한 커밋에 넣지 않는다.

## 구조 규칙
- `app/deadlines.py`, `app/validate.py`, `app/fallback.py`는 **순수 로직**: DB·네트워크·현재 시각에 의존하지 않는다 (`now`는 인자로 받는다).
- LLM 클라이언트(`app/llm.py`)는 네트워크 함수를 **인자로 주입**받는다. 테스트는 가짜 함수를 넣는다.
- 테스트는 실제 네트워크나 실제 LLM을 절대 호출하지 않는다. Wi-Fi를 꺼도 `pytest`가 통과해야 한다.

## LLM 규칙
- LLM 응답은 믿지 않는다. 모든 항목은 `app/validate.py`로 검증하고, 실패한 항목은 버리고 개수를 센다.
- JSON이 아니면 한 번만 재시도한다. 두 번 실패, 타임아웃, 키 없음 → 정규식 기반 fallback.
- LLM 호출/실패/버린 항목/fallback 횟수를 기록하고 `/health`와 화면에 보여준다.

## 보안
- API 키, 토큰을 코드·테스트·로그·Docker 이미지·커밋에 넣지 않는다. `.env`는 `.gitignore`에 있다.
- CI의 test 작업에는 API 키를 주지 않는다. 배포 단계에서만 GitHub Secrets로 넘긴다.

## 하지 말 것
- 테스트를 통과시키려고 테스트를 고치거나 지우지 않는다 (규칙이 바뀐 경우는 사람에게 먼저 묻는다).
- main 브랜치에 직접 push하지 않는다. feature 브랜치 → PR → 병합.
