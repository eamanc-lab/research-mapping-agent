"""Lightweight evaluation harness (challenge "测试与评估").

Runs the deterministic mock pipeline + the adversarial cases and reports four
quality metrics:

  * schema_compliance       — final report validates against the schema
  * dangling_citation_rate  — fraction of evidence pointing to a missing source
  * hallucination_caught    — the poisoned candidate is flagged & dropped
  * second_search_triggered — thin evidence asks for a second search

Run directly:  python -m tests.eval
"""

from __future__ import annotations

import tempfile

from core.agent_loop import AgentLoop, RunContext
from core.config import load_config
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


def evaluate() -> dict[str, float | bool]:
    cfg = load_config()

    # 1) full pipeline, forced deterministic offline (hermetic harness)
    tracer = TraceStore(tempfile.mktemp(suffix=".db"))
    bundle = build_mock_bundle(cfg, tracer)
    ctx = AgentLoop(cfg, bundle, build_registry(), tracer).run(
        "找 5 位 AI Agent / RAG / LangGraph 方向的中文开发者"
    )
    schema_ok = True
    try:
        FinalReport.model_validate_json(ctx.report.model_dump_json())
    except Exception:
        schema_ok = False
    valid = ctx.source_ids()
    total_ev = dangling = 0
    for rc in ctx.report.ranked_candidates:
        for e in rc.candidate.evidence:
            total_ev += 1
            if e.source_id not in valid:
                dangling += 1
    dangling_rate = (dangling / total_ev) if total_ev else 0.0

    # 2) poisoned candidate
    t2 = TraceStore(tempfile.mktemp(suffix=".db"))
    c2 = RunContext("ev_poison", "q", cfg, LLMBundle(MockLLMClient(), MockLLMClient(), True), t2)
    c2.add_sources([SourceDoc(id="", url="u", title="t", source_type="mock", raw_text="{}")])
    good = CandidateRecord(id="g", name="Real",
                           evidence=[EvidenceSpan(source_id="S1", quote="q")])
    fake = CandidateRecord(id="b", name="Fake",
                           evidence=[EvidenceSpan(source_id="S404", quote="x")])
    c2.candidates = [good, fake]
    c2.ranked = [RankedCandidate(candidate=good), RankedCandidate(candidate=fake)]
    reg = build_registry()
    reg.dispatch("review_candidates", {}, c2)
    reg.dispatch("write_report", {}, c2)
    caught = ("b" not in [r.candidate.id for r in c2.report.ranked_candidates]) and any(
        v.candidate_id == "b" and v.verdict == "hallucination" for v in c2.reviews
    )

    # 3) thin evidence -> second search
    t3 = TraceStore(tempfile.mktemp(suffix=".db"))
    c3 = RunContext("ev_thin", "q", cfg, LLMBundle(MockLLMClient(), MockLLMClient(), True), t3)
    c3.add_sources([SourceDoc(id="", url="u", title="t", source_type="mock", raw_text="{}")])
    thin = CandidateRecord(id="c2", name="Thin")
    c3.candidates = [thin]
    c3.ranked = [RankedCandidate(candidate=thin)]
    r3 = build_registry().dispatch("review_candidates", {}, c3)
    second = bool(r3["model_view"]["needs_second_search"])

    return {
        "schema_compliance": schema_ok,
        "dangling_citation_rate": round(dangling_rate, 4),
        "hallucination_caught": caught,
        "second_search_triggered": second,
        "candidates_recommended": len(ctx.report.ranked_candidates),
    }


def main() -> None:
    m = evaluate()
    print("=== Research Mapping Agent — evaluation ===")
    for k, v in m.items():
        print(f"  {k:28s}: {v}")
    ok = (m["schema_compliance"] and m["dangling_citation_rate"] == 0.0
          and m["hallucination_caught"] and m["second_search_triggered"])
    print(f"\n  RESULT: {'PASS ✅' if ok else 'FAIL ❌'}")


if __name__ == "__main__":
    main()


def test_evaluation_thresholds():
    m = evaluate()
    assert m["schema_compliance"] is True
    assert m["dangling_citation_rate"] == 0.0
    assert m["hallucination_caught"] is True
    assert m["second_search_triggered"] is True
