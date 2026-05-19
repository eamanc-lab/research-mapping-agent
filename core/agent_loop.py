"""The ReAct agent loop — the distilled essence of 粉象 AI Brain's
`AgentLoopExecutor`, including the bugs they paid for:

  * hard round cap (no infinite loops);
  * **paired tool_call/tool_result write-back even when the result is empty**
    — skip it and the model re-issues the same call forever;
  * dead-loop valve: N identical consecutive calls -> force a text answer;
  * "no tool_call means done" (standard OpenAI function-calling semantics);
  * a deterministic safety net so a report ALWAYS exists.

Nodes are tools; the loop is generic and knows nothing about Planner/Searcher
/etc. RunContext is the shared scratchpad (AI Brain's PlanState), kept out of
the prompt — the model only ever sees compact tool summaries (token/cost
control), while the full intermediate state is persisted for replay.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import prompts
from core.config import ROOT, Config
from core.errors import ToolExecutionError, ToolValidationError
from core.llm.factory import LLMBundle
from core.schema import (
    CandidateRecord,
    FinalReport,
    PlannerOutput,
    RankedCandidate,
    ReviewVerdict,
    SourceDoc,
)
from core.tool import ToolRegistry
from core.trace import TraceStore


@dataclass
class RunContext:
    """Shared, mutable state for one run. Tools read/write this; the LLM never
    sees it directly."""

    session_id: str
    query: str
    cfg: Config
    bundle: LLMBundle
    tracer: TraceStore
    plan: PlannerOutput | None = None
    sources: list[SourceDoc] = field(default_factory=list)
    candidates: list[CandidateRecord] = field(default_factory=list)
    ranked: list[RankedCandidate] = field(default_factory=list)
    reviews: list[ReviewVerdict] = field(default_factory=list)
    report: FinalReport | None = None
    search_count: int = 0
    final_text: str = ""

    def source_ids(self) -> set[str]:
        return {s.id for s in self.sources}

    def add_sources(self, docs: list[SourceDoc]) -> list[SourceDoc]:
        """Append new docs, dedup by url, assign stable ids S1, S2, …"""
        seen = {s.url for s in self.sources}
        added: list[SourceDoc] = []
        for d in docs:
            if d.url and d.url in seen:
                continue
            d.id = f"S{len(self.sources) + 1}"
            self.sources.append(d)
            seen.add(d.url)
            added.append(d)
        return added


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class AgentLoop:
    def __init__(self, cfg: Config, bundle: LLMBundle, registry: ToolRegistry, tracer: TraceStore):
        self.cfg = cfg
        self.bundle = bundle
        self.registry = registry
        self.tracer = tracer
        self.system_prompt = prompts.load("system_orchestrator")

    # --------------------------------------------------------------------- #
    def _react(self, ctx: RunContext, messages: list[dict[str, Any]],
               max_rounds: int, ev) -> None:
        """The ReAct round loop. Mutates `messages` and `ctx` in place. Used
        by both the first run and conversational follow-ups."""
        sid = ctx.session_id
        schemas = self.registry.openai_schemas()
        last_sig: tuple[str, str] | None = None
        streak = 0
        for rnd in range(1, max_rounds + 1):
            ev("round_start", "orchestrator", {"round": rnd})
            resp = self.bundle.main.generate(
                messages, tools=schemas,
                meta={"session_id": sid, "round": rnd, "node": "orchestrator",
                      "source": "agent_chat"},
            )
            ev("llm_round", "orchestrator", {
                "round": rnd, "finish_reason": resp.finish_reason,
                "has_tool_call": bool(resp.tool_calls),
                "text_preview": resp.text[:240],
                "usage": resp.usage.model_dump(),
            })

            if not resp.tool_calls:
                ctx.final_text = resp.text
                messages.append({"role": "assistant", "content": resp.text})
                ev("final_answer", "orchestrator", {"text": resp.text})
                return

            tc = resp.tool_calls[0]  # AI Brain pattern: first only, no parallel
            messages.append({
                "role": "assistant", "content": resp.text or None,
                "tool_calls": [{
                    "id": tc.id, "type": "function",
                    "function": {"name": tc.name,
                                 "arguments": json.dumps(tc.arguments, ensure_ascii=False)},
                }],
            })

            sig = (tc.name, json.dumps(tc.arguments, sort_keys=True, ensure_ascii=False))
            streak = streak + 1 if sig == last_sig else 1
            last_sig = sig

            if streak >= self.cfg.dead_loop_threshold:
                ev("dead_loop", "orchestrator", {"tool": tc.name, "streak": streak})
                messages.append({
                    "role": "tool", "tool_call_id": tc.id, "name": tc.name,
                    "content": json.dumps({
                        "note": "Identical call repeated; the result has not "
                                "changed. STOP calling this tool. If the report "
                                "is ready call write_report, otherwise answer now.",
                    }),
                })
                messages.append({
                    "role": "system",
                    "content": "Dead-loop guard tripped. Produce the final "
                               "answer or call write_report. No repeated calls.",
                })
                continue

            ev("tool_call", tc.name, {"arguments": tc.arguments})
            try:
                result = self.registry.dispatch(tc.name, tc.arguments, ctx)
                model_view = result.get("model_view", {"summary": result.get("summary", "ok")})
                ev("tool_result", tc.name, {"summary": result.get("summary", ""),
                                            "detail": model_view})
                content = json.dumps(model_view, ensure_ascii=False)[: self.cfg.tool_result_max_chars]
            except ToolValidationError as e:
                ev("tool_error", tc.name, {"kind": "validation", "detail": str(e)})
                content = json.dumps({"error": "validation", "detail": str(e),
                                      "hint": "fix the arguments and call again"})
            except ToolExecutionError as e:
                ev("tool_error", tc.name, {"kind": "execution", "detail": str(e)})
                content = json.dumps({"error": "execution", "detail": str(e)})

            # paired write-back — ALWAYS, even on error/empty
            messages.append({"role": "tool", "tool_call_id": tc.id,
                              "name": tc.name, "content": content})
        else:
            ev("max_rounds", "orchestrator", {"max_rounds": max_rounds})

    # --------------------------------------------------------------------- #
    def run(self, query: str, session_id: str | None = None) -> RunContext:
        sid = session_id or uuid.uuid4().hex[:12]
        self.tracer.create_run(sid, query, self.bundle.mock_mode)
        ctx = RunContext(sid, query, self.cfg, self.bundle, self.tracer)
        ev = lambda kind, node, payload: self.tracer.log_event(sid, kind, node, payload)
        ev("run_start", "orchestrator", {"query": query, "mock_mode": self.bundle.mock_mode})

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": query},
        ]
        try:
            self._react(ctx, messages, self.cfg.max_rounds, ev)
            # safety net: the first run must always produce a report
            if ctx.report is None:
                ev("safety_net", "reporter", {"reason": "model did not call write_report"})
                try:
                    self.registry.dispatch("write_report", {}, ctx)
                except Exception as e:  # noqa: BLE001
                    ev("safety_net_failed", "reporter", {"error": str(e)})
            status = "completed" if ctx.report is not None else "failed"
            report_md, result_json = self._persist(ctx)
            self.tracer.save_conversation(sid, messages)
            self.tracer.finish_run(sid, status, report_md, result_json)
            ev("run_end", "orchestrator", {"status": status, "candidates": len(ctx.ranked)})
            return ctx
        except Exception as e:  # noqa: BLE001 - never crash the caller
            ev("run_error", "orchestrator", {"error": f"{type(e).__name__}: {e}"})
            report_md, result_json = self._persist(ctx)
            self.tracer.save_conversation(sid, messages)
            self.tracer.finish_run(sid, "error", report_md, result_json)
            return ctx

    # --------------------------------------------------------------------- #
    def follow_up(self, session_id: str, message: str) -> RunContext:
        """Continue an existing session: the full prior transcript + report
        become the context, so the user can drill into the (hierarchical)
        report by conversation — progressive disclosure, not a fresh run."""
        ev = lambda kind, node, payload: self.tracer.log_event(session_id, kind, node, payload)
        run_row = self.tracer.get_run(session_id) or {}
        query = run_row.get("query", "")
        ctx = RunContext(session_id, query, self.cfg, self.bundle, self.tracer)

        # rehydrate prior state from the stored report so follow-up tool calls
        # (e.g. "find one more") still have sources/candidates to work with
        rj = run_row.get("result_json")
        if rj:
            try:
                rep = FinalReport.model_validate_json(rj)
                ctx.report = rep
                ctx.sources = list(rep.sources)
                ctx.ranked = list(rep.ranked_candidates)
                ctx.candidates = [rc.candidate for rc in rep.ranked_candidates]
            except Exception:  # noqa: BLE001 - tolerate a malformed/old run
                pass

        prior = self.tracer.get_conversation(session_id)
        if prior:
            messages = list(prior) + [{"role": "user", "content": message}]
        else:
            # older run with no saved transcript: synthesize context from report
            from nodes.reporter import render_markdown

            base = render_markdown(ctx.report) if ctx.report else "(无先前报告)"
            messages = [
                {"role": "system", "content": self.system_prompt},
                {"role": "user", "content": query},
                {"role": "assistant", "content": "已完成调研，报告如下：\n\n" + base[:6000]},
                {"role": "user", "content": message},
            ]

        ev("followup_start", "user", {"message": message})
        try:
            self._react(ctx, messages, self.cfg.follow_up_max_rounds, ev)
            report_md, result_json = self._persist(ctx)
            self.tracer.save_conversation(session_id, messages)
            self.tracer.finish_run(session_id, "completed", report_md, result_json)
            ev("run_end", "orchestrator",
               {"status": "completed", "followup": True, "answer": ctx.final_text[:240]})
            return ctx
        except Exception as e:  # noqa: BLE001
            ev("run_error", "orchestrator", {"error": f"{type(e).__name__}: {e}"})
            self.tracer.save_conversation(session_id, messages)
            self.tracer.finish_run(session_id, "error", run_row.get("report_md", ""),
                                   run_row.get("result_json", "{}"))
            return ctx

    # --------------------------------------------------------------------- #
    def _persist(self, ctx: RunContext) -> tuple[str, str]:
        runs_dir = ROOT / "runs"
        runs_dir.mkdir(parents=True, exist_ok=True)
        if ctx.report is not None:
            from nodes.reporter import render_markdown  # late import; avoids cycle

            report_md = render_markdown(ctx.report)
            result_json = ctx.report.model_dump_json(indent=2)
        else:
            report_md = f"# {ctx.query}\n\n_Run incomplete — no report produced._\n"
            result_json = json.dumps({"query": ctx.query, "status": "incomplete"},
                                     ensure_ascii=False, indent=2)
        (runs_dir / f"{ctx.session_id}.md").write_text(report_md, encoding="utf-8")
        (runs_dir / f"{ctx.session_id}.json").write_text(result_json, encoding="utf-8")
        return report_md, result_json
