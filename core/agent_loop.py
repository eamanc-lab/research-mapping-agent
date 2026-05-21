"""The ReAct agent loop — the distilled essence of a prior in-house Java
framework's `AgentLoopExecutor`, including the bugs we paid for:

  * hard round cap (no infinite loops);
  * **paired tool_call/tool_result write-back even when the result is empty**
    — skip it and the model re-issues the same call forever;
  * dead-loop valve: N identical consecutive calls -> force a text answer;
  * "no tool_call means done" (standard OpenAI function-calling semantics);
  * a deterministic safety net so a report ALWAYS exists.

Nodes are tools; the loop is generic and knows nothing about Planner/Searcher
/etc. RunContext is the shared scratchpad (the prior framework's PlanState), kept out of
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
    LLMResponse,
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
    cancel: Any = None  # optional threading.Event; set by the web layer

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
        # Second-search deterministic safety net: when the reviewer sets
        # needs_second_search=true, the model is FREE to decide how to act
        # (agent autonomy — we do NOT hard-wire a pipeline). But if it then
        # tries to finish / write the report WITHOUT having searched again,
        # we intercept exactly once and force the missing search. Once-only
        # so it can still legitimately conclude after honestly retrying.
        pending_second_query: str | None = None
        second_search_forced = False
        spent = 0  # cumulative tokens — hard cost ceiling
        last_prompt_tokens = 0  # surfaced by the API on each round; drives compact
        for rnd in range(1, max_rounds + 1):
            if ctx.cancel is not None and ctx.cancel.is_set():
                ev("run_cancelled", "orchestrator", {"round": rnd})
                ctx.final_text = ctx.final_text or "（运行已被用户取消）"
                return
            if spent > self.cfg.max_run_tokens:
                ev("token_budget_exhausted", "orchestrator",
                   {"spent": spent, "budget": self.cfg.max_run_tokens})
                ctx.final_text = ctx.final_text or "（已达 token 预算上限，按现有结果收尾）"
                return
            # History compaction: if the last round's prompt grew past the
            # threshold (real token count from the API, not an estimate), or
            # the message list itself is past the fallback cap, replace the
            # middle with a deterministic to-date summary rendered from ctx.
            # ctx already holds the authoritative state (sources/candidates/
            # ranked/reviews/report), so we can compact WITHOUT calling an LLM
            # — zero token, zero hallucination, fully predictable.
            #
            # In-place update (messages[:] = ...) is critical: run()/follow_up()
            # save the SAME list reference to the conversation store after
            # _react() returns. Rebinding `messages` locally would persist the
            # pre-compaction state — long sessions would lose recent context on
            # follow-ups. Verified by test_history_compaction_*_persists.
            compacted = self._maybe_compact(
                messages, ctx, ev, last_prompt_tokens, rnd
            )
            if compacted is not messages:
                messages[:] = compacted
            # Pluggable prefix-cache hint. system + first user message are
            # the stable prefix worth caching. OpenAI/Gemini/Qwen-OpenAI-compat
            # rely on implicit caching → the call is a no-op for them; an
            # explicit-cache provider (Anthropic / Qwen-native) overrides
            # `hint_cacheable_prefix` to annotate the prefix.
            messages = self.bundle.main.hint_cacheable_prefix(messages, prefix_count=2)
            ev("round_start", "orchestrator", {"round": rnd})
            # Stream the turn: content deltas type out live (ephemeral, not
            # persisted); the assembled final response then drives the exact
            # same tool-call / dead-loop logic as the old sync path.
            resp: LLMResponse | None = None
            for chunk in self.bundle.main.generate_stream(
                messages, tools=schemas,
                meta={"session_id": sid, "round": rnd, "node": "orchestrator",
                      "source": "agent_chat"},
            ):
                if chunk.kind == "text" and chunk.delta:
                    self.tracer.publish_ephemeral(
                        sid, "token", "orchestrator",
                        {"round": rnd, "delta": chunk.delta},
                    )
                elif chunk.kind == "final" and chunk.response is not None:
                    resp = chunk.response
            resp = resp or LLMResponse()  # stream yielded no final (defensive)
            spent += int(resp.usage.total_tokens or 0)
            last_prompt_tokens = int(resp.usage.prompt_tokens or 0)
            ev("llm_round", "orchestrator", {
                "round": rnd, "finish_reason": resp.finish_reason,
                "has_tool_call": bool(resp.tool_calls),
                "text_preview": resp.text[:240],
                "usage": resp.usage.model_dump(), "spent_tokens": spent,
            })

            if not resp.tool_calls:
                if (pending_second_query and not second_search_forced
                        and rnd < max_rounds):
                    ev("second_search_safety_net", "orchestrator",
                       {"suggested_query": pending_second_query,
                        "trigger": "final_answer"})
                    messages.append({"role": "system", "content":
                        "Reviewer set needs_second_search=true (insufficient "
                        "evidence) but you tried to finish without it. You MUST "
                        f'call search_web with query "{pending_second_query}", '
                        "then extract_candidates → score_and_rank → "
                        "review_candidates → write_report before answering. "
                        "Do not finalize yet."})
                    second_search_forced = True
                    continue
                ctx.final_text = resp.text
                messages.append({"role": "assistant", "content": resp.text})
                ev("final_answer", "orchestrator", {"text": resp.text})
                return

            if len(resp.tool_calls) > 1:
                # protocol hardening: this agent runs exactly one tool/turn —
                # never silently drop the rest, make the model re-issue
                ev("multi_tool_call", "orchestrator",
                   {"count": len(resp.tool_calls),
                    "names": [t.name for t in resp.tool_calls]})
                messages.append({"role": "system", "content":
                    f"You emitted {len(resp.tool_calls)} tool calls in one turn. "
                    "This agent executes exactly ONE tool per turn — re-issue a "
                    "SINGLE tool call (the highest-priority next step)."})
                continue

            tc = resp.tool_calls[0]
            mv: Any = None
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

            if (tc.name == "write_report" and pending_second_query
                    and not second_search_forced and rnd < max_rounds):
                ev("second_search_safety_net", "orchestrator",
                   {"suggested_query": pending_second_query,
                    "trigger": "write_report"})
                messages.append({"role": "tool", "tool_call_id": tc.id,
                    "name": tc.name, "content": json.dumps(
                        {"error": "second_search_required",
                         "detail": f"Reviewer set needs_second_search=true; call "
                                   f"search_web('{pending_second_query}') and re-"
                                   f"extract/rank/review BEFORE write_report."},
                        ensure_ascii=False)})
                messages.append({"role": "system", "content":
                    "Do not write the report yet — a flagged second search is "
                    "still pending."})
                second_search_forced = True
                continue

            ev("tool_call", tc.name, {"arguments": tc.arguments})
            try:
                result = self.registry.dispatch(tc.name, tc.arguments, ctx)
                model_view = result.get("model_view", {"summary": result.get("summary", "ok")})
                mv = model_view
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

            # track the second-search obligation (set by reviewer, cleared by
            # an actual subsequent search_web)
            if tc.name == "search_web":
                pending_second_query = None
            elif (tc.name == "review_candidates" and isinstance(mv, dict)
                  and mv.get("needs_second_search")):
                pending_second_query = next(
                    (v.get("suggested_query") for v in mv.get("verdicts", [])
                     if v.get("suggested_query")), "") or ctx.query
        else:
            ev("max_rounds", "orchestrator", {"max_rounds": max_rounds})

    # --------------------------------------------------------------------- #
    def _maybe_compact(
        self,
        messages: list[dict[str, Any]],
        ctx: RunContext,
        ev,
        last_prompt_tokens: int,
        rnd: int,
    ) -> list[dict[str, Any]]:
        """Deterministic, zero-LLM history compaction.

        Triggers when the LAST round's prompt_tokens (real API count) crossed
        the configured ceiling, OR the message list crossed the fallback cap.
        Both thresholds live in config — the token one is primary (cost view),
        the count one is a safety net for the rare case the provider doesn't
        return prompt_tokens.

        Preserves:
          - system prompt at [0]
          - the original user query at [1] (anchor for the loop's purpose)
          - the LAST consecutive assistant↔tool pair if present (so the next
            round still has a syntactically valid recent context; cutting in
            the middle of a tool_call/tool_result couple would break the
            OpenAI tool-calling protocol).

        Replaces everything in the middle with ONE assistant message that
        renders the current run state from `ctx`. The model uses this to
        decide the next step without paying for the original verbose
        tool_result dumps it already digested.
        """
        threshold_t = getattr(self.cfg, "compact_at_prompt_tokens", 60_000)
        threshold_c = getattr(self.cfg, "compact_at_message_count", 30)
        if last_prompt_tokens <= threshold_t and len(messages) < threshold_c:
            return messages
        if len(messages) <= 3:
            return messages  # nothing meaningful to compact

        # Find a safe cut: keep system + first user, then everything from the
        # boundary of the most recent tool_call/tool_result pair.
        head = messages[:2]  # system + first user
        # Walk backwards to find the last assistant-with-tool_calls; keep it
        # and everything after (so the trailing tool_result is preserved).
        tail_start = len(messages)
        for i in range(len(messages) - 1, 1, -1):
            m = messages[i]
            if m.get("role") == "assistant" and m.get("tool_calls"):
                tail_start = i
                break
        tail = messages[tail_start:] if tail_start < len(messages) else []
        # If the tail starts with a tool_call but its tool_result is missing
        # (mid-round compaction shouldn't happen, but be defensive), drop the
        # dangling assistant — the model can re-issue the call.
        if tail and tail[0].get("role") == "assistant" and tail[0].get("tool_calls"):
            has_results = any(
                m.get("role") == "tool"
                and m.get("tool_call_id") == tc.get("id")
                for tc in tail[0].get("tool_calls", [])
                for m in tail[1:]
            )
            if not has_results:
                tail = []

        if not tail and len(messages) - 2 < 2:
            return messages  # nothing in the middle to compact

        # Render the to-date state from ctx. This is the WHOLE point of the
        # design: ctx is the authoritative scratchpad, so the summary is
        # deterministic and never lies about what got done.
        n_pass = sum(1 for r in ctx.reviews if r.verdict == "pass")
        n_flag = sum(1 for r in ctx.reviews if r.verdict not in ("pass", "unreviewed"))
        n_unrev = sum(1 for r in ctx.reviews if r.verdict == "unreviewed")
        src_breakdown = ", ".join(
            f"{k}×{v}" for k, v in sorted(
                {s.source_type: sum(1 for x in ctx.sources if x.source_type == s.source_type)
                 for s in ctx.sources}.items()
            )
        ) or "无"
        cand_names = "、".join(c.name for c in ctx.candidates[:8]) or "（暂无）"
        flag_lines = []
        for r in ctx.reviews:
            if r.verdict not in ("pass",):
                flag_lines.append(f"    · {r.candidate_id}: {r.verdict} — {r.reason[:80]}")
        flag_block = ("\n" + "\n".join(flag_lines)) if flag_lines else ""

        summary = (
            "[已完成进度 — 由系统状态确定性渲染，非模型复述]\n"
            f"- 检索来源：{len(ctx.sources)} 条（{src_breakdown}）；search_count={ctx.search_count}\n"
            f"- 抽取候选：{len(ctx.candidates)} 人 — {cand_names}\n"
            f"- 已排序：{len(ctx.ranked)} 人；"
            f"top={ctx.ranked[0].candidate.name if ctx.ranked else '—'}\n"
            f"- Reviewer 复核：{n_pass} pass / {n_flag} flagged / {n_unrev} unreviewed{flag_block}\n"
            f"- 报告状态：{'已生成（write_report 已调用）' if ctx.report else '未生成'}\n"
            "下一步：基于以上状态，决定是收尾给最终答复、调 write_report、"
            "或回头补充 search_web。先前轮的详细 tool 输出已折叠，权威状态以上为准。"
        )
        compacted = [
            *head,
            {"role": "assistant", "content": summary},
            *tail,
        ]
        ev("history_compacted", "orchestrator", {
            "round": rnd,
            "before_len": len(messages),
            "after_len": len(compacted),
            "trigger": ("prompt_tokens" if last_prompt_tokens > threshold_t
                        else "message_count"),
            "last_prompt_tokens": last_prompt_tokens,
        })
        return compacted

    # --------------------------------------------------------------------- #
    def run(self, query: str, session_id: str | None = None,
            cancel: Any = None) -> RunContext:
        sid = session_id or uuid.uuid4().hex[:12]
        self.tracer.create_run(sid, query, self.bundle.mock_mode)
        ctx = RunContext(sid, query, self.cfg, self.bundle, self.tracer)
        ctx.cancel = cancel
        ev = lambda kind, node, payload: self.tracer.log_event(sid, kind, node, payload)
        ev("run_start", "orchestrator", {"query": query, "mock_mode": self.bundle.mock_mode})

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": self.system_prompt},
            {"role": "user", "content": query},
        ]
        try:
            self._react(ctx, messages, self.cfg.max_rounds, ev)
            # safety net: a report file must always exist — but be honest
            # about whether the pipeline actually ran. (A full run that
            # legitimately finds 0 candidates is still "completed"; a run
            # where the model never even searched must NOT be dressed up as
            # completed just because the safety net wrote an empty report.)
            # Use search_count, not bool(sources): a provider returning 0
            # legit hits still ran the pipeline, and we shouldn't downgrade
            # such runs to "incomplete" just because the open web was thin
            # on the query. The honest contract is "did the model call
            # search_web at least once".
            pipeline_ran = ctx.search_count > 0
            if ctx.report is None:
                ev("safety_net", "reporter",
                   {"reason": "model did not call write_report",
                    "pipeline_ran": pipeline_ran,
                    "state": {"sources": len(ctx.sources),
                              "candidates": len(ctx.candidates),
                              "ranked": len(ctx.ranked)}})
                try:
                    self.registry.dispatch("write_report", {}, ctx)
                except Exception as e:  # noqa: BLE001
                    ev("safety_net_failed", "reporter", {"error": str(e)})
            if ctx.report is None:
                status = "failed"
            elif pipeline_ran:
                status = "completed"
            else:
                status = "incomplete"  # report exists but no search ever ran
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
    def follow_up(self, session_id: str, message: str,
                  cancel: Any = None) -> RunContext:
        """Continue an existing session: the full prior transcript + report
        become the context, so the user can drill into the (hierarchical)
        report by conversation — progressive disclosure, not a fresh run."""
        ev = lambda kind, node, payload: self.tracer.log_event(session_id, kind, node, payload)
        run_row = self.tracer.get_run(session_id) or {}
        query = run_row.get("query", "")
        ctx = RunContext(session_id, query, self.cfg, self.bundle, self.tracer)
        ctx.cancel = cancel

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
