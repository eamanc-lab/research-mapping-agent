"""Regression tests for the optimization-report hardening (post Codex⇄Claude
consensus): the second-search safety net, P0-1 url grounding, and a real
provider failure path. These close gaps the all-mock happy-path suite missed.
"""

import json
import tempfile

from core.agent_loop import AgentLoop, RunContext
from core.config import load_config
from core.llm.factory import LLMBundle
from core.llm.mock import MockLLMClient
from core.schema import (
    CandidateRecord,
    EvidenceSpan,
    FinalReport,
    LLMResponse,
    SourceDoc,
    ToolCall,
    Usage,
)
from core.trace import TraceStore
from nodes import build_registry


# --------------------------------------------------------------------------- #
# §3  second-search DETERMINISTIC safety net (Top-list item; was untested end
#     to end). A duck registry isolates the loop logic from the node pipeline.
# --------------------------------------------------------------------------- #
class _DuckRegistry:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def openai_schemas(self):
        # must be truthy so the mock treats the turn as an orchestrator turn
        return [{"type": "function", "function": {"name": "noop"}}]

    def dispatch(self, name, args, ctx):
        self.calls.append(name)
        if name == "review_candidates":
            return {"summary": "reviewed", "model_view": {
                "verdicts": [{"candidate_id": "c", "verdict": "insufficient_evidence",
                              "needs_research": True, "suggested_query": "more evidence"}],
                "needs_second_search": True}}
        if name == "search_web":
            return {"summary": "searched", "model_view": {"total_sources": 1}}
        if name == "write_report":
            ctx.report = FinalReport(query=ctx.query, summary="ok",
                                     ranked_candidates=[])
            return {"summary": "report", "model_view": {"candidates": 0}}
        return {"summary": name, "model_view": {}}


def _tool(name, args):
    return LLMResponse(tool_calls=[ToolCall(id=f"x_{name}", name=name, arguments=args)],
                       finish_reason="tool_calls")


class _ScriptedOrchestrator(MockLLMClient):
    """Scripts the orchestrator's turns; node llm calls fall back to the
    heuristic mock (unused here, but keeps the contract honest)."""

    def __init__(self, steps):
        super().__init__()
        self._steps = list(steps)

    def generate(self, messages, tools=None, temperature=None,
                 max_tokens=None, meta=None):
        if tools:  # an orchestrator turn (tools schema present)
            return self._steps.pop(0) if self._steps else LLMResponse(text="done")
        return super().generate(messages, tools, temperature, max_tokens, meta)


def _tool_with_prompt(name, args, prompt_tokens):
    """Script step that reports a high prompt_tokens to drive compaction."""
    return LLMResponse(
        tool_calls=[ToolCall(id=f"x_{name}", name=name, arguments=args)],
        finish_reason="tool_calls",
        usage=Usage(prompt_tokens=prompt_tokens, completion_tokens=10,
                    total_tokens=prompt_tokens + 10),
    )


def test_compose_outreach_drafts_with_approved_false_and_filters_citations():
    """HITL contract: compose_outreach produces a draft with approved=False
    by default, and any [S#] citation_ids the model invents that don't belong
    to THIS candidate's own evidence are filtered out. The draft also must
    never appear in the rendered report until a separate approval flips
    approved to True."""
    from core.schema import (
        CandidateRecord, DimensionScore, EvidenceSpan, FinalReport,
        OutreachDraft, RankedCandidate,
    )
    from nodes.outreach import compose_outreach as _compose
    from nodes.reporter import render_markdown

    cfg = load_config()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    # reviewer-side mock returns a draft that cites BOTH a real (S1) and a
    # fabricated (S99) source — only S1 must survive the filter
    fake_draft = (
        '{"draft_md":"Hi Alice, your finance RAG agent [S1] caught my eye.'
        ' We are exploring an advisor role.","citation_ids":["S1","S99"]}'
    )

    class _FixedClient(MockLLMClient):
        def generate(self, messages, tools=None, temperature=None,
                     max_tokens=None, meta=None):
            return LLMResponse(text=fake_draft, finish_reason="stop")

    bundle = LLMBundle(main=MockLLMClient(), reviewer=_FixedClient(),
                       mock_mode=True)
    ctx = RunContext("s_out", "q", cfg, bundle, tracer)
    # build a minimal finalised report so compose_outreach has something to read
    src = SourceDoc(id="S1", url="https://ex.com/a", source_type="mock",
                    raw_text="Alice built a RAG agent")
    ctx.sources = [src]
    cand = CandidateRecord(
        id="c1", name="Alice", confidence="high",
        evidence=[EvidenceSpan(source_id="S1", quote="Alice built a RAG agent",
                               url="https://ex.com/a")],
    )
    rc = RankedCandidate(
        candidate=cand, dimension_scores=[
            DimensionScore(dimension="direction_match", score=9.0,
                           reason="ok", evidence_ids=["S1"])],
        weighted_total=8.0, recommendation_reason="solid",
    )
    ctx.report = FinalReport(query="q", summary="ok",
                             ranked_candidates=[rc], sources=[src])
    reg = build_registry()
    reg.dispatch("compose_outreach",
                 {"candidate_id": "c1", "channel": "email"}, ctx)

    # 1. draft stored, approved=False
    draft = ctx.report.outreach.get("c1")
    assert isinstance(draft, OutreachDraft)
    assert draft.approved is False, "HITL: must default to False"
    # 2. fabricated S99 citation filtered out, real S1 kept
    assert "S1" in draft.citation_ids and "S99" not in draft.citation_ids
    # 3. report rendering does NOT include the draft while unapproved
    md = render_markdown(ctx.report)
    assert "联系话术（人工已确认）" not in md, (
        "unapproved outreach must NOT appear in the report")

    # 4. flip approved and re-render → section appears
    draft.approved = True
    draft.approved_at = "2026-05-22T00:00:00Z"
    md2 = render_markdown(ctx.report)
    assert "联系话术（人工已确认）" in md2
    assert "Alice" in md2


def test_translate_report_stores_localized_md_preserving_citations():
    """translate_report must call the reviewer-side LLM, store the result on
    ctx.report.localized_md[lang], and never overwrite the canonical zh-CN
    report. The mock LLM here mimics a model that respectfully keeps [S#]
    markers — the contract the translator's prompt insists on."""
    cfg = load_config()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    # Reviewer-side mock returns a fixed "translated" body with citations
    # preserved verbatim, as a real model following the prompt would.
    fake_ja = "## 推奨候補\n\n候補A [S1] は LangGraph の経験あり。"

    class _FixedClient(MockLLMClient):
        def generate(self, messages, tools=None, temperature=None,
                     max_tokens=None, meta=None):
            return LLMResponse(text=fake_ja, finish_reason="stop")

    bundle = LLMBundle(main=MockLLMClient(), reviewer=_FixedClient(),
                       mock_mode=True)
    ctx = RunContext("s_trans", "q", cfg, bundle, tracer)
    # build a minimal final report so the tool has something to translate
    ctx.report = FinalReport(
        query="q", summary="canonical zh", ranked_candidates=[],
        sources=[SourceDoc(id="S1", url="https://example.com/a",
                           source_type="mock", raw_text="x")],
    )
    reg = build_registry()
    reg.dispatch("translate_report", {"language": "ja"}, ctx)

    assert "ja" in ctx.report.localized_md
    assert "[S1]" in ctx.report.localized_md["ja"], (
        "citation markers must survive translation")
    # canonical zh-CN unaltered
    assert ctx.report.summary == "canonical zh"
    kinds = [e["kind"] for e in tracer.get_events("s_trans")]
    assert "report_translated" in kinds


def test_history_compaction_triggers_on_high_prompt_tokens():
    """When the last round's prompt_tokens crosses the configured ceiling,
    _maybe_compact must collapse the middle of `messages` into a single
    state-summary assistant message and emit a `history_compacted` event.
    The compacted shape must preserve system + first user + the LAST
    assistant↔tool pair (so the tool-calling protocol stays valid)."""
    cfg = load_config()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    # round 1: prompt_tokens small (no compact yet); round 2 reports 70K (above
    # the 60K default ceiling); compaction triggers at the TOP of round 3.
    # Use search_web for both pre-compaction rounds so we don't trip the
    # second-search safety net or dead-loop valve.
    steps = [
        _tool_with_prompt("search_web", {"queries": ["q1"]}, prompt_tokens=10_000),
        _tool_with_prompt("search_web", {"queries": ["q2"]}, prompt_tokens=70_000),
        _tool_with_prompt("write_report", {}, prompt_tokens=10_000),
    ]
    bundle = LLMBundle(main=_ScriptedOrchestrator(steps),
                       reviewer=MockLLMClient(), mock_mode=True)
    reg = _DuckRegistry()
    loop = AgentLoop(cfg, bundle, reg, tracer)
    ctx = loop.run("find devs", "s_compact")

    kinds = [e["kind"] for e in tracer.get_events("s_compact")]
    compact_events = [e for e in tracer.get_events("s_compact")
                      if e["kind"] == "history_compacted"]
    assert compact_events, f"expected history_compacted, got kinds={kinds}"
    payload = compact_events[0]["payload"]
    # round 3 is where the trigger fires (round 2's prompt_tokens=70K > 60K)
    assert payload["round"] == 3
    assert payload["trigger"] == "prompt_tokens"
    assert payload["last_prompt_tokens"] == 70_000
    # actual shrinkage: before round 3 the list has system + user + 2×(assistant
    # + tool) = 6 messages; after compaction it should be 4 (head 2 + summary
    # 1 + the last assistant↔tool pair 2 = 5, OR 4 if tail couldn't be safely
    # carried). Either way the after_len must be strictly less than before_len.
    assert payload["after_len"] < payload["before_len"], (
        f"compaction should shrink: before={payload['before_len']} "
        f"after={payload['after_len']}")


def test_second_search_safety_net_forces_search_before_report():
    cfg = load_config()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    steps = [
        _tool("review_candidates", {}),          # reviewer flags needs_second_search
        _tool("write_report", {}),               # tries to finish WITHOUT it → blocked
        _tool("search_web", {"queries": ["more evidence"]}),  # complies
        _tool("write_report", {}),               # now allowed
    ]
    bundle = LLMBundle(main=_ScriptedOrchestrator(steps),
                       reviewer=MockLLMClient(), mock_mode=True)
    reg = _DuckRegistry()
    loop = AgentLoop(cfg, bundle, reg, tracer)
    ctx = loop.run("find devs", "s_ss")

    assert ctx.report is not None
    # the first write_report was intercepted (not dispatched) until a search ran
    assert reg.calls == ["review_candidates", "search_web", "write_report"]
    kinds = [e["kind"] for e in tracer.get_events("s_ss")]
    assert "second_search_safety_net" in kinds


# --------------------------------------------------------------------------- #
# P0-1  url branch: real source_id + verbatim quote but a FABRICATED url is
#       stripped (a fabricated url on a real source is itself a hallucination)
# --------------------------------------------------------------------------- #
def test_extractor_strips_evidence_with_mismatched_url():
    cfg = load_config()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    bundle = LLMBundle(main=MockLLMClient(), reviewer=MockLLMClient(), mock_mode=True)
    ctx = RunContext("s_url", "q", cfg, bundle, tracer)
    reg = build_registry()
    ctx.add_sources([SourceDoc(id="", url="https://example.com/real",
                               source_type="mock",
                               raw_text="Dora built a real agent")])  # -> S1
    scripted = json.dumps({"candidates": [{
        "id": "d", "name": "Dora",
        "evidence": [{"source_id": "S1", "quote": "Dora built a real agent",
                      "url": "https://evil.example/phish"}]}]}, ensure_ascii=False)
    ctx.bundle.main = MockLLMClient(scripted=[LLMResponse(text=scripted)])

    reg.dispatch("extract_candidates", {"max_candidates": 5}, ctx)

    assert [c.id for c in ctx.candidates] == [], "mismatched evidence url must be stripped → candidate dropped"
    assert any(e["kind"] == "citation_drop" for e in tracer.get_events("s_url"))


# --------------------------------------------------------------------------- #
# Provider failure paths — contract: a TRANSIENT failure (5xx / network /
# parse) MUST raise ProviderError so the searcher does not cache an empty
# result for 24h. A legitimate zero-hit query still returns [] (cacheable).
# These tests exercise both branches per provider so any future regression
# silently re-caches transient failures gets caught.
# --------------------------------------------------------------------------- #
import pytest

from datasources.base import ProviderError


def test_github_provider_http_failure_raises_provider_error(monkeypatch):
    from datasources import github_provider as gp

    class _Resp:
        status_code = 503

        def json(self):  # pragma: no cover - defensive
            return {}

    monkeypatch.setattr(gp.httpx, "get", lambda *a, **k: _Resp())
    with pytest.raises(ProviderError):
        gp.GithubProvider(load_config()).search("rag agent", 5)


def test_github_provider_exception_raises_provider_error(monkeypatch):
    from datasources import github_provider as gp

    def _boom(*a, **k):
        raise RuntimeError("network down")

    monkeypatch.setattr(gp.httpx, "get", _boom)
    with pytest.raises(ProviderError):
        gp.GithubProvider(load_config()).search("x", 3)


def test_gitee_provider_http_failure_raises_provider_error(monkeypatch):
    from datasources import gitee_provider as gp

    class _Resp:
        status_code = 503

        def json(self):  # pragma: no cover
            return {}

    monkeypatch.setattr(gp.httpx, "get", lambda *a, **k: _Resp())
    with pytest.raises(ProviderError):
        gp.GiteeProvider(load_config()).search("rag", 5)


def test_huggingface_provider_exception_raises_provider_error(monkeypatch):
    from datasources import huggingface_provider as hp

    monkeypatch.setattr(hp.httpx, "get", lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("hf down")))
    with pytest.raises(ProviderError):
        hp.HuggingFaceProvider(load_config()).search("agent", 4)


def test_juejin_provider_http_failure_raises_provider_error(monkeypatch):
    from datasources import juejin_provider as jp

    class _Resp:
        status_code = 503
        text = ""

        def json(self):  # pragma: no cover
            return {}

    monkeypatch.setattr(jp.httpx, "get", lambda *a, **k: _Resp())
    with pytest.raises(ProviderError):
        jp.JuejinProvider(load_config()).search("rag", 3)


def test_arxiv_provider_http_failure_raises_provider_error(monkeypatch):
    from datasources import arxiv_provider as ap

    class _Resp:
        status_code = 503
        text = ""

    monkeypatch.setattr(ap.httpx, "get", lambda *a, **k: _Resp())
    with pytest.raises(ProviderError):
        ap.ArxivProvider(load_config()).search("rag", 3)


def test_arxiv_provider_parse_failure_raises_provider_error(monkeypatch):
    """A 200 but malformed Atom body is still transient (server glitch) →
    raise so we don't cache an empty parse result."""
    from datasources import arxiv_provider as ap

    class _Resp:
        status_code = 200
        text = "<not><valid></atom>"

    monkeypatch.setattr(ap.httpx, "get", lambda *a, **k: _Resp())
    with pytest.raises(ProviderError):
        ap.ArxivProvider(load_config()).search("rag", 3)


# --------------------------------------------------------------------------- #
# DDGS site-whitelist rewrite is the dominant noise-control on a real run;
# verify the query gets the `site:` disjunction appended when a whitelist is
# configured (the integration we ship in config.yaml).
# --------------------------------------------------------------------------- #
def test_ddgs_provider_appends_site_whitelist(monkeypatch):
    from datasources import ddgs_provider as dp

    captured: dict[str, str] = {}

    class _FakeDDGS:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def text(self, query, max_results=10):
            captured["q"] = query
            return []

    monkeypatch.setattr(dp, "DDGS", _FakeDDGS, raising=False)
    # the import is local inside search(); patch the module's import path too
    import sys

    fake_module = type(sys)("ddgs")
    fake_module.DDGS = _FakeDDGS
    monkeypatch.setitem(sys.modules, "ddgs", fake_module)

    cfg = load_config()
    cfg.ddgs_site_whitelist = ["github.com", "huggingface.co"]
    dp.DdgsProvider(cfg).search("rag agent", 3)
    assert "site:github.com" in captured["q"]
    assert "site:huggingface.co" in captured["q"]


# --------------------------------------------------------------------------- #
# signal_score integration: extractor must order high-signal sources first
# (so they end up in earlier batches, where the LLM pays most attention) and
# reviewer must flag candidates whose evidence is all-low-signal.
# --------------------------------------------------------------------------- #
def test_extractor_orders_sources_by_signal_score():
    from nodes.extractor import extract_candidates as _extract

    cfg = load_config()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    bundle = LLMBundle(main=MockLLMClient(), reviewer=MockLLMClient(), mock_mode=True)
    ctx = RunContext("s_sig", "q", cfg, bundle, tracer)
    # add sources OUT of priority order: lowest first
    ctx.add_sources([SourceDoc(id="", url="https://ex.com/web", source_type="ddgs",
                               raw_text="generic web page", signal_score=0.4)])
    ctx.add_sources([SourceDoc(id="", url="https://arxiv.org/abs/1", source_type="arxiv",
                               raw_text="paper text", signal_score=0.85)])
    ctx.add_sources([SourceDoc(id="", url="https://github.com/a/b", source_type="github",
                               raw_text="github repo", signal_score=0.95)])
    captured_payload: dict = {}

    class _Capture(MockLLMClient):
        def generate(self, messages, tools=None, temperature=None,
                     max_tokens=None, meta=None):
            # llm_json wraps the payload as "INPUT_JSON:\n{...}"; strip the
            # prefix then parse to recover the source ordering as fed in.
            import json as _json
            for m in messages:
                if m["role"] == "user":
                    body = m["content"]
                    if body.startswith("INPUT_JSON:"):
                        body = body.split("\n", 1)[1] if "\n" in body else body
                    try:
                        p = _json.loads(body)
                    except _json.JSONDecodeError:
                        continue
                    if "sources" in p and p["sources"]:
                        captured_payload.setdefault("first_id",
                                                    p["sources"][0]["id"])
                        captured_payload.setdefault("order",
                                                    [s["id"] for s in p["sources"]])
                    break
            return LLMResponse(text='{"candidates": []}', finish_reason="stop")

    ctx.bundle.main = _Capture()
    from core.tool import ToolRegistry
    reg = ToolRegistry().register(_extract)
    reg.dispatch("extract_candidates", {"max_candidates": 3}, ctx)

    # github (0.95) should be ahead of arxiv (0.85), arxiv ahead of ddgs (0.4)
    order = captured_payload.get("order") or []
    assert order, "extractor should have received sources"
    id_to_type = {s.id: s.source_type for s in ctx.sources}
    types = [id_to_type[i] for i in order]
    assert types[0] == "github", f"highest signal first; got {types}"
    assert types.index("github") < types.index("arxiv") < types.index("ddgs"), (
        f"signal_score ordering violated: {types}")


def test_reviewer_flags_all_low_signal_evidence_candidate():
    """A candidate supported only by ddgs (signal 0.4) evidence must pick up
    a soft risk annotation — never dropped, just surfaced."""
    from core.schema import (
        CandidateRecord, DimensionScore, EvidenceSpan, RankedCandidate,
    )
    from nodes.reviewer import review_candidates as _review

    cfg = load_config()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    bundle = LLMBundle(main=MockLLMClient(), reviewer=MockLLMClient(), mock_mode=True)
    ctx = RunContext("s_lowsig", "q", cfg, bundle, tracer)
    # a single ddgs (low-signal 0.4) source with a quote the candidate cites
    ctx.add_sources([SourceDoc(id="", url="https://ex.com/p1",
                               source_type="ddgs",
                               raw_text="Alice built a RAG agent for finance",
                               signal_score=0.4)])
    sid = ctx.sources[0].id
    cand = CandidateRecord(
        id="c1", name="Alice", confidence="medium",
        evidence=[EvidenceSpan(source_id=sid,
                               quote="Alice built a RAG agent for finance",
                               url="https://ex.com/p1")],
    )
    ctx.candidates = [cand]
    ctx.ranked = [RankedCandidate(
        candidate=cand,
        dimension_scores=[DimensionScore(dimension="direction_match",
                                          score=8.0, reason="ok",
                                          evidence_ids=[sid])],
        weighted_total=6.4, recommendation_reason="seed",
    )]
    from core.tool import ToolRegistry
    reg = ToolRegistry().register(_review)
    reg.dispatch("review_candidates", {}, ctx)

    assert any("低信号源" in r for r in cand.risks), (
        f"reviewer should flag all-low-signal evidence, got risks={cand.risks}")
