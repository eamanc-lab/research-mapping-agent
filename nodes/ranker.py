"""Ranker node — hybrid by design.

The LLM produces qualitative per-dimension sub-scores + reasons (judgement).
The **weighted total is computed in code** from config weights, so the final
ranking is reproducible and auditable rather than an LLM-guessed number. A
deterministic confidence gate down-ranks low-confidence / thin-evidence
candidates with an explicit, explainable penalty."""

from __future__ import annotations

from pydantic import BaseModel, Field

import prompts
from core.llm.utils import llm_json
from core.schema import DIMENSIONS, DimensionScore, RankedCandidate
from core.tool import tool
from nodes._common import meta

_CONF_GATE = {"low": 0.85, "medium": 0.95, "high": 1.0}


class RankInput(BaseModel):
    """No arguments: ranking operates on the run's accumulated candidates."""


class ScoredItem(BaseModel):
    candidate_id: str
    dimension_scores: list[DimensionScore] = Field(default_factory=list)
    recommendation_reason: str = ""


class RankResult(BaseModel):
    scored: list[ScoredItem] = Field(default_factory=list)


@tool(
    "score_and_rank",
    "Score candidates on the 5-dimension rubric and rank them. The weighted "
    "total is computed deterministically in code. Call after extract_candidates.",
    RankInput,
)
def score_and_rank(ctx, args: RankInput) -> dict:
    if not ctx.candidates:
        return {"summary": "no candidates — extract first", "model_view": {"ranked": []}}

    weights = ctx.cfg.scoring_weights
    # Defensive cap: scoring N candidates × 5 dims in one structured reply
    # has an output-token ceiling. 15 fits comfortably in max_tokens=4096
    # with the terse prompt; extractor's max_candidates usually keeps it lower.
    to_rank = ctx.candidates[:15]
    payload = {
        "weights": weights,
        "candidates": [
            {"id": c.id, "name": c.name, "tech_directions": c.tech_directions,
             "representative_works": [w.model_dump() for w in c.representative_works],
             "evidence": [e.model_dump() for e in c.evidence],
             "confidence": c.confidence}
            for c in to_rank
        ],
        "sources": [
            {"id": s.id, "raw_text": s.raw_text if s.source_type == "mock" else s.raw_text[:3000]}
            for s in ctx.sources
        ],
    }
    res = llm_json(ctx.bundle.main, prompts.load("ranker"), payload,
                   RankResult, meta=meta(ctx, "ranker"))

    by_id = {c.id: c for c in ctx.candidates}
    ranked: list[RankedCandidate] = []
    for item in res.scored:
        cand = by_id.get(item.candidate_id)
        if cand is None:
            continue
        # The dimension reason/score is itself a "key conclusion" and must be
        # traceable. Validate evidence_ids against THIS candidate's grounded
        # evidence: ids that don't belong are dropped and that dimension is
        # down-weighted + annotated, so hallucinated/misattributed evidence
        # can't inflate the weighted total. A missing dimension is recorded
        # explicitly (score 0 + note), never a silent 0.
        cand_src = {e.source_id for e in cand.evidence}
        by_dim = {d.dimension: d for d in item.dimension_scores}
        missing = [dim for dim in DIMENSIONS if dim not in by_dim]
        clean_dims: list[DimensionScore] = []
        sd: dict[str, float] = {}
        for dim in DIMENSIONS:
            d = by_dim.get(dim)
            if d is None:
                clean_dims.append(DimensionScore(
                    dimension=dim, score=0.0, evidence_ids=[],
                    reason="模型未给出该维度（缺维度，计 0 并标注，非静默）"))
                sd[dim] = 0.0
                continue
            kept = [eid for eid in d.evidence_ids if eid in cand_src]
            score, reason = float(d.score), d.reason
            if not kept:
                dropped = [x for x in d.evidence_ids if x not in cand_src]
                score = round(score * 0.6, 1)
                reason = (reason + " ⚠无可溯源证据（evidence_ids 校验后降权）").strip()
                ctx.tracer.log_event(
                    ctx.session_id, "score_evidence_strip", "ranker",
                    {"candidate": cand.id, "dimension": dim,
                     "dropped_ids": dropped or d.evidence_ids})
            clean_dims.append(DimensionScore(
                dimension=dim, score=score, reason=reason, evidence_ids=kept))
            sd[dim] = score
        raw_total = sum(weights.get(dim, 0.0) * sd.get(dim, 0.0) for dim in weights)
        gate = _CONF_GATE.get(cand.confidence, 1.0)
        if len(cand.evidence) < 1:
            gate = min(gate, 0.85)
        total = round(raw_total * gate, 2)
        reason = item.recommendation_reason
        if missing:
            reason += f"（缺维度 {','.join(missing)}，已计 0）"
        if gate < 1.0:
            reason += f"（置信门控 ×{gate}：{cand.confidence} 置信/证据有限）"
        ranked.append(RankedCandidate(
            candidate=cand, dimension_scores=clean_dims,
            weighted_total=total, recommendation_reason=reason,
        ))

    ranked.sort(key=lambda r: r.weighted_total, reverse=True)
    for i, r in enumerate(ranked, 1):
        r.rank = i
    ctx.ranked = ranked
    return {
        "summary": f"ranked {len(ranked)} candidates "
                   f"(top: {ranked[0].candidate.name if ranked else '—'})",
        "model_view": {
            "ranked": [
                {"rank": r.rank, "name": r.candidate.name,
                 "total": r.weighted_total, "confidence": r.candidate.confidence}
                for r in ranked
            ]
        },
    }
