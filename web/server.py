"""FastAPI app: runs the agent and streams its trace live (SSE), plus a
debug/replay console over the trace store. Single-process, no build step —
the frontend is vanilla HTML/CSS/JS served from web/."""

from __future__ import annotations

import json
import threading
import time
import uuid

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from cli import build
from core.config import ROOT

app = FastAPI(title="Research Mapping Agent")
WEB = ROOT / "web"
_state: dict = {}
_lock = threading.Lock()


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


class RunReq(BaseModel):
    query: str


@app.post("/api/run")
def api_run(req: RunReq) -> dict:
    st = _get()
    sid = uuid.uuid4().hex[:12]

    def go() -> None:
        try:
            st["loop"].run(req.query, sid)
        except Exception:  # the loop already persists/finishes on error
            pass

    threading.Thread(target=go, daemon=True).start()
    return {
        "session_id": sid,
        "mock_mode": st["bundle"].mock_mode,
        "reviewer_mock": st["bundle"].reviewer_mock,
    }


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
    session_id: str
    message: str


@app.post("/api/followup")
def api_followup(req: FollowReq) -> dict:
    st = _get()

    def go() -> None:
        try:
            st["loop"].follow_up(req.session_id, req.message)
        except Exception:  # follow_up persists/finishes on error itself
            pass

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
def api_replay_call(req: ReplayReq) -> dict:
    """Re-issue one (optionally edited) chat-completion request against the
    configured provider. The call is itself logged (source=playground)."""
    st = _get()
    try:
        resp = st["bundle"].main.generate(
            req.messages, tools=req.tools,
            temperature=req.temperature, max_tokens=req.max_tokens,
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
