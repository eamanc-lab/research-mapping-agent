"""Planner node — LLM step. Turns the fuzzy need into a structured search
plan. Determinism is impossible here (intent parsing), so the value is in the
prompt discipline + Pydantic validation of the result."""

from __future__ import annotations

from pydantic import BaseModel, Field

import prompts
from core.llm.utils import llm_json
from core.schema import PlannerOutput
from core.tool import tool
from nodes._common import meta


class PlanInput(BaseModel):
    need: str = Field(default="", description="The natural-language requirement to plan for")


@tool(
    "plan_research",
    "Parse the need into search keywords, filters, scoring priorities, "
    "target count and risks. Call this first.",
    PlanInput,
)
def plan_research(ctx, args: PlanInput) -> dict:
    need = args.need.strip() or ctx.query
    plan = llm_json(
        ctx.bundle.main, prompts.load("planner"), {"need": need},
        PlannerOutput, meta=meta(ctx, "planner"),
    )
    ctx.plan = plan
    return {
        "summary": f"plan ready: {len(plan.search_keywords)} keywords, "
                   f"target {plan.target_count}",
        "model_view": {
            "search_keywords": plan.search_keywords,
            "filters": plan.filters,
            "scoring_priorities": plan.scoring_priorities,
            "target_count": plan.target_count,
        },
    }
