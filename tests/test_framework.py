"""Unit tests for the core framework: structured validation + self-repair,
tool schema/dispatch, the dead-loop valve, and the trace store."""

import tempfile

import pytest

from core.agent_loop import AgentLoop
from core.config import load_config
from core.llm.factory import LLMBundle, build_bundle
from core.llm.mock import MockLLMClient
from core.llm.utils import extract_json, llm_json
from core.schema import LLMResponse, PlannerOutput, ToolCall
from core.tool import ToolRegistry, tool
from core.trace import TraceStore
from pydantic import BaseModel


def _cfg():
    c = load_config()
    c.max_rounds = 6
    c.dead_loop_threshold = 2
    return c


def test_extract_json_strips_fences_and_prose():
    assert extract_json('blah ```json\n{"a": 1}\n``` trailing') == '{"a": 1}'
    assert extract_json('text [1,2,3] more') == "[1,2,3]"


def test_llm_json_self_repairs_on_invalid_then_valid():
    client = MockLLMClient(scripted=[
        LLMResponse(text="totally not json"),
        LLMResponse(text='{"search_keywords":["rag"],"target_count":3}'),
    ])
    out = llm_json(client, "sys", {"need": "x"}, PlannerOutput)
    assert isinstance(out, PlannerOutput)
    assert out.search_keywords == ["rag"] and out.target_count == 3


def test_llm_json_raises_after_repair_budget():
    from core.errors import LLMError

    client = MockLLMClient(scripted=[LLMResponse(text="nope"), LLMResponse(text="still nope")])
    with pytest.raises(LLMError):
        llm_json(client, "sys", {}, PlannerOutput)


class _In(BaseModel):
    name: str


def test_tool_schema_and_validation_error():
    reg = ToolRegistry().register(
        tool("greet", "greet someone", _In)(lambda ctx, a: {"summary": a.name})
    )
    sch = reg.openai_schemas()[0]
    assert sch["function"]["name"] == "greet"
    assert "name" in sch["function"]["parameters"]["properties"]

    from core.errors import ToolValidationError

    with pytest.raises(ToolValidationError):
        reg.dispatch("greet", {"wrong": 1}, ctx=None)  # missing required 'name'


def test_dead_loop_valve_breaks_repeated_identical_calls():
    cfg = _cfg()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))

    class _A(BaseModel):
        pass

    reg = ToolRegistry().register(
        tool("noop", "does nothing", _A)(lambda ctx, a: {"summary": "ok"})
    )
    call = LLMResponse(tool_calls=[ToolCall(id="x", name="noop", arguments={})],
                       finish_reason="tool_calls")
    scripted = [call, call, call, LLMResponse(text="done")]
    bundle = LLMBundle(main=MockLLMClient(scripted=scripted),
                       reviewer=MockLLMClient(), mock_mode=True)
    ctx = AgentLoop(cfg, bundle, reg, tracer).run("q", "deadloop")
    kinds = [e["kind"] for e in tracer.get_events("deadloop")]
    assert "dead_loop" in kinds
    assert ctx.final_text == "done"


def test_factory_mock_mode_reflects_main_only(monkeypatch):
    """Regression: a missing reviewer key must NOT force the whole system into
    mock — it only disables cross-model review. Search providers key off
    mock_mode, so conflating the two silently disabled real search.

    Strip every known reviewer-side env var (any of them satisfies the
    configured reviewer provider) so the assertion holds regardless of which
    provider is selected in config.yaml today (openai/gemini/...)."""
    cfg = load_config()
    tr = TraceStore(tempfile.mktemp(suffix=".db"))

    for k in ("DASHSCOPE_API_KEY", "OPENAI_API_KEY", "GEMINI_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    b = build_bundle(cfg, tr)
    assert b.mock_mode is True and b.reviewer_mock is True

    # main key present, reviewer key still absent (no network on construction)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "fake-key-no-network")
    b2 = build_bundle(cfg, tr)
    assert b2.mock_mode is False and b2.reviewer_mock is True


def test_trace_store_roundtrip_and_pubsub():
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    tracer.create_run("s", "q", True)
    q = tracer.subscribe("s")
    tracer.log_event("s", "round_start", "orchestrator", {"round": 1})
    tracer.log_llm_call("s", 1, "orchestrator", "mock", "m", {"messages": []},
                        {"text": "hi"}, "stop", {"total_tokens": 5}, 12, None, "t")
    assert q.get_nowait()["kind"] == "round_start"
    assert len(tracer.get_llm_calls("s")) == 1
    assert tracer.get_run("s")["mock_mode"] == 1
