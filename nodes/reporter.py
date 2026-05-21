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

# the report is for humans — show Chinese dimension names, not the internal
# field keys (the structured JSON still carries the raw keys for machines)
_DIM_CN = {
    "direction_match": "方向匹配",
    "engineering_depth": "工程深度",
    "risk_management": "风险意识",
    "work_habits": "工程习惯",
    "influence_evidence": "影响力证据",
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
        if v and v.verdict in ("insufficient_evidence", "over_match", "unreviewed"):
            label = {"insufficient_evidence": "证据不足", "over_match": "过度匹配",
                     "unreviewed": "未完成语义复核"}.get(v.verdict, v.verdict)
            rc.candidate.risks.append(f"Reviewer 判定「{label}」：{v.reason}")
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
        # surface the actual reviewer provider's env name so users know which
        # key to set (we ship with Gemini default; OpenAI is an alternative)
        _ENV_BY_PROV = {"gemini": "GEMINI_API_KEY", "openai": "OPENAI_API_KEY",
                        "qwen": "DASHSCOPE_API_KEY"}
        env_name = _ENV_BY_PROV.get(ctx.cfg.reviewer.provider,
                                    f"{ctx.cfg.reviewer.provider.upper()}_API_KEY")
        risks.append(
            f"Reviewer 未启用跨模型校验（未配置 `{env_name}`，"
            f"当前 reviewer provider={ctx.cfg.reviewer.provider}/{ctx.cfg.reviewer.model}），"
            "当前为单模型自检，反幻觉强度略降。")
    try:
        calls = ctx.tracer.get_llm_calls(ctx.session_id)
        # honesty: if the main/reviewer model failed mid-run and the decorator
        # chain fell back to the mock client, say so per node — a real run is
        # not allowed to silently present mock output as a real result.
        if not ctx.bundle.mock_mode:
            # Honest mock-fallback accounting: report **how many of the node's
            # calls fell back** (e.g. "extractor 1/6"), not just the bare node
            # name. The old prose led the user to think the WHOLE node was
            # mocked when in reality the FallbackDecorator may have used mock
            # for just one attempt among many successful real calls. Count
            # only SUCCESSFUL mock log rows — a mock-step that itself raised
            # is not a fallback the node actually used.
            per_node: dict[str, dict[str, int]] = {}
            for c in calls:
                node = c.get("node") or "?"
                slot = per_node.setdefault(node, {"total": 0, "mock_ok": 0})
                slot["total"] += 1
                if c.get("provider") == "mock" and not c.get("error"):
                    slot["mock_ok"] += 1
            mocked = [(n, s) for n, s in per_node.items() if s["mock_ok"] > 0]
            if mocked:
                tags = ", ".join(
                    f"{n} {s['mock_ok']}/{s['total']} 次"
                    for n, s in sorted(mocked)
                )
                # If every call of a node went to mock, that's serious. If
                # only a minority did, it's graceful degradation — call it out
                # so the user reads the right severity.
                all_mocked = [n for n, s in mocked if s["mock_ok"] == s["total"]]
                severity = ("**严重**" if all_mocked else "局部")
                hint = (
                    "（全部调用都退到 mock，节点产出**整体**为占位数据，"
                    "强烈建议复跑确认）" if all_mocked
                    else "（**少数**调用 fallback 到 mock，多数仍是真实模型；"
                    "FallbackDecorator 工程兜底未污染主流，但已记录在 trace 中）"
                )
                risks.append(
                    f"成本观测：节点存在 mock fallback（{severity}：{tags}）{hint}")
        # cost-control observability (challenge bonus). prompt_tokens are the
        # cacheable surface; report cache % against prompt tokens (not total)
        # so the number reflects what's actually subject to prefix caching.
        tot = sum(int(c.get("total_tokens") or 0) for c in calls)
        ptot = sum(int(c.get("prompt_tokens") or 0) for c in calls)
        cached = sum(int(c.get("cached_tokens") or 0) for c in calls)
        if tot:
            pct = (cached / ptot * 100) if ptot else 0.0
            risks.append(
                f"成本观测：LLM 调用 {len(calls)} 次，累计约 {tot:,} tokens；"
                f"前缀缓存命中 {cached:,}/{ptot:,} = {pct:.0f}%；"
                f"单轮预算上限 {ctx.cfg.max_run_tokens:,}")
            # per-node breakdown — but BE HONEST about what 0% actually means.
            # Three cases produce a 0% number that have nothing to do with a
            # poor prefix design:
            #   - the call fell back to `mock` (no cache concept exists)
            #   - the provider doesn't transparently report cached_tokens
            #     (Gemini OpenAI-compat endpoint is the canonical case — its
            #      implicit caching still works, but the field is absent)
            #   - the node only ever called the LLM once in this run (no
            #     prior call to cache-hit against)
            # Surface those reasons so the user doesn't read "0%" as
            # "something's broken with our prefix design".
            #
            # Providers that DO report cached_tokens via prompt_tokens_details:
            _CACHE_TRANSPARENT = {"qwen", "openai"}
            by_node: dict[str, dict] = {}
            for c in calls:
                node = c.get("node") or "?"
                slot = by_node.setdefault(node, {
                    "calls": 0, "prompt": 0, "cached": 0, "provs": set()})
                slot["calls"] += 1
                slot["prompt"] += int(c.get("prompt_tokens") or 0)
                slot["cached"] += int(c.get("cached_tokens") or 0)
                if c.get("provider"):
                    slot["provs"].add(c["provider"])
            lines = []
            for node, s in sorted(by_node.items()):
                p = s["prompt"] or 1
                pct = s["cached"] / p * 100
                provs = s["provs"]
                all_mock = provs == {"mock"}
                opaque = provs and not (provs & _CACHE_TRANSPARENT) and not all_mock
                single = s["calls"] == 1
                # Build a 0%-disambiguating suffix:
                tail = ""
                if all_mock:
                    tail = " · ✕ mock fallback（无缓存概念）"
                elif opaque:
                    tail = f" · ⊘ {'/'.join(sorted(provs))} 不透传 cached_tokens（隐式缓存仍可能生效）"
                elif single and pct == 0:
                    tail = " · 单次调用，无前次可复用"
                elif pct == 0:
                    tail = " · prefix 未命中（payload 多样性高 / TTL 过期）"
                lines.append(
                    f"  · {node}: {s['calls']} 次 ({'/'.join(sorted(provs)) or '?'})"
                    f" / 命中率 {pct:.0f}%{tail}"
                )
            risks.append("缓存命中分节点：\n" + "\n".join(lines))
    except Exception:
        pass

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
            name = _DIM_CN.get(d.dimension, d.dimension)
            L.append(f"| {name} | {d.score:.0f} | {d.reason} {cites} |")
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

    # HITL outreach drafts that the user has explicitly APPROVED. Unapproved
    # drafts intentionally do NOT appear — the spec's "user confirmation
    # before generating contact scripts or sending email" requires that
    # nothing is treated as final until a human clicks the approve button.
    approved = [d for d in (r.outreach or {}).values() if getattr(d, "approved", False)]
    if approved:
        L.append("")
        L.append("## 联系话术（人工已确认）")
        L.append("")
        L.append("> 以下草稿由 `compose_outreach` 工具起草，**已经用户审阅并确认**才写进本节。"
                 "未确认的草稿不会出现在此节中。")
        for d in approved:
            body = (d.edited_md or d.draft_md).strip()
            cite_str = (" · 引用 " + " ".join(f"[{c}]" for c in d.citation_ids)) if d.citation_ids else ""
            stamp = f" · 确认于 {d.approved_at}" if d.approved_at else ""
            L.append("")
            L.append(f"### → {d.candidate_name}  ·  {d.channel}{cite_str}{stamp}")
            L.append("")
            L.append(body)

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
        meta = f" · 抓取于 {s.fetched_at}" if s.fetched_at else ""
        L.append(f"- **[{s.id}]** [{title}]({s.url}) — *经{label}检索*{meta}")
        if s.snippet:
            snip = s.snippet[:160].strip().replace("\n", " ")
            L.append(f"  > {snip}")
    L.append("")
    return "\n".join(L)
