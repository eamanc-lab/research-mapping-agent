"""The three challenge test cases.

  case 1  normal happy path (heuristic mock, full loop)
  case 2  reviewer flags insufficient evidence -> triggers a second search,
          and a candidate that gains evidence then passes
  case 3  a poisoned/hallucinated candidate (dangling citation) is caught by
          the deterministic reviewer gate and dropped from the report
"""

import tempfile

from core.agent_loop import AgentLoop, RunContext
from core.config import ROOT, load_config
from core.llm.factory import LLMBundle, build_mock_bundle
from core.llm.mock import MockLLMClient
from core.schema import (
    CandidateRecord,
    EvidenceSpan,
    FinalReport,
    RankedCandidate,
    SourceDoc,
)
from core.trace import TraceStore
from nodes import build_registry


def _bundle_ctx(sid="sid"):
    cfg = load_config()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    bundle = LLMBundle(main=MockLLMClient(), reviewer=MockLLMClient(), mock_mode=True)
    ctx = RunContext(sid, "q", cfg, bundle, tracer)
    return ctx, build_registry()


# --------------------------------------------------------------------------- #
def test_case1_happy_path_full_loop():
    cfg = load_config()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    # Force deterministic offline mode (fully decorated, so the logging/trace
    # path is exercised) — never hits network nor depends on a local .env.
    bundle = build_mock_bundle(cfg, tracer)

    loop = AgentLoop(cfg, bundle, build_registry(), tracer)
    ctx = loop.run("我们想找 5 位在 AI Agent / RAG / LangGraph 方向有实战经验的中文开发者")

    assert ctx.report is not None
    assert len(ctx.report.ranked_candidates) >= 1
    valid = ctx.source_ids()
    for rc in ctx.report.ranked_candidates:
        assert rc.candidate.evidence, "every recommended candidate must have evidence"
        for e in rc.candidate.evidence:
            assert e.source_id in valid, "no dangling citations allowed"
    # final artifact is schema-valid (structured validation guarantee)
    FinalReport.model_validate_json(ctx.report.model_dump_json())
    assert (ROOT / "runs" / f"{ctx.session_id}.md").exists()
    kinds = [e["kind"] for e in tracer.get_events(ctx.session_id)]
    assert "run_end" in kinds and "tool_result" in kinds
    assert len(tracer.get_llm_calls(ctx.session_id)) > 0


# --------------------------------------------------------------------------- #
def test_case2_insufficient_evidence_triggers_second_search():
    ctx, reg = _bundle_ctx("case2")
    ctx.add_sources([SourceDoc(id="", url="u1", title="t",
                               source_type="mock", raw_text="{}")])  # -> S1
    ok = CandidateRecord(id="c1", name="OK",
                         evidence=[EvidenceSpan(source_id="S1", quote="solid")])
    thin = CandidateRecord(id="c2", name="Thin")  # zero evidence
    ctx.candidates = [ok, thin]
    ctx.ranked = [RankedCandidate(candidate=ok), RankedCandidate(candidate=thin)]

    res = reg.dispatch("review_candidates", {}, ctx)
    verds = {v.candidate_id: v for v in ctx.reviews}
    assert verds["c2"].verdict == "insufficient_evidence"
    assert verds["c2"].needs_research is True
    assert res["model_view"]["needs_second_search"] is True

    # second search delivered evidence -> re-review now passes
    thin.evidence = [EvidenceSpan(source_id="S1", quote="now corroborated")]
    reg.dispatch("review_candidates", {}, ctx)
    assert {v.candidate_id: v for v in ctx.reviews}["c2"].verdict == "pass"


# --------------------------------------------------------------------------- #
def test_case4_session_followup_keeps_context():
    """The whole run becomes session context; a follow-up continues the same
    transcript (progressive disclosure) and is itself traced/persisted."""
    cfg = load_config()
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    loop = AgentLoop(cfg, build_mock_bundle(cfg, tracer), build_registry(), tracer)

    ctx = loop.run("找 3 位 LangGraph 方向的中文开发者", "s_fu")
    assert ctx.report is not None
    conv = tracer.get_conversation("s_fu")
    assert conv and conv[0]["role"] == "system"
    assert any(m["role"] == "tool" for m in conv)  # tool transcript persisted
    n0 = len(conv)

    f = loop.follow_up("s_fu", "排名第一的是谁？")
    assert f.final_text  # a conversational answer was produced
    conv2 = tracer.get_conversation("s_fu")
    assert len(conv2) > n0  # same transcript extended, not a fresh run
    kinds = [e["kind"] for e in tracer.get_events("s_fu")]
    assert "followup_start" in kinds and kinds.count("run_end") >= 2

    # single-call inspect (backs the trace detail/replay modal)
    calls = tracer.get_llm_calls("s_fu")
    one = tracer.get_llm_call(calls[0]["id"])
    assert one and one["request_json"]


def test_case3_hallucination_caught_and_dropped():
    ctx, reg = _bundle_ctx("case3")
    ctx.add_sources([SourceDoc(id="", url="u1", title="real",
                               source_type="mock", raw_text="{}")])  # -> S1
    good = CandidateRecord(id="g", name="Real",
                           evidence=[EvidenceSpan(source_id="S1", quote="real quote")])
    fake = CandidateRecord(id="b", name="Fabricated",
                           evidence=[EvidenceSpan(source_id="S99", quote="invented")])
    ctx.candidates = [good, fake]
    ctx.ranked = [RankedCandidate(candidate=good, rank=1),
                  RankedCandidate(candidate=fake, rank=2)]

    reg.dispatch("review_candidates", {}, ctx)
    verds = {v.candidate_id: v for v in ctx.reviews}
    assert verds["b"].verdict == "hallucination"  # deterministic gate caught it

    reg.dispatch("write_report", {}, ctx)
    ids = [rc.candidate.id for rc in ctx.report.ranked_candidates]
    assert "b" not in ids and "g" in ids
    assert any(e["kind"] == "report_drop" for e in ctx.tracer.get_events("case3"))
