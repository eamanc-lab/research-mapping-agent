"""Outreach drafter — the HITL gate for the spec's
*"need user confirmation before generating contact scripts or sending email"*.

The tool only ever PRODUCES a draft (`approved=False`). It does not send
anything. Only the front-end's explicit "确认草稿" click (hitting
`/api/outreach/approve`) flips approved to True. The reporter renders the
candidate's "contact playbook" section only for drafts whose `approved=True`
— that is the actual HITL contract.

Implementation notes:
  - Goes through `ctx.bundle.reviewer` first (the cheaper/cross-model leg,
    so the same key that does reviewer also does outreach). Falls back to
    the main bundle if reviewer is mock.
  - Drops fabricated `[S#]` anchors the model might invent in its draft —
    every citation must belong to THIS candidate's evidence, even in HITL.
"""

from __future__ import annotations

import json

from pydantic import BaseModel, Field

from core.config import ROOT
from core.llm.utils import extract_json
from core.schema import LLMResponse, OutreachDraft
from core.tool import tool
from nodes._common import meta


class ComposeOutreachInput(BaseModel):
    candidate_id: str = Field(..., description="candidate.id from the final report")
    purpose: str = Field(
        default="技术顾问 / 早期候选人邀请",
        description="why we are reaching out",
    )
    channel: str = Field(
        default="email",
        description="email | github | linkedin | other — tunes length & tone",
        pattern="^(email|github|linkedin|other)$",
    )


def _evidence_summary(cand) -> list[dict]:
    """Pick 1-3 most-citable quotes to brief the outreach LLM with. Length-
    capped so the prompt stays short — outreach is one shot, not a research
    session."""
    out: list[dict] = []
    for e in cand.evidence[:3]:
        q = (e.quote or "").strip().replace("\n", " ")
        if not q:
            continue
        out.append({"source_id": e.source_id, "quote": q[:200], "url": e.url})
    return out


@tool(
    "compose_outreach",
    "Draft an outreach message (email/DM/script) for ONE candidate. The "
    "draft is written with approved=False — it must be shown to the user "
    "for explicit confirmation BEFORE any send action. Call after the "
    "report is ready and only for candidates the user wants to contact.",
    ComposeOutreachInput,
)
def compose_outreach(ctx, args: ComposeOutreachInput) -> dict:
    if ctx.report is None:
        return {
            "summary": "no report yet — call write_report first",
            "model_view": {"error": "no_report"},
        }
    # locate the candidate in the finalised ranked list (post-reviewer)
    rc = next(
        (r for r in ctx.report.ranked_candidates
         if r.candidate.id == args.candidate_id),
        None,
    )
    if rc is None:
        return {
            "summary": f"candidate {args.candidate_id} not in final report",
            "model_view": {"error": "not_in_report",
                           "candidate_id": args.candidate_id},
        }
    cand = rc.candidate
    payload = {
        "candidate": {
            "name": cand.name,
            "handle": cand.handle,
            "tech_directions": cand.tech_directions,
            "representative_works": [w.model_dump() for w in cand.representative_works],
            "public_links": cand.public_links,
            "evidence": [e.model_dump() for e in cand.evidence],
        },
        "purpose": args.purpose,
        "channel": args.channel,
        "evidence_summary": _evidence_summary(cand),
    }
    # Outreach goes through the reviewer leg (cross-model, cheaper) so the
    # main loop's key budget isn't consumed by every draft. Falls back to
    # main if reviewer is mock, and to mock if both are mock.
    client = ctx.bundle.reviewer or ctx.bundle.main
    sys_prompt = (ROOT / "prompts" / "outreach.md").read_text(encoding="utf-8")
    try:
        resp: LLMResponse = client.generate(
            messages=[
                {"role": "system", "content": sys_prompt},
                {"role": "user",
                 "content": "INPUT_JSON:\n" + json.dumps(payload, ensure_ascii=False)},
            ],
            tools=None, temperature=0.4,
            meta=meta(ctx, "outreach"),
        )
        body = extract_json(resp.text or "")
        parsed = json.loads(body) if body else {}
        draft_md = (parsed.get("draft_md") or "").strip()
        citation_ids = [s for s in (parsed.get("citation_ids") or []) if isinstance(s, str)]
    except Exception as e:  # never poison the report on outreach failure
        ctx.tracer.log_event(
            ctx.session_id, "outreach_failed", "outreach",
            {"candidate_id": args.candidate_id,
             "error": f"{type(e).__name__}: {str(e)[:160]}"})
        return {
            "summary": f"outreach draft for {cand.name} failed; report unaffected",
            "model_view": {"error": "llm_failure",
                           "candidate_id": args.candidate_id},
        }

    # Drop fabricated citation ids the model may have invented — every [S#]
    # in the draft must point to one of THIS candidate's evidence anchors.
    own_ids = {e.source_id for e in cand.evidence}
    citation_ids = [s for s in citation_ids if s in own_ids]

    draft = OutreachDraft(
        candidate_id=args.candidate_id,
        candidate_name=cand.name,
        purpose=args.purpose,
        channel=args.channel,
        draft_md=draft_md,
        citation_ids=citation_ids,
        approved=False,                # HITL: human must explicitly confirm
        approved_at="",
        edited_md="",
    )
    ctx.report.outreach[args.candidate_id] = draft
    ctx.tracer.log_event(
        ctx.session_id, "outreach_drafted", "outreach",
        {"candidate_id": args.candidate_id, "candidate_name": cand.name,
         "channel": args.channel, "chars": len(draft_md),
         "approved": False},
    )
    return {
        "summary": (f"draft for {cand.name} ready (channel={args.channel}, "
                    f"{len(draft_md)} chars). "
                    "**待用户在 UI 点「确认草稿」后才会写入最终报告** — HITL 闭环未关闭"),
        "model_view": {
            "candidate_id": args.candidate_id,
            "candidate_name": cand.name,
            "channel": args.channel,
            "chars": len(draft_md),
            "citation_ids": citation_ids,
            "approved": False,
            "needs_user_confirm": True,
            # Embed the actual draft text in the tool_result payload so the
            # UI's HITL approval card has the body to render IMMEDIATELY.
            # The default model_view convention is "summary only, full data
            # lives in ctx" — but an outreach draft IS the thing the user
            # has to read and approve, and waiting on the follow-up's
            # finish_run + result_json round-trip can take 5-10s for the
            # orchestrator to finish its closing turn. Tool-result max-chars
            # is 8000 (config); typical draft < 500 chars, fits well below.
            "draft_md": draft_md,
        },
    }
