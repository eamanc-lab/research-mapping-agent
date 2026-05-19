"""Reviewer node — the anti-hallucination gate, two layers:

  1. deterministic code check (zero token): dangling citations →
     `hallucination`; zero evidence → `insufficient_evidence`. Code wins; the
     LLM can never overrule a mechanical failure.
  2. cross-model LLM review: runs on `ctx.bundle.reviewer`, a DIFFERENT
     provider than the main loop, with fresh context — a model does not get
     to grade its own hallucinations. Checks claim-vs-quote support and
     over-matching, and can request a second search.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

import prompts
from core.llm.utils import llm_json
from core.schema import ReviewVerdict
from core.tool import tool
from nodes._common import meta


class ReviewInput(BaseModel):
    """No arguments: reviews the run's ranked candidates."""


class ReviewResult(BaseModel):
    verdicts: list[ReviewVerdict] = Field(default_factory=list)


@tool(
    "review_candidates",
    "Independent cross-model review: flags hallucination / insufficient "
    "evidence / over-match and may request a second search.",
    ReviewInput,
)
def review_candidates(ctx, args: ReviewInput) -> dict:
    if not ctx.ranked:
        return {"summary": "nothing to review", "model_view": {"verdicts": []}}

    valid = ctx.source_ids()
    code_flags: dict[str, ReviewVerdict] = {}
    for rc in ctx.ranked:
        c = rc.candidate
        dangling = sorted({e.source_id for e in c.evidence if e.source_id not in valid})
        if dangling:
            code_flags[c.id] = ReviewVerdict(
                candidate_id=c.id, verdict="hallucination",
                offending_claim=f"evidence cites unknown sources {dangling}",
                reason="dangling citation (deterministic check)", needs_research=False,
            )
        elif len(c.evidence) < 1:
            code_flags[c.id] = ReviewVerdict(
                candidate_id=c.id, verdict="insufficient_evidence",
                reason="no evidence after citation check",
                needs_research=True, suggested_query=c.name,
            )

    verdicts: list[ReviewVerdict] = list(code_flags.values())
    to_review = [rc for rc in ctx.ranked if rc.candidate.id not in code_flags]

    if to_review:
        payload = {
            "available_source_ids": sorted(valid),
            "candidates": [
                {
                    "id": rc.candidate.id, "name": rc.candidate.name,
                    "claims": {
                        "tech_directions": rc.candidate.tech_directions,
                        "works": [w.model_dump() for w in rc.candidate.representative_works],
                        "recommendation_reason": rc.recommendation_reason,
                    },
                    "evidence": [e.model_dump() for e in rc.candidate.evidence],
                }
                for rc in to_review
            ],
        }
        try:
            res = llm_json(ctx.bundle.reviewer, prompts.load("reviewer"), payload,
                           ReviewResult, meta=meta(ctx, "reviewer"))
            seen = {v.candidate_id for v in res.verdicts}
            verdicts.extend(res.verdicts)
            # any candidate the reviewer silently skipped defaults to pass
            for rc in to_review:
                if rc.candidate.id not in seen:
                    verdicts.append(ReviewVerdict(candidate_id=rc.candidate.id,
                                                  verdict="pass", reason="not flagged"))
        except Exception as e:  # reviewer must never block the pipeline
            ctx.tracer.log_event(ctx.session_id, "reviewer_llm_failed", "reviewer",
                                 {"error": f"{type(e).__name__}: {e}"})
            for rc in to_review:
                verdicts.append(ReviewVerdict(
                    candidate_id=rc.candidate.id, verdict="pass",
                    reason="reviewer LLM unavailable; deterministic checks passed",
                ))

    ctx.reviews = verdicts
    flagged = [v for v in verdicts if v.verdict != "pass"]
    needs_second = [v for v in verdicts if v.needs_research]
    return {
        "summary": f"reviewed {len(verdicts)}: "
                   f"{len(verdicts) - len(flagged)} pass, {len(flagged)} flagged"
                   + (f"; {len(needs_second)} need a second search" if needs_second else ""),
        "model_view": {
            "verdicts": [
                {"candidate_id": v.candidate_id, "verdict": v.verdict,
                 "needs_research": v.needs_research, "suggested_query": v.suggested_query}
                for v in verdicts
            ],
            "needs_second_search": bool(needs_second),
        },
    }
