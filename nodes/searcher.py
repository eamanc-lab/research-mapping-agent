"""Searcher node — fully deterministic (no LLM). Retrieval and dedup are
mechanical; only *query generation* is LLM work and that lives in the Planner.
Multi-provider with per-(provider,query) SQLite caching for cost control."""

from __future__ import annotations

from datetime import datetime, timezone

from pydantic import BaseModel, Field

from core.tool import tool
from datasources import build_providers
from datasources.base import ProviderError, SearchCache


class SearchInput(BaseModel):
    queries: list[str] = Field(
        default_factory=list,
        description="Search queries. If empty, uses the plan keywords / the original need.",
    )
    top_k: int | None = Field(default=None, description="Results per provider per query")


def _providers(ctx):
    if getattr(ctx, "_providers", None) is None:
        if ctx.bundle.mock_mode:
            # No keys -> stay fully offline & deterministic (local corpus).
            from datasources.local_mock import LocalMockProvider

            ctx._providers = [LocalMockProvider(ctx.cfg)]
        else:
            ctx._providers = build_providers(ctx.cfg)
    return ctx._providers


def _cache(ctx) -> SearchCache:
    if getattr(ctx, "_cache", None) is None:
        ctx._cache = SearchCache(ctx.cfg.search_cache_ttl_hours)
    return ctx._cache


@tool(
    "search_web",
    "Retrieve real sources from web/Wikipedia/GitHub for the given queries. "
    "Call again later with a focused query if the reviewer asks for more.",
    SearchInput,
)
def search_web(ctx, args: SearchInput) -> dict:
    cfg = ctx.cfg
    top_k = args.top_k or cfg.search_top_k
    queries = [q.strip() for q in args.queries if q and q.strip()]
    if not queries:
        queries = (ctx.plan.search_keywords if ctx.plan else None) or [ctx.query]

    cache = _cache(ctx)
    collected = []
    for q in queries:
        for p in _providers(ctx):
            key = SearchCache.key(p.name, q, top_k)
            docs = cache.get(key)
            from_cache = docs is not None
            err: str | None = None
            if docs is None:
                try:
                    docs = p.search(q, top_k)
                    # A legitimate result (incl. empty) is cached for the TTL.
                    # A transient failure raises ProviderError below and
                    # bypasses cache.put so a flaky 503 won't poison the
                    # next 24h of identical queries.
                    cache.put(key, docs)
                except ProviderError as e:
                    docs = []
                    err = f"ProviderError: {str(e)[:160]}"
                except Exception as e:  # shouldn't happen — providers should
                    # raise ProviderError on transient failures and never let
                    # arbitrary exceptions escape, but stay defensive
                    docs = []
                    err = f"{type(e).__name__}: {str(e)[:160]}"
            stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            for d in docs or []:
                if not d.fetched_at:
                    d.fetched_at = stamp        # provenance for the appendix
            ctx.tracer.log_event(
                ctx.session_id, "search_provider", "searcher",
                {"provider": p.name, "query": q, "hits": len(docs or []),
                 "cached": from_cache, "error": err},
            )
            collected.extend(docs or [])

    added = ctx.add_sources(collected)
    ctx.search_count += 1
    # Bound total retained sources (cost + context control). With 7 providers
    # the theoretical ceiling is well above max_total_sources, so we have to
    # trim — but trimming the tail by INSERTION order silently drops whichever
    # provider happened to come last (often the high-signal arxiv / hf).
    # Instead, pick the highest-signal cap sources, then REMOVE the dropped
    # ones in place — insertion order (and therefore the already-assigned
    # `S1..Sn` ids that any earlier-extracted candidate is now citing in
    # `evidence.source_id`) is preserved. A dropped low-signal `S#` simply
    # gates ungrounded evidence — grounding will strip it, which is the
    # intended behaviour. Surfaces "holes" in the S-numbering, which is
    # cosmetic, not a correctness issue.
    cap = ctx.cfg.search_max_total
    if len(ctx.sources) > cap:
        keep = set(map(id, sorted(
            ctx.sources,
            key=lambda s: -float(getattr(s, "signal_score", 0.4) or 0.4),
        )[:cap]))
        ctx.sources = [s for s in ctx.sources if id(s) in keep]
    return {
        "summary": f"search #{ctx.search_count}: +{len(added)} new sources "
                   f"(total {len(ctx.sources)}) over {len(queries)} queries",
        "model_view": {
            "new_sources": [
                {"id": s.id, "title": s.title, "url": s.url, "source_type": s.source_type}
                for s in added
            ],
            "total_sources": len(ctx.sources),
        },
    }
