"""Extractor node — LLM step, the highest hallucination risk.

Two layers of control:
  1. prompt: evidence-bound extraction (verbatim quote + source_id or omit).
  2. code (zero-token, deterministic): every evidence must (a) cite a
     source_id that exists, (b) carry a `quote` verbatim-present
     (whitespace/case-insensitive) in that source's text, and (c) have an
     empty url or one equal to the cited source's url. Anything failing is
     stripped; a candidate with no grounded evidence is dropped. A real
     source_id + fabricated quote no longer slips through — this is the
     teeth behind the evidence-bound promise."""

from __future__ import annotations

from pydantic import BaseModel, Field

import prompts
from core.llm.utils import llm_json
from core.schema import CandidateRecord
from core.tool import tool
from nodes._common import meta, quote_grounded, url_consistent


class ExtractInput(BaseModel):
    max_candidates: int = Field(default=10, ge=1, le=50)


class ExtractResult(BaseModel):
    candidates: list[CandidateRecord] = Field(default_factory=list)


def _dedup(cands: list[CandidateRecord]) -> list[CandidateRecord]:
    """Deterministic dedup by normalized id/handle/name; merge evidence."""
    out: dict[str, CandidateRecord] = {}
    for c in cands:
        key = (c.id or c.handle or c.name).strip().lower()
        if key in out:
            seen = {(e.source_id, e.quote) for e in out[key].evidence}
            out[key].evidence.extend(
                e for e in c.evidence if (e.source_id, e.quote) not in seen
            )
        else:
            out[key] = c
    return list(out.values())


@tool(
    "extract_candidates",
    "Extract people + verbatim evidence from the collected sources. "
    "Evidence-bound: never invents anything. Call after search_web.",
    ExtractInput,
)
def extract_candidates(ctx, args: ExtractInput) -> dict:
    if not ctx.sources:
        return {"summary": "no sources yet — call search_web first",
                "model_view": {"candidates": []}}

    # Prefer higher-signal sources (signal_score, the table-driven prior in
    # core.schema.SOURCE_SIGNAL), cap total, and process in SMALL BATCHES with
    # per-batch fault isolation. Real web snippets can trip the model's
    # content-moderation (a real DashScope `data_inspection_failed` 400 we hit
    # live), or be oversized — batching means one bad snippet only loses its
    # own batch, not the run. Sorting by signal_score puts author-owned
    # surfaces (github / hf / gitee / arxiv) at the front of the LLM context,
    # making the strongest evidence cheapest to pay attention to.
    ranked_src = sorted(
        ctx.sources,
        key=lambda s: (-float(getattr(s, "signal_score", 0.4) or 0.4),
                       s.source_type),
    )[: ctx.cfg.search_max_extract]

    sys = prompts.load("extractor")
    bsize = max(1, ctx.cfg.search_extract_batch)
    extracted: list[CandidateRecord] = []
    n_batches = ok_batches = 0
    for i in range(0, len(ranked_src), bsize):
        group = ranked_src[i : i + bsize]
        n_batches += 1
        payload = {
            "query": ctx.query,
            "max_candidates": args.max_candidates,
            "sources": [
                {"id": s.id, "url": s.url, "title": s.title,
                 "source_type": s.source_type,
                 "raw_text": s.raw_text if s.source_type == "mock" else s.raw_text[:800]}
                for s in group
            ],
        }
        try:
            res = llm_json(ctx.bundle.main, sys, payload, ExtractResult,
                           meta=meta(ctx, "extractor"))
            extracted.extend(res.candidates)
            ok_batches += 1
        except Exception as e:  # content-inspection / oversize / invalid JSON
            ctx.tracer.log_event(
                ctx.session_id, "extract_batch_failed", "extractor",
                {"batch": n_batches, "sources": [s.id for s in group],
                 "reason": f"{type(e).__name__}: {str(e)[:160]}"},
            )

    # Deterministic grounding: source_id must exist AND quote must be verbatim
    # in that source AND url (if any) must match it. Strips fabricated quotes
    # on real source_ids — the gap that previously broke evidence-bound.
    src_by_id = {s.id: s for s in ctx.sources}
    kept: list[CandidateRecord] = []
    for c in extracted:
        before = len(c.evidence)
        grounded: list = []
        for e in c.evidence:
            s = src_by_id.get(e.source_id)
            if s is None:
                continue                              # dangling source_id
            if not quote_grounded(e.quote, s):
                continue                              # fabricated / garbled quote
            if not url_consistent(e.url, s):
                continue                              # fabricated evidence url
            grounded.append(e)
        c.evidence = grounded
        if len(c.evidence) != before:
            ctx.tracer.log_event(
                ctx.session_id, "citation_strip", "extractor",
                {"candidate": c.name, "removed": before - len(c.evidence),
                 "reason": "dangling source_id / quote not in source / url mismatch"},
            )
        if not c.evidence:
            ctx.tracer.log_event(
                ctx.session_id, "citation_drop", "extractor",
                {"candidate": c.name, "reason": "no grounded evidence after quote/url check"},
            )
            continue
        kept.append(c)

    ctx.candidates = _dedup(kept)[: args.max_candidates]
    model_view = {
        "candidates": [
            {"id": c.id, "name": c.name, "tech_directions": c.tech_directions,
             "evidence_count": len(c.evidence), "confidence": c.confidence}
            for c in ctx.candidates
        ],
        "batches_ok": ok_batches,
        "batches_total": n_batches,
    }
    # surface a total failure so the orchestrator can react (e.g. re-search)
    if n_batches and ok_batches == 0:
        ctx.tracer.log_event(ctx.session_id, "extract_all_batches_failed",
                             "extractor", {"batches": n_batches})
        model_view["warning"] = ("ALL extraction batches failed (likely content "
                                  "moderation / oversize) — refine the query and "
                                  "call search_web again, do not fabricate")
    return {
        "summary": f"extracted {len(ctx.candidates)} candidates from "
                   f"{ok_batches}/{n_batches} batches "
                   f"({len(extracted) - len(ctx.candidates)} dropped/deduped)",
        "model_view": model_view,
    }
