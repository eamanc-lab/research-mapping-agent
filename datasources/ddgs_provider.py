"""DuckDuckGo via `ddgs` — no API key, the default workhorse. It is a
metasearch aggregator (Bing/Brave/Google/Wikipedia) and will rate-limit, so
calls are best-effort and never raise."""

from __future__ import annotations

from core.schema import SourceDoc
from datasources.base import SearchProvider


class DdgsProvider(SearchProvider):
    name = "ddgs"

    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        try:
            from ddgs import DDGS

            with DDGS() as ddgs:
                hits = list(ddgs.text(query, max_results=top_k))
        except Exception:
            return []
        out: list[SourceDoc] = []
        for h in hits:
            url = h.get("href") or h.get("url") or ""
            if not url:
                continue
            body = h.get("body") or h.get("snippet") or ""
            out.append(
                SourceDoc(
                    id="", url=url, title=h.get("title", ""),
                    snippet=body[:500], source_type="ddgs", raw_text=body,
                )
            )
        return out
