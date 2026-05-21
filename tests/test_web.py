"""FastAPI smoke tests — deliberately exercise only paths that do NOT spawn a
real model run (no network in CI): static serving, input validation, the
cancel guard and the localhost-only replay guard. (`/api/run`'s happy path is
covered by the full-loop tests via AgentLoop directly.)"""

from fastapi.testclient import TestClient

from web.server import app

client = TestClient(app)


def test_index_served():
    r = client.get("/")
    assert r.status_code == 200 and "Research Mapping Agent" in r.text


def test_runs_list_ok():
    r = client.get("/api/runs")
    assert r.status_code == 200 and isinstance(r.json(), list)


def test_run_rejects_empty_and_oversized_query():
    # pydantic validation happens BEFORE the run thread is ever spawned
    assert client.post("/api/run", json={"query": ""}).status_code == 422
    assert client.post("/api/run",
                        json={"query": "x" * 5000}).status_code == 422


def test_cancel_unknown_session_404():
    r = client.post("/api/cancel/does-not-exist")
    assert r.status_code == 404 and r.json()["ok"] is False


def test_replay_call_is_localhost_only():
    # TestClient's client host is "testclient" → not loopback → must be 403,
    # and crucially this is rejected BEFORE the paid model is ever called
    r = client.post("/api/replay_call", json={"messages": [{"role": "user",
                                                            "content": "hi"}]})
    assert r.status_code == 403
    assert "localhost" in r.json()["error"] or "本机" in r.json()["error"]
