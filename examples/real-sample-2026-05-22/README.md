# Real-Run Sample · 2026-05-22

> A **frozen snapshot of one actual real-key run** of Research Mapping Agent,
> captured on 2026-05-22 for evaluators who want to see the system's real
> output without spinning up a key themselves.
>
> *Companion to `examples/sample_report.md` (MOCK offline fixture) — this
> sample is the live counterpart and the two together cover the spec's
> "at least one example input and corresponding output report" requirement.*

---

## What's in here

| File | What |
|---|---|
| `report.md` | The Markdown report produced by `nodes/reporter.py`. Has `[S#]` citations, the 5-dimension score table for each candidate, and a sources appendix. |
| `result.json` | The structured `FinalReport` (Pydantic). Same data, machine-parsable. Includes the populated `localized_md.fr` so this snapshot also exercises the `translate_report` tool. |
| `README.md` | This file. |

---

## Run conditions (the only honest way to read the snapshot)

| Item | Value |
|---|---|
| Date | 2026-05-22 |
| Main model | **qwen-plus** (DashScope, real key) |
| Reviewer model | **gemini-2.5-flash** (Google OpenAI-compat endpoint, real key) |
| Search sources actually hit | DDGS + GitHub (the other 5 providers raised `ProviderError` due to anti-bot / rate limits / query mismatch — see "Honest caveats" below) |
| Total sources retrieved | 80 (capped at `max_total_sources`, signal-score trimmed) |
| Tool calls in the loop | ~7 rounds, ~18 LLM calls, ~53.8k tokens |
| Candidates returned | **3** (the model honoured `evidence-bound` and refused to pad to 5) |

## What's worth looking at

1. **Candidates are real GitHub users**, not invented:
   - `何星宇`, `itheima-teach`, `xyy0505` — every quote in `evidence[]`
     traces back to a verbatim substring of an actual page in `sources[]`.
2. **Reviewer dropped the rest** — the original extraction surfaced more
   names, but cross-model review flagged them and the reporter enforced
   the verdict. The honest 3 < the requested 5 is the *intended* behaviour
   (omission > fabrication).
3. **`localized_md.fr`** is the result of the `translate_report` follow-up
   tool — the same report rendered into French with `[S#]` citation
   anchors preserved verbatim, so cross-language sourcing still resolves.
4. **Source appendix** at the bottom of `report.md` shows every URL the
   system actually fetched, plus `fetched_at` timestamps.

## Honest caveats

Real-world retrieval is **non-deterministic** — re-running won't reproduce
this exact snapshot. The web changes, search APIs rate-limit differently
each hour. That's *why* this artifact is frozen and shipped: it captures
one point in time so evaluators can see real output even when their own
re-run lands somewhere slightly different.

This run also exposed real provider behaviours we already document as
deferred P2 in `挑战题方案.md §8`:

- **Gitee / Juejin** returned HTTP 403 (`ProviderError` raised → not
  cached → next run retries). Anti-bot, not our bug.
- **HuggingFace / arXiv** returned 0 hits on the long mixed-language
  query the planner generated. Provider-side keyword sensitivity; the
  planner's query-fanout to per-provider variants is the right next step.
- **Wikipedia** rate-limited (`403 Forbidden`) — short backoff fix lined
  up under P2.

None of these blocked the run; the deterministic safety nets (DDGS +
GitHub, signal-score sort, ProviderError contract) kept the pipeline
producing real candidates.

## Reproduce

```bash
# Real keys → DASHSCOPE_API_KEY (main) + GEMINI_API_KEY (reviewer)
python cli.py "我们想找 5 位在 AI Agent / RAG / LangGraph 方向有实战经验的中文开发者，最好有 GitHub、博客或公开项目"
```

Don't expect bit-identical output. *Do* expect: 1-5 real candidates with
real `[S#]` evidence traceable to real URLs, or an honest "0 candidates,
evidence below the bar" if the day's retrieval is thin.
