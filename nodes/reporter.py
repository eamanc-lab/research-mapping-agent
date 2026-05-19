"""Reporter node — deterministic on purpose (no LLM): a templated, fully
traceable report has zero hallucination surface and is reproducible. It also
*enforces* the review verdicts: hallucinated candidates are dropped, weak
ones are down-graded and annotated. Every claim renders with [S#] citations
linking back to the source appendix."""

from __future__ import annotations

from pydantic import BaseModel

from core.schema import FinalReport
from core.tool import tool


class ReportInput(BaseModel):
    """No arguments: assembles the report from the run context."""


# human-readable provider names for the source appendix (not raw codes)
_SOURCE_LABEL = {
    "ddgs": "DuckDuckGo 网络",
    "wikipedia": "维基百科",
    "github": "GitHub API",
    "mock": "离线示例数据",
}


def _methodology() -> str:
    return (
        "plan_research → search_web → extract_candidates（evidence-bound + "
        "确定性引用校验）→ score_and_rank（LLM 出维度子分 + 代码加权聚合）→ "
        "review_candidates（确定性引用校验 + 跨模型 Reviewer）→ write_report"
    )


@tool(
    "write_report",
    "Assemble the final Markdown report + structured JSON. Enforces reviewer "
    "verdicts. Call last.",
    ReportInput,
)
def write_report(ctx, args: ReportInput) -> dict:
    review_by = {v.candidate_id: v for v in ctx.reviews}
    final = []
    for rc in ctx.ranked:
        v = review_by.get(rc.candidate.id)
        if v and v.verdict == "hallucination":
            ctx.tracer.log_event(ctx.session_id, "report_drop", "reporter",
                                  {"candidate": rc.candidate.name, "reason": v.reason})
            continue
        if v and v.verdict in ("insufficient_evidence", "over_match"):
            rc.candidate.risks.append(f"Reviewer 判定 {v.verdict}：{v.reason}")
            rc.candidate.confidence = "low"
        final.append(rc)

    target = ctx.plan.target_count if ctx.plan else 5
    final = final[:target] if target > 0 else final
    names = "、".join(r.candidate.name for r in final) or "（无）"
    cross = not ctx.bundle.reviewer_mock
    summary = (
        f"针对「{ctx.query}」共检索 {len(ctx.sources)} 个来源，去重并以"
        f" evidence-bound 方式抽取，经确定性引用校验与"
        f"{'跨模型 ' if cross else ''}Reviewer 复核，"
        f"最终推荐 {len(final)} 位候选人：{names}。未通过复核者已剔除或降级，"
        f"所有结论均带可溯源引用。"
    )
    risks = list(ctx.plan.risks) if ctx.plan else []
    if ctx.bundle.mock_mode:
        risks.append("当前为 mock 模式：示例数据，非真实联网检索。"
                      "配置 DASHSCOPE_API_KEY 后为真实结果。")
    elif ctx.bundle.reviewer_mock:
        risks.append("Reviewer 未启用跨模型校验（未配置 OPENAI_API_KEY），"
                      "当前为单模型自检，反幻觉强度略降。")

    report = FinalReport(
        query=ctx.query, summary=summary, ranked_candidates=final,
        methodology=_methodology(), risks=risks, sources=ctx.sources,
    )
    ctx.report = report
    return {
        "summary": f"report ready: {len(final)} candidates, {len(ctx.sources)} sources",
        "model_view": {"candidates": len(final), "sources": len(ctx.sources)},
    }


# --------------------------------------------------------------------------- #
# Markdown rendering (used by the loop, CLI and web)                           #
# --------------------------------------------------------------------------- #


def render_markdown(r: FinalReport) -> str:
    L: list[str] = []
    L.append(f"# Research Mapping Report")
    L.append("")
    L.append(f"**需求**：{r.query}")
    L.append("")
    L.append(f"> {r.summary}")
    L.append("")
    L.append("## 推荐候选人")
    if not r.ranked_candidates:
        L.append("\n_未找到证据充分的候选人。_\n")
    for rc in r.ranked_candidates:
        c = rc.candidate
        L.append("")
        L.append(f"### {rc.rank}. {c.name}  ·  综合 {rc.weighted_total:.1f} / 100"
                 f"  ·  置信度 {c.confidence}")
        if c.handle:
            L.append(f"`{c.handle}`")
        L.append("")
        L.append("| 维度 | 分数 | 依据 |")
        L.append("|---|---:|---|")
        for d in rc.dimension_scores:
            cites = " ".join(f"[{eid}]" for eid in d.evidence_ids) if d.evidence_ids else ""
            L.append(f"| {d.dimension} | {d.score:.0f} | {d.reason} {cites} |")
        if c.tech_directions:
            L.append(f"\n**技术方向**：{' · '.join(c.tech_directions)}")
        if c.keywords:
            # granular skill/tool/concept tags — a fuller technical picture
            L.append(f"\n**技能图谱**：{' · '.join(c.keywords)}")
        if c.representative_works:
            L.append("\n**代表作品**：")
            for w in c.representative_works:
                link = f"[{w.name}]({w.url})" if w.url else w.name
                L.append(f"- {link} — {w.description}")
        if c.public_links:
            links = " · ".join(f"[{u}]({u})" for u in c.public_links)
            L.append(f"\n**公开链接**：{links}")
        L.append(f"\n**推荐理由**：{rc.recommendation_reason}")
        if c.evidence:
            L.append("\n**证据（可溯源）**：")
            for e in c.evidence:
                # [S#] is a clickable jump to the source; appendix lists the full URL
                src = f"[{e.source_id}]({e.url})" if e.url else f"[{e.source_id}]"
                L.append(f'- {src} “{e.quote}”')
        if c.risks:
            L.append("\n**风险 / 不确定性**：")
            for risk in c.risks:
                L.append(f"- {risk}")

    L.append("")
    L.append("## 方法论")
    L.append(r.methodology)
    if r.risks:
        L.append("")
        L.append("## 整体风险与不确定性")
        for risk in r.risks:
            L.append(f"- {risk}")
    L.append("")
    L.append("## 来源附录")
    for s in r.sources:
        title = (s.title or s.url).replace("[", "(").replace("]", ")")
        label = _SOURCE_LABEL.get(s.source_type, s.source_type)
        L.append(f"- **[{s.id}]** [{title}]({s.url}) — *经{label}检索*")
    L.append("")
    return "\n".join(L)
