"""Deterministic offline model.

Two modes:
  * scripted   — `MockLLMClient(scripted=[LLMResponse, ...])` pops one canned
                  response per call. Used by regression tests for exact,
                  reproducible control (incl. injected hallucinations).
  * heuristic  — no script: drives the default workflow end to end so the
                  whole system runs with zero API keys (challenge requirement
                  "如不能联网，可提供本地数据集模拟").

The heuristic uses `meta["node"]` (already populated for trace logging) to
know who is calling — so it needs no prompt pollution — and reads the
`INPUT_JSON:` payload that every node hands over via core.llm.utils.llm_json.
"""

from __future__ import annotations

import json
import re
from typing import Any

from typing import Iterator

from core.llm.base import LLMClient, StreamChunk
from core.schema import LLMResponse, ToolCall, Usage

WORKFLOW = [
    "plan_research",
    "search_web",
    "extract_candidates",
    "score_and_rank",
    "review_candidates",
    "write_report",
]


def _called_tools(messages: list[dict[str, Any]]) -> list[str]:
    names: list[str] = []
    for m in messages:
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function", {})
            if fn.get("name"):
                names.append(fn["name"])
    return names


def _first_user_query(messages: list[dict[str, Any]]) -> str:
    for m in messages:
        if m.get("role") == "user" and not str(m.get("content", "")).startswith("INPUT_JSON:"):
            return str(m.get("content", ""))
    return ""


def _last_tool_result(messages: list[dict[str, Any]], name: str) -> dict[str, Any] | None:
    for m in reversed(messages):
        if m.get("role") == "tool" and m.get("name") == name:
            try:
                return json.loads(m.get("content", "{}"))
            except json.JSONDecodeError:
                return None
    return None


def _payload(messages: list[dict[str, Any]]) -> dict[str, Any]:
    for m in reversed(messages):
        if m.get("role") == "user" and str(m.get("content", "")).startswith("INPUT_JSON:"):
            try:
                return json.loads(str(m["content"])[len("INPUT_JSON:") :])
            except json.JSONDecodeError:
                return {}
    return {}


def _tool_call(name: str, args: dict[str, Any]) -> LLMResponse:
    return LLMResponse(
        tool_calls=[ToolCall(id=f"mock_{name}", name=name, arguments=args)],
        finish_reason="tool_calls",
        provider="mock",
        model="mock-1",
        usage=Usage(prompt_tokens=10, completion_tokens=10, total_tokens=20),
    )


def _text(t: str) -> LLMResponse:
    return LLMResponse(
        text=t,
        finish_reason="stop",
        provider="mock",
        model="mock-1",
        usage=Usage(prompt_tokens=10, completion_tokens=20, total_tokens=30),
    )


class MockLLMClient(LLMClient):
    provider = "mock"
    model = "mock-1"

    def __init__(self, scripted: list[LLMResponse] | None = None) -> None:
        self._scripted = list(scripted) if scripted else None

    # -- entry ------------------------------------------------------------- #
    def generate(self, messages, tools=None, temperature=None, max_tokens=None, meta=None) -> LLMResponse:
        if self._scripted is not None:
            if not self._scripted:
                return _text("(mock script exhausted)")
            return self._scripted.pop(0)

        node = (meta or {}).get("node", "")
        if tools and node in ("orchestrator", ""):
            return self._orchestrate(messages)
        handler = getattr(self, f"_node_{node}", None)
        if handler:
            return _text(json.dumps(handler(_payload(messages)), ensure_ascii=False))
        return _text("ok")

    def generate_stream(self, messages, tools=None, temperature=None,
                        max_tokens=None, meta=None) -> Iterator[StreamChunk]:
        """Same decisions as `generate`, but the (rare) narrative text is
        chunked so the no-key demo still types out live. Structured/tool
        responses carry no text → just the final chunk, exactly like real."""
        resp = self.generate(messages, tools, temperature, max_tokens, meta)
        if resp.text and not resp.tool_calls:
            for i in range(0, len(resp.text), 8):
                yield StreamChunk("text", delta=resp.text[i:i + 8])
        yield StreamChunk("final", response=resp)

    # -- orchestrator: emit the next not-yet-done workflow tool ------------- #
    def _orchestrate(self, messages: list[dict[str, Any]]) -> LLMResponse:
        done = set(_called_tools(messages))
        for step in WORKFLOW:
            if step not in done:
                return _tool_call(step, self._args_for(step, messages))
        return _text(
            "调研完成。已按 plan→search→extract→rank→review→report 编排执行，"
            "最终报告见 write_report 工具输出。"
        )

    def _args_for(self, step: str, messages: list[dict[str, Any]]) -> dict[str, Any]:
        if step == "plan_research":
            return {"need": _first_user_query(messages)}
        if step == "search_web":
            plan = _last_tool_result(messages, "plan_research") or {}
            kws = plan.get("search_keywords") or [_first_user_query(messages)]
            return {"queries": kws[:3], "top_k": 6}
        if step == "extract_candidates":
            return {"max_candidates": 10}
        return {}

    # -- node handlers (deterministic from embedded INPUT_JSON) ------------- #
    def _node_planner(self, p: dict[str, Any]) -> dict[str, Any]:
        need = str(p.get("need", ""))
        vocab = [
            "AI Agent", "RAG", "LangGraph", "Claude Code", "LLM", "Agent",
            "向量检索", "多智能体", "工具调用", "提示词",
        ]
        kws = [v for v in vocab if v.lower() in need.lower()] or ["AI Agent", "RAG"]
        m = re.search(r"(\d+)\s*(位|名|个|people|developers?)", need)
        return {
            "search_keywords": kws,
            "filters": ["公开可验证（GitHub/博客/项目）", "中文开发者优先"],
            "scoring_priorities": ["工程能力与细节", "方向匹配", "持续产出"],
            "risks": ["同名混淆", "单一来源不足以佐证", "活跃度可能已过时"],
            "target_count": int(m.group(1)) if m else 5,
        }

    def _node_extractor(self, p: dict[str, Any]) -> dict[str, Any]:
        cands: list[dict[str, Any]] = []
        for s in p.get("sources", []):
            if s.get("source_type") != "mock":
                continue
            try:
                d = json.loads(s.get("raw_text") or "{}")
            except json.JSONDecodeError:
                continue
            cands.append(
                {
                    "id": d.get("id") or d.get("handle") or d.get("name"),
                    "name": d.get("name", ""),
                    "handle": d.get("handle", ""),
                    "tech_directions": d.get("tech_directions", []),
                    "keywords": d.get("keywords", []),
                    "representative_works": d.get("works", []),
                    "public_links": d.get("links", []),
                    "evidence": [
                        {
                            "source_id": s.get("id", ""),
                            "quote": d.get("evidence_quote", ""),
                            "url": s.get("url", ""),
                        }
                    ],
                    "risks": d.get("risks", []),
                    "confidence": "medium",
                    "confidence_reason": "单一 mock 源佐证，置信中等",
                    "_signals": d.get("signals", {}),
                }
            )
        return {"candidates": cands}

    def _node_ranker(self, p: dict[str, Any]) -> dict[str, Any]:
        # Reconstruct deterministic signals from the cited source raw_text.
        raw_by_id: dict[str, str] = {s.get("id", ""): s.get("raw_text", "")
                                     for s in p.get("sources", [])}
        scored = []
        for c in p.get("candidates", []):
            sig: dict[str, Any] = {}
            for ev in c.get("evidence", []):
                try:
                    sig = json.loads(raw_by_id.get(ev.get("source_id", ""), "{}")).get("signals", {})
                    if sig:
                        break
                except json.JSONDecodeError:
                    continue
            works = len(c.get("representative_works", []))
            dirs = len(c.get("tech_directions", []))
            ev = max(1, len(c.get("evidence", [])))

            def clamp(x: float) -> float:
                return float(max(0, min(100, round(x, 1))))

            dim = {
                "direction_match": clamp(50 + dirs * 12),
                "engineering_depth": clamp(40 + works * 15 + (10 if sig.get("has_tests") else 0)),
                "risk_management": clamp(45 + (25 if sig.get("has_tests") else 0) + (15 if sig.get("has_docs") else 0)),
                "work_habits": clamp(40 + min(40, sig.get("commits_last_year", 0) / 20) + (10 if sig.get("issue_response") == "good" else 0)),
                "influence_evidence": clamp(30 + min(40, sig.get("stars", 0) / 50) + min(20, sig.get("followers", 0) / 50)),
            }
            scored.append(
                {
                    "candidate_id": c.get("id"),
                    "dimension_scores": [
                        {"dimension": k, "score": v, "reason": f"由信号推断：{k}", "evidence_ids": [e["source_id"] for e in c.get("evidence", [])]}
                        for k, v in dim.items()
                    ],
                    "recommendation_reason": f"{c.get('name')} 在 {', '.join(c.get('tech_directions', [])[:2])} 方向有公开作品佐证。",
                }
            )
        return {"scored": scored}

    def _node_reviewer(self, p: dict[str, Any]) -> dict[str, Any]:
        valid = set(p.get("available_source_ids", []))
        verdicts = []
        for c in p.get("candidates", []):
            ev = c.get("evidence", [])
            dangling = [e.get("source_id") for e in ev if e.get("source_id") not in valid]
            if dangling:
                verdicts.append({
                    "candidate_id": c.get("id"), "verdict": "hallucination",
                    "offending_claim": f"引用了不存在的来源 {dangling}",
                    "reason": "evidence 指向未检索到的来源", "needs_research": False,
                })
            elif not ev:
                verdicts.append({
                    "candidate_id": c.get("id"), "verdict": "insufficient_evidence",
                    "offending_claim": "无任何证据引用",
                    "reason": "候选人结论缺少可溯源证据",
                    "needs_research": True, "suggested_query": c.get("name", ""),
                })
            else:
                verdicts.append({
                    "candidate_id": c.get("id"), "verdict": "pass",
                    "reason": "声明均有引用支撑（mock 复核）", "needs_research": False,
                })
        return {"verdicts": verdicts}

    def _node_reporter(self, p: dict[str, Any]) -> dict[str, Any]:
        rc = p.get("ranked_candidates", [])
        names = "、".join(x["candidate"]["name"] for x in rc[:5]) or "（无）"
        return {
            "query": p.get("query", ""),
            "summary": f"按需求检索并复核，推荐 {len(rc)} 位候选人：{names}。所有结论均带可溯源引用。",
            "ranked_candidates": rc,
            "methodology": "plan→search→extract(evidence-bound)→rank(代码加权聚合)→review(跨模型/确定性引用校验)→report",
            "risks": ["mock 数据集，仅用于离线演示", "真实运行请配置 DASHSCOPE_API_KEY / OPENAI_API_KEY"],
            "sources": p.get("sources", []),
        }
