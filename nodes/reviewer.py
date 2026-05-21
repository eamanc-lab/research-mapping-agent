"""Reviewer node — the anti-hallucination gate, two layers.

  1. deterministic code checks (zero token, the LLM can never overrule):
       * dangling source_id                       -> hallucination
       * zero evidence                            -> insufficient_evidence (+2nd search)
       * quote not verbatim in source / url mismatch -> hallucination
         (defense-in-depth: the extractor strips these, but a hand-built or
          future code path must not be able to bypass the evidence-bound
          contract — the check lives at the gate too)
       * duplicate identity / shared public link  -> over_match
       * (soft, non-blocking risks, never drops a candidate) single-source
         high-confidence claim; representative-work url whose domain has no
         corroborating source
  2. cross-model LLM review on `ctx.bundle.reviewer` — a DIFFERENT provider
     with fresh context (a model must not grade its own hallucinations). It
     now receives the source text/url, public links and dimension scores, so
     it can actually verify claim->quote->source, over-matching, and request
     a second search.

Fail-closed: a candidate the semantic reviewer silently skips, or every
candidate when the reviewer LLM errors, is marked `unreviewed` — NOT `pass`.
Reporter keeps it but down-grades confidence and annotates "未完成语义复核":
silence is never treated as approval.
"""

from __future__ import annotations

from urllib.parse import urlparse

from pydantic import BaseModel, Field

import prompts
from core.llm.utils import llm_json
from core.schema import ReviewVerdict
from core.tool import tool
from nodes._common import meta, quote_grounded, url_consistent


class ReviewInput(BaseModel):
    """No arguments: reviews the run's ranked candidates."""


class ReviewResult(BaseModel):
    verdicts: list[ReviewVerdict] = Field(default_factory=list)


def _domain(u: str) -> str:
    try:
        return (urlparse(u or "").netloc or "").lower().removeprefix("www.")
    except Exception:
        return ""


@tool(
    "review_candidates",
    "Independent cross-model review: flags hallucination / insufficient "
    "evidence / over-match / unreviewed and may request a second search.",
    ReviewInput,
)
def review_candidates(ctx, args: ReviewInput) -> dict:
    if not ctx.ranked:
        return {"summary": "nothing to review", "model_view": {"verdicts": []}}

    valid = ctx.source_ids()
    src_by_id = {s.id: s for s in ctx.sources}
    code_flags: dict[str, ReviewVerdict] = {}
    seen_identity: dict[str, str] = {}     # identity key  -> first candidate id
    seen_link: dict[str, str] = {}         # public link   -> first candidate id

    for rc in ctx.ranked:
        c = rc.candidate
        dangling = sorted({e.source_id for e in c.evidence if e.source_id not in valid})
        if dangling:
            code_flags[c.id] = ReviewVerdict(
                candidate_id=c.id, verdict="hallucination",
                offending_claim=f"evidence cites unknown sources {dangling}",
                reason="dangling citation (deterministic check)", needs_research=False)
            continue
        if len(c.evidence) < 1:
            code_flags[c.id] = ReviewVerdict(
                candidate_id=c.id, verdict="insufficient_evidence",
                reason="no evidence after citation check",
                needs_research=True, suggested_query=c.name)
            continue
        # quote / url grounding at the gate (defense-in-depth)
        bad = next(
            (e for e in c.evidence
             if not quote_grounded(e.quote, src_by_id.get(e.source_id))
             or not url_consistent(e.url, src_by_id.get(e.source_id))),
            None,
        )
        if bad is not None:
            code_flags[c.id] = ReviewVerdict(
                candidate_id=c.id, verdict="hallucination",
                offending_claim=f"quote not verbatim in {bad.source_id} (or url mismatch)",
                reason="ungrounded quote/url (deterministic grounding)",
                needs_research=False)
            continue
        # duplicate identity / shared public link
        ident = (c.id or c.handle or c.name).strip().lower()
        dup_of = seen_identity.get(ident) or next(
            (seen_link[l] for l in c.public_links if l in seen_link), None)
        if dup_of:
            code_flags[c.id] = ReviewVerdict(
                candidate_id=c.id, verdict="over_match",
                offending_claim=f"duplicate of {dup_of}",
                reason="duplicate identity / shared public link (deterministic check)",
                needs_research=False)
            continue
        seen_identity[ident] = c.id
        for l in c.public_links:
            seen_link.setdefault(l, c.id)
        # soft, non-blocking risk annotations (never drop a candidate)
        if len({e.source_id for e in c.evidence}) == 1 and c.confidence == "high":
            note = "仅单一来源佐证（高置信声明建议多源核实）"
            if note not in c.risks:
                c.risks.append(note)
        # signal_score check: every evidence source has a prior signal score
        # (SOURCE_SIGNAL). If the candidate's whole story rests only on
        # low-signal sources (ddgs meta-search etc.), flag for transparency —
        # do NOT drop. A real practitioner *can* show up only in DDGS hits,
        # but reviewer wants to surface that the evidence base is thin.
        ev_scores = [
            float(getattr(src_by_id.get(e.source_id), "signal_score", 0.4) or 0.4)
            for e in c.evidence
        ]
        if ev_scores and max(ev_scores) < 0.5:
            note = (
                f"证据全部依赖低信号源（最高 signal_score={max(ev_scores):.2f}）——"
                "缺少作者本人代码/模型/论文/博客的直接佐证，建议复核"
            )
            if note not in c.risks:
                c.risks.append(note)
        ev_domains = ({_domain(e.url) for e in c.evidence if e.url}
                      | {_domain(u) for u in c.public_links})
        for w in c.representative_works:
            if w.url and _domain(w.url) and _domain(w.url) not in ev_domains:
                note = f"作品链接 {w.url} 的域名无证据来源佐证"
                if note not in c.risks:
                    c.risks.append(note)

    verdicts: list[ReviewVerdict] = list(code_flags.values())
    to_review = [rc for rc in ctx.ranked if rc.candidate.id not in code_flags]

    if to_review:
        rev_ids = {rc.candidate.id for rc in to_review}
        payload = {
            "available_source_ids": sorted(valid),
            # the reviewer can now independently verify quote->source
            "sources": [
                # snippet (search-API summary) is dense and short → use as-is;
                # only when missing do we fall back to a longer raw_text slice
                # so the reviewer still has enough context to verify a quote
                {"id": s.id, "title": s.title, "url": s.url,
                 "text": s.snippet if s.snippet else s.raw_text[:2400]}
                for s in ctx.sources
            ],
            "candidates": [
                {
                    "id": rc.candidate.id, "name": rc.candidate.name,
                    "handle": rc.candidate.handle,
                    "claims": {
                        "tech_directions": rc.candidate.tech_directions,
                        "works": [w.model_dump() for w in rc.candidate.representative_works],
                        "recommendation_reason": rc.recommendation_reason,
                    },
                    "public_links": rc.candidate.public_links,
                    "dimension_scores": [d.model_dump() for d in rc.dimension_scores],
                    "evidence": [e.model_dump() for e in rc.candidate.evidence],
                }
                for rc in to_review
            ],
        }
        try:
            res = llm_json(ctx.bundle.reviewer, prompts.load("reviewer"), payload,
                           ReviewResult, meta=meta(ctx, "reviewer"))
            seen = {v.candidate_id for v in res.verdicts}
            verdicts.extend(v for v in res.verdicts if v.candidate_id in rev_ids)
            missed = [rc for rc in to_review if rc.candidate.id not in seen]
            if missed:
                ctx.tracer.log_event(
                    ctx.session_id, "reviewer_skipped", "reviewer",
                    {"candidates": [rc.candidate.id for rc in missed]})
            for rc in missed:                       # FAIL-CLOSED: skip ≠ pass
                verdicts.append(ReviewVerdict(
                    candidate_id=rc.candidate.id, verdict="unreviewed",
                    reason="语义 Reviewer 未对该候选给出裁决（漏审）——确定性层已过，"
                           "语义层未完成，不计为通过", needs_research=False))
        except Exception as e:  # reviewer must never block the pipeline
            ctx.tracer.log_event(ctx.session_id, "reviewer_llm_failed", "reviewer",
                                 {"error": f"{type(e).__name__}: {e}"})
            for rc in to_review:                    # FAIL-CLOSED: error ≠ pass
                verdicts.append(ReviewVerdict(
                    candidate_id=rc.candidate.id, verdict="unreviewed",
                    reason=f"语义 Reviewer 不可用（{type(e).__name__}）；仅确定性层"
                           f"通过，未完成语义复核", needs_research=False))

    ctx.reviews = verdicts
    passed = sum(1 for v in verdicts if v.verdict == "pass")
    unrev = sum(1 for v in verdicts if v.verdict == "unreviewed")
    flagged = len(verdicts) - passed - unrev
    needs_second = [v for v in verdicts if v.needs_research]
    return {
        "summary": f"reviewed {len(verdicts)}: {passed} pass, {flagged} flagged, "
                   f"{unrev} unreviewed"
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
