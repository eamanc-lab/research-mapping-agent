"""The six "nodes" are just tools. There is NO hardcoded pipeline — the
orchestrator decides order at runtime. A default workflow is *suggested* in
the system prompt; the agent may deviate (e.g. loop back to search_web when
the reviewer asks for more evidence)."""

from core.tool import ToolRegistry
from nodes.extractor import extract_candidates
from nodes.outreach import compose_outreach
from nodes.planner import plan_research
from nodes.ranker import score_and_rank
from nodes.reporter import render_markdown, write_report
from nodes.reviewer import review_candidates
from nodes.searcher import search_web
from nodes.translator import translate_report

__all__ = ["build_registry", "render_markdown"]


def build_registry() -> ToolRegistry:
    return ToolRegistry().register(
        plan_research,
        search_web,
        extract_candidates,
        score_and_rank,
        review_candidates,
        write_report,
        translate_report,
        compose_outreach,
    )
