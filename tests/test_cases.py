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
    LLMResponse,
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
    ctx.add_sources([SourceDoc(  # raw_text now contains both quotes (grounding)
        id="", url="u1", title="t", source_type="mock",
        raw_text="OK is solid; subsequently now corroborated by more sources")])  # -> S1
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
    ctx.add_sources([SourceDoc(  # good's quote is verbatim here; fake cites S99
        id="", url="u1", title="real", source_type="mock",
        raw_text="this is a real quote present in the source")])  # -> S1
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


def test_case5_fabricated_quote_on_real_source_is_stripped():
    """P0-1 grounding: a candidate that cites a REAL source_id but with a
    quote that does NOT appear in that source must be dropped; a candidate
    whose quote IS verbatim in the source survives. (Closes the gap where
    'deterministic citation check' only verified source_id existence.)"""
    import json

    ctx, reg = _bundle_ctx("case5")
    ctx.add_sources([SourceDoc(id="", url="https://example.com/a",
                               title="Alice", source_type="mock",
                               raw_text="Alice ships a production RAG agent with tests.")])  # -> S1
    scripted = json.dumps({"candidates": [
        {"id": "real", "name": "Grounded",
         "evidence": [{"source_id": "S1",
                       "quote": "Alice ships a production RAG agent with tests.",
                       "url": "https://example.com/a"}]},
        {"id": "fake", "name": "Fabricated",
         "evidence": [{"source_id": "S1",          # real id …
                       "quote": "Bob single-handedly invented AGI in 2031.",  # … fabricated quote
                       "url": ""}]},
    ]}, ensure_ascii=False)
    ctx.bundle.main = MockLLMClient(scripted=[LLMResponse(text=scripted)])

    reg.dispatch("extract_candidates", {"max_candidates": 10}, ctx)

    ids = {c.id for c in ctx.candidates}
    assert "real" in ids, "verbatim-grounded quote must survive"
    assert "fake" not in ids, "fabricated quote on a real source_id must be dropped"
    kinds = [e["kind"] for e in ctx.tracer.get_events("case5")]
    assert "citation_drop" in kinds


def test_case6_ranker_evidence_ids_validated_and_missing_dim_explicit():
    """P0-2: a dimension whose evidence_ids don't belong to the candidate is
    stripped + down-weighted + annotated (can't inflate the total); a missing
    dimension is recorded as an explicit annotated 0, never a silent 0."""
    import json

    from core.schema import DIMENSIONS

    ctx, reg = _bundle_ctx("case6")
    ctx.add_sources([SourceDoc(id="", url="u", source_type="mock",
                               raw_text="grounded")])  # -> S1
    ctx.candidates = [CandidateRecord(
        id="x", name="X", confidence="high",
        evidence=[EvidenceSpan(source_id="S1", quote="grounded")])]
    scripted = json.dumps({"scored": [{
        "candidate_id": "x", "recommendation_reason": "because",
        "dimension_scores": [
            {"dimension": "direction_match", "score": 90, "reason": "dm",
             "evidence_ids": ["S99"]},                       # not this candidate's
            {"dimension": "engineering_depth", "score": 80, "reason": "ed",
             "evidence_ids": ["S1"]},                          # valid
        ]}]}, ensure_ascii=False)                              # 3 dims missing
    ctx.bundle.main = MockLLMClient(scripted=[LLMResponse(text=scripted)])

    reg.dispatch("score_and_rank", {}, ctx)

    assert len(ctx.ranked) == 1 and ctx.ranked[0].candidate.id == "x"
    dims = {d.dimension: d for d in ctx.ranked[0].dimension_scores}
    assert set(dims) == set(DIMENSIONS), "all 5 dims present, none silently dropped"
    assert dims["direction_match"].evidence_ids == []
    assert dims["direction_match"].score == 54.0          # 90 × 0.6 penalty
    assert "无可溯源证据" in dims["direction_match"].reason
    assert dims["engineering_depth"].evidence_ids == ["S1"]
    assert dims["engineering_depth"].score == 80.0
    for miss in ("risk_management", "work_habits", "influence_evidence"):
        assert dims[miss].score == 0.0 and "缺维度" in dims[miss].reason
    assert "缺维度" in ctx.ranked[0].recommendation_reason
    assert any(e["kind"] == "score_evidence_strip"
               for e in ctx.tracer.get_events("case6"))


def _ranked_one(sid):
    """ctx with a single grounded ranked candidate, ready for review."""
    ctx, reg = _bundle_ctx(sid)
    ctx.add_sources([SourceDoc(id="", url="u", source_type="mock",
                               raw_text="Carol leads a real project")])  # -> S1
    cand = CandidateRecord(id="c", name="Carol",
                           evidence=[EvidenceSpan(source_id="S1",
                                                  quote="Carol leads a real project")])
    ctx.candidates = [cand]
    ctx.ranked = [RankedCandidate(candidate=cand)]
    return ctx, reg


def test_case7_reviewer_fail_closed_marks_unreviewed_never_pass():
    """P0-3: a candidate the semantic reviewer skips, or any candidate when
    the reviewer LLM errors, must be `unreviewed` (NOT `pass`) — silence is
    never approval. Deterministic layer having passed is not enough."""
    import json

    # (a) reviewer returns valid JSON but omits the candidate -> unreviewed
    ctx, reg = _ranked_one("case7a")
    ctx.bundle.reviewer = MockLLMClient(
        scripted=[LLMResponse(text=json.dumps({"verdicts": []}))])
    reg.dispatch("review_candidates", {}, ctx)
    v = {x.candidate_id: x for x in ctx.reviews}["c"]
    assert v.verdict == "unreviewed" and v.verdict != "pass"
    assert any(e["kind"] == "reviewer_skipped"
               for e in ctx.tracer.get_events("case7a"))

    # (b) reviewer LLM unparseable -> exception -> unreviewed (not pass)
    ctx2, reg2 = _ranked_one("case7b")
    ctx2.bundle.reviewer = MockLLMClient(scripted=[
        LLMResponse(text="NOT JSON AT ALL"),
        LLMResponse(text="STILL NOT JSON"),
    ])
    reg2.dispatch("review_candidates", {}, ctx2)
    v2 = {x.candidate_id: x for x in ctx2.reviews}["c"]
    assert v2.verdict == "unreviewed" and v2.verdict != "pass"
    assert any(e["kind"] == "reviewer_llm_failed"
               for e in ctx2.tracer.get_events("case7b"))

    # reporter keeps an unreviewed candidate but down-grades + annotates it
    reg2.dispatch("write_report", {}, ctx2)
    rc = ctx2.report.ranked_candidates[0]
    assert rc.candidate.confidence == "low"
    assert any("未完成语义复核" in r for r in rc.candidate.risks)
