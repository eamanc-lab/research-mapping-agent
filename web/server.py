"""FastAPI app: runs the agent and streams its trace live (SSE), plus a
debug/replay console over the trace store. Single-process, no build step —
the frontend is vanilla HTML/CSS/JS served from web/."""

from __future__ import annotations

import json
import threading
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from cli import build
from core.config import ROOT

app = FastAPI(title="Research Mapping Agent")
WEB = ROOT / "web"
_state: dict = {}
_lock = threading.Lock()

# --- resource / abuse bounds --------------------------------------------- #
MAX_QUERY_CHARS = 4000          # input length cap (run + followup)
MAX_INFLIGHT = 4                # concurrent run/followup ceiling
_io_lock = threading.Lock()
_inflight: set[str] = set()                    # keys currently running
_cancels: dict[str, threading.Event] = {}      # session_id -> cancel switch


def _is_local(request: Request) -> bool:
    """`/api/replay_call` re-issues arbitrary prompts against the paid model —
    restrict it to a loopback client with no cross-site Origin."""
    host = (request.client.host if request.client else "") or ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        return False
    origin = request.headers.get("origin") or ""
    return not origin or origin.startswith(
        ("http://127.0.0.1", "http://localhost", "http://[::1]"))


def _get() -> dict:
    with _lock:
        if "loop" not in _state:
            cfg, tracer, bundle, loop = build()
            _state.update(cfg=cfg, tracer=tracer, bundle=bundle, loop=loop)
    return _state


app.mount("/static", StaticFiles(directory=str(WEB / "static")), name="static")


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(WEB / "index.html"))


@app.get("/api/status")
def api_status():
    """Surfaces the current mock posture so the UI can banner the page on
    first load — without it the user has to submit a query just to learn
    whether the answers will be real or deterministic offline fixtures."""
    st = _get()
    cfg = st["cfg"]
    bundle = st["bundle"]
    # Reviewer-side env name depends on which provider is configured
    rev_env_by_prov = {
        "gemini": "GEMINI_API_KEY",
        "openai": "OPENAI_API_KEY",
        "qwen": "DASHSCOPE_API_KEY",
    }
    return {
        "mock_mode": bundle.mock_mode,         # main loop fell back to mock
        "reviewer_mock": bundle.reviewer_mock, # cross-model review degraded
        "main_provider": cfg.main.provider,
        "main_model": cfg.main.model,
        "reviewer_provider": cfg.reviewer.provider,
        "reviewer_model": cfg.reviewer.model,
        "reviewer_env_name": rev_env_by_prov.get(
            cfg.reviewer.provider,
            f"{cfg.reviewer.provider.upper()}_API_KEY"),
    }


class RunReq(BaseModel):
    query: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)


@app.post("/api/run")
def api_run(req: RunReq):
    st = _get()
    with _io_lock:
        if len(_inflight) >= MAX_INFLIGHT:
            return JSONResponse(
                {"error": "服务繁忙：并发运行已达上限，请稍后重试"},
                status_code=429)
        sid = uuid.uuid4().hex[:12]
        cancel = threading.Event()
        _inflight.add(sid)
        _cancels[sid] = cancel

    def go() -> None:
        try:
            st["loop"].run(req.query, sid, cancel=cancel)
        except Exception:  # the loop already persists/finishes on error
            pass
        finally:
            with _io_lock:
                _inflight.discard(sid)
                _cancels.pop(sid, None)

    threading.Thread(target=go, daemon=True).start()
    return {
        "session_id": sid,
        "mock_mode": st["bundle"].mock_mode,
        "reviewer_mock": st["bundle"].reviewer_mock,
    }


class OutreachApproveReq(BaseModel):
    sid: str = Field(..., min_length=1, max_length=128)
    candidate_id: str = Field(..., min_length=1, max_length=128)
    edited_md: str = Field(default="", max_length=8000)


@app.post("/api/outreach/approve")
def api_outreach_approve(req: OutreachApproveReq, request: Request):
    """HITL approve gate — the spec's *"user confirmation before sending"*.
    Flips `OutreachDraft.approved` to True on the persisted run, optionally
    saving an edited body. Loopback-only so a stray click from outside the
    user's own browser cannot rubber-stamp drafts."""
    if not _is_local(request):
        return JSONResponse({"ok": False, "error": "loopback only"},
                            status_code=403)
    tracer = _get()["tracer"]
    # The user can hit "approve" while the follow-up that created the draft
    # is still finishing its closing turn — meaning the result_json hasn't
    # been persisted yet. Wait briefly for the run to land before declaring
    # 404; total budget ~6s, which comfortably covers a typical follow-up
    # finishing the orchestrator's wrap-up sentence.
    run = None
    report: dict | None = None
    for _ in range(6):
        run = tracer.get_run(req.sid)
        if run and run.get("result_json"):
            try:
                report = json.loads(run["result_json"])
                drafts = report.get("outreach") or {}
                if drafts.get(req.candidate_id):
                    break
            except Exception:
                report = None
        time.sleep(1.0)
    if not run or not run.get("result_json") or report is None:
        return JSONResponse({"ok": False, "error": "run not found / not finished (try again in a moment)"},
                            status_code=404)
    drafts = report.get("outreach") or {}
    draft = drafts.get(req.candidate_id)
    if not draft:
        return JSONResponse({"ok": False, "error": "no draft for this candidate; "
                                                     "call compose_outreach first"},
                            status_code=404)
    draft["approved"] = True
    draft["approved_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    if req.edited_md:
        draft["edited_md"] = req.edited_md
    report["outreach"] = drafts
    # Re-persist the modified report_json to the run row. We re-render the
    # report markdown so the new "联系话术草稿" appendix shows up.
    new_json = json.dumps(report, ensure_ascii=False, indent=2)
    new_md = _render_with_outreach(report)
    tracer.finish_run(req.sid, run.get("status", "completed"), new_md, new_json)
    return {"ok": True, "candidate_id": req.candidate_id,
            "approved_at": draft["approved_at"]}


def _render_with_outreach(report: dict) -> str:
    """Cheap re-render: take the canonical zh-CN report.md if it's already
    rendered, and tack on an `## 联系话术（人工已确认）` appendix listing every
    approved draft. Avoids reconstructing the whole FinalReport object."""
    from core.schema import FinalReport
    from nodes.reporter import render_markdown
    try:
        rep = FinalReport.model_validate(report)
        return render_markdown(rep)
    except Exception:
        # fall back to the stored md if model_validate hates something
        return report.get("query", "")


@app.post("/api/cancel/{sid}")
def api_cancel(sid: str):
    with _io_lock:
        ev = _cancels.get(sid)
    if ev is None:
        return JSONResponse({"ok": False, "error": "该会话无进行中的运行"},
                            status_code=404)
    ev.set()
    return {"ok": True, "session_id": sid}


def _sse(ev: dict) -> str:
    return f"data: {json.dumps(ev, ensure_ascii=False, default=str)}\n\n"


@app.get("/api/stream/{sid}")
def api_stream(sid: str, since: float = 0.0) -> StreamingResponse:
    """`since` lets a follow-up turn stream only its new events instead of
    replaying the whole prior run (client passes the last ts it has seen)."""
    tracer = _get()["tracer"]

    def gen():
        q = tracer.subscribe(sid)
        try:
            sent: set[float] = set()
            # STRICT >: an event exactly at `since` is the prior run's terminal
            # event (already on the client). Including it would put a stale
            # run_end into a follow-up stream and make `done` fire immediately,
            # skipping the follow-up's real events. Strict is correct here.
            hist = [e for e in tracer.get_events(sid) if e["ts"] > since]
            for ev in hist:
                sent.add(ev["ts"])
                yield _sse(ev)
            done = any(e["kind"] in ("run_end", "run_error") for e in hist)
            while not done:
                try:
                    ev = q.get(timeout=20)
                except Exception:
                    yield ": keepalive\n\n"
                    continue
                if ev["ts"] <= since or ev["ts"] in sent:
                    continue
                sent.add(ev["ts"])
                yield _sse(ev)
                if ev["kind"] in ("run_end", "run_error"):
                    done = True
            yield _sse({"kind": "done", "node": "", "ts": time.time(), "payload": {}})
        finally:
            tracer.unsubscribe(sid, q)

    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/api/run/{sid}")
def api_get_run(sid: str):
    r = _get()["tracer"].get_run(sid)
    if not r:
        return JSONResponse({"error": "not found"}, status_code=404)
    return r


@app.get("/api/runs")
def api_runs() -> list:
    return _get()["tracer"].list_runs()


@app.get("/api/trace/{sid}")
def api_trace(sid: str) -> dict:
    t = _get()["tracer"]
    return {
        "run": t.get_run(sid),
        "events": t.get_events(sid),
        "llm_calls": t.get_llm_calls(sid),
    }


# --- session follow-up (progressive disclosure / Q&A over the report) ----- #
class FollowReq(BaseModel):
    session_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=MAX_QUERY_CHARS)


@app.post("/api/followup")
def api_followup(req: FollowReq):
    st = _get()
    key = f"fu:{req.session_id}"
    with _io_lock:
        if len(_inflight) >= MAX_INFLIGHT:
            return JSONResponse(
                {"error": "服务繁忙：并发已达上限，请稍后重试"}, status_code=429)
        cancel = threading.Event()
        _inflight.add(key)
        _cancels[req.session_id] = cancel

    def go() -> None:
        try:
            st["loop"].follow_up(req.session_id, req.message, cancel=cancel)
        except Exception:  # follow_up persists/finishes on error itself
            pass
        finally:
            with _io_lock:
                _inflight.discard(key)
                _cancels.pop(req.session_id, None)

    threading.Thread(target=go, daemon=True).start()
    return {"ok": True, "session_id": req.session_id}


# --- single LLM call inspect + replay (看日志 / 回测) --------------------- #
@app.get("/api/llm_call/{call_id}")
def api_llm_call(call_id: int):
    c = _get()["tracer"].get_llm_call(call_id)
    if not c:
        return JSONResponse({"error": "not found"}, status_code=404)
    return c


class ReplayReq(BaseModel):
    messages: list
    tools: list | None = None
    temperature: float | None = None
    max_tokens: int | None = None


@app.post("/api/replay_call")
def api_replay_call(req: ReplayReq, request: Request):
    """Re-issue one (optionally edited) chat-completion request against the
    configured provider. This hits the *paid* model with arbitrary content,
    so it is localhost-only and bounded. The call is itself logged
    (source=playground)."""
    if not _is_local(request):
        return JSONResponse(
            {"ok": False, "error": "重放接口仅限本机访问（localhost）"},
            status_code=403)
    msgs = req.messages or []
    if not isinstance(msgs, list) or not msgs or len(msgs) > 80:
        return {"ok": False, "error": "messages 非法或过多（上限 80 条）"}
    if len(json.dumps(msgs, default=str)) > 200_000:
        return {"ok": False, "error": "请求体过大（上限 200k 字符）"}
    mx = req.max_tokens if (isinstance(req.max_tokens, int)
                            and 0 < req.max_tokens <= 8192) else 4096
    st = _get()
    try:
        resp = st["bundle"].main.generate(
            msgs, tools=req.tools,
            temperature=req.temperature, max_tokens=mx,
            meta={"session_id": f"playground-{uuid.uuid4().hex[:8]}", "round": 0,
                  "node": "playground", "source": "playground"},
        )
        return {
            "ok": True, "text": resp.text,
            "tool_calls": [tc.model_dump() for tc in resp.tool_calls],
            "finish_reason": resp.finish_reason, "usage": resp.usage.model_dump(),
            "provider": resp.provider, "model": resp.model,
        }
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}
