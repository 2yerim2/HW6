"""과제 마감일 공지기 웹 서비스 (FastAPI)."""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from html import escape
from typing import Callable

from fastapi import FastAPI, Form, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from pydantic import BaseModel

from app.deadlines import sort_deadlines, status
from app.ecampus import EcampusClient, build_ecampus_from_env
from app.llm import Extractor, Send, Stats, build_send_from_env
from app.store import Store

MAX_NOTICE_CHARS = 20_000  # 이보다 긴 공지는 LLM 비용·지연 때문에 받지 않는다
SYNC_ERROR_TEXT = {
    "token_invalid": "e-campus 토큰이 만료되었거나 잘못되었어요. 새 토큰을 등록하세요.",
    "network": "e-campus에 연결하지 못했어요. 잠시 후 다시 시도하세요.",
}
STATUS_COLOR = {"지남": "#9e9e9e", "긴급": "#e53935", "임박": "#fb8c00", "여유": "#43a047"}


KST = timezone(timedelta(hours=9))  # 한국은 서머타임이 없어 고정 +9로 충분하다


def kst_now() -> datetime:
    """공지의 마감 시각은 한국 시간이므로 판정 기준도 한국 시간(시간대 정보 없는 값)으로 맞춘다."""
    return datetime.now(KST).replace(tzinfo=None)


class NoticeIn(BaseModel):
    text: str


def create_app(
    db_path: str | None = None,
    send: Send | None = None,
    now: Callable[[], datetime] | None = None,
    version: str | None = None,
    ecampus: EcampusClient | None = None,
) -> FastAPI:
    app = FastAPI(title="과제 마감일 공지기")
    if now is None:
        now = lambda: kst_now()  # noqa: E731  (호출 시점에 찾아서 테스트에서 바꿔 끼울 수 있게)
    store = Store(db_path or os.environ.get("DB_PATH", "/data/app.db"))
    stats = Stats()
    extractor = Extractor(send, stats)
    app_version = version or os.environ.get("APP_VERSION", "dev")
    last: dict = {}
    last_sync: dict = {}

    def sync_ecampus() -> dict:
        if ecampus is None:
            raise HTTPException(status_code=409, detail="e-campus가 설정되지 않았습니다.")
        result = ecampus.fetch()
        added = updated = 0
        if result.error is None:
            added, updated = store.upsert_external(result.items)
        summary = {
            "error": result.error,
            "courses": result.courses,
            "found": len(result.items),
            "added": added,
            "updated": updated,
            "skipped": result.skipped,
        }
        last_sync.clear()
        last_sync.update(summary, at=now().isoformat(sep=" ", timespec="minutes"))
        return summary

    def add_notice(text: str) -> dict:
        if not text.strip():
            raise HTTPException(status_code=422, detail="공지 내용이 비어 있습니다.")
        if len(text) > MAX_NOTICE_CHARS:
            raise HTTPException(status_code=422, detail=f"공지는 {MAX_NOTICE_CHARS:,}자까지 넣을 수 있습니다.")
        result = extractor.extract(text, now())
        added = store.add(result.deadlines, result.source)
        last.clear()
        last.update(source=result.source, found=len(result.deadlines), added=added, discarded=result.discarded)
        return {"source": result.source, "found": len(result.deadlines), "added": added, "discarded": result.discarded}

    def listing() -> list[dict]:
        current = now()
        rows = {d: (i, src) for i, d, src in store.all()}
        out = []
        for d in sort_deadlines(list(rows)):
            item_id, source = rows[d]
            out.append(
                {
                    "id": item_id,
                    "course": d.course,
                    "title": d.title,
                    "due": d.due.isoformat(sep=" "),
                    "quote": d.quote,
                    "source": source,
                    "status": status(d.due, current),
                }
            )
        return out

    @app.post("/api/notices")
    def api_add(body: NoticeIn):
        return add_notice(body.text)

    @app.get("/api/deadlines")
    def api_list():
        return listing()

    @app.delete("/api/deadlines/{item_id}")
    def api_delete(item_id: int):
        if not store.delete(item_id):
            raise HTTPException(status_code=404)
        return {"deleted": item_id}

    @app.post("/notices")
    def form_add(text: str = Form("")):
        add_notice(text)
        return RedirectResponse("/", status_code=303)

    @app.post("/deadlines/{item_id}/delete")
    def form_delete(item_id: int):
        store.delete(item_id)
        return RedirectResponse("/", status_code=303)

    @app.post("/api/sync/ecampus")
    def api_sync():
        summary = sync_ecampus()
        return JSONResponse(summary, status_code=502 if summary["error"] else 200)

    @app.post("/sync/ecampus")
    def form_sync():
        if ecampus is not None:
            sync_ecampus()
        return RedirectResponse("/", status_code=303)

    @app.get("/health")
    def health():
        db_ok = store.ping()
        return {
            "status": "ok" if db_ok else "error",
            "db": "ok" if db_ok else "error",
            "llm": "configured" if send is not None else "fallback-only",
            "version": app_version,
            "stats": stats.as_dict(),
            "ecampus": "configured" if ecampus is not None else "not-configured",
            "ecampus_last_sync": dict(last_sync) or None,
        }

    @app.get("/", response_class=HTMLResponse)
    def home():
        rows = "".join(
            f"""<tr><td><span class="badge" style="background:{STATUS_COLOR[i['status']]}">{i['status']}</span></td>
<td>{escape(i['course'])}</td><td>{escape(i['title'])}</td><td>{escape(i['due'][:16])}</td>
<td class="quote" title="{escape(i['source'])}">“{escape(i['quote'])}”</td>
<td><form method="post" action="/deadlines/{i['id']}/delete"><button class="del">완료</button></form></td></tr>"""
            for i in listing()
        ) or '<tr><td colspan="6" class="empty">아직 등록된 마감이 없어요. 공지를 붙여넣어 보세요.</td></tr>'
        banner = ""
        if last:
            src = "LLM" if last["source"] == "llm" else "규칙 기반(대체 동작)"
            dropped = sum(last["discarded"].values())
            banner = (
                f'<p class="banner">방금 공지에서 {last["found"]}개를 찾았어요 '
                f'(새로 추가 {last["added"]}개, 추출 방식: {src}, 검증 실패로 버린 항목: {dropped}개)</p>'
            )
        if last_sync:
            if last_sync["error"]:
                msg = SYNC_ERROR_TEXT.get(last_sync["error"], f"e-campus 오류: {last_sync['error']}")
                banner += f'<p class="banner err">{escape(msg)}</p>'
            else:
                banner += (
                    f'<p class="banner">e-campus에서 {last_sync["found"]}개를 가져왔어요 '
                    f'(새로 추가 {last_sync["added"]}개, 마감 변경 {last_sync["updated"]}개, '
                    f'과목 {last_sync["courses"]}개, {escape(last_sync["at"])})</p>'
                )
        sync_button = (
            '<form method="post" action="/sync/ecampus" class="sync"><button>🔄 e-campus 동기화</button></form>'
            if ecampus is not None else ""
        )
        s = stats.as_dict()
        llm_mode = "ChatKHU 연결됨" if send is not None else "LLM 키 없음 → 규칙 기반으로 동작"
        return f"""<!DOCTYPE html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>과제 마감일 공지기</title>
<style>
body{{font-family:system-ui,'Malgun Gothic',sans-serif;max-width:960px;margin:32px auto;padding:0 16px;color:#222}}
h1{{margin-bottom:4px}} .sub{{color:#666;margin-top:0}}
textarea{{width:100%;height:140px;font:inherit;padding:8px;box-sizing:border-box}}
button{{padding:8px 16px;font:inherit;cursor:pointer}} .del{{padding:4px 10px}}
table{{width:100%;border-collapse:collapse;margin-top:16px}} th,td{{padding:8px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}}
.badge{{color:#fff;padding:2px 8px;border-radius:10px;font-size:13px;white-space:nowrap}}
.quote{{color:#777;font-size:13px}} .empty{{color:#999;text-align:center}}
.sync{{display:inline-block;margin-left:8px}} .err{{background:#fdecea!important}}
.banner{{background:#f3f6ff;padding:8px 12px;border-radius:6px}} footer{{color:#999;font-size:12px;margin-top:24px}}
</style></head><body>
<h1>📅 과제 마감일 공지기</h1>
<p class="sub">e-campus나 카톡 공지를 붙여넣으면 마감일을 뽑아 남은 시간 순으로 정리해요.</p>
<form method="post" action="/notices"><textarea name="text" placeholder="[오픈소스SW] Homework 6&#10;Due to : ~ 12/9 (Wed) 23:59:59"></textarea>
<button>마감일 추출</button></form>{sync_button}
{banner}
<table><thead><tr><th>상태</th><th>과목</th><th>과제</th><th>마감</th><th>근거 문장</th><th></th></tr></thead><tbody>{rows}</tbody></table>
<footer>{llm_mode} · LLM 호출 {s['calls']} · 실패 {s['failures']} · 버린 항목 {s['discarded']} · 대체 동작 {s['fallbacks']} · version {escape(app_version)}</footer>
</body></html>"""

    return app


def app_from_env() -> FastAPI:
    """uvicorn 진입점: `uvicorn app.main:app_from_env --factory`"""
    return create_app(send=build_send_from_env(os.environ), ecampus=build_ecampus_from_env(os.environ))
