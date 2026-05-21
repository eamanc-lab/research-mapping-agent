"""DuckDuckGo via `ddgs` — no API key, the default workhorse. It is a
metasearch aggregator (Bing/Brave/Google/Wikipedia) and will rate-limit, so
calls are best-effort and never raise."""

from __future__ import annotations

from core.schema import SOURCE_SIGNAL, SourceDoc
from datasources.base import ProviderError, SearchProvider

# A whitelist that biases DuckDuckGo toward sites that actually host
# developer-authored content. Without this, ~88% of real-run DDGS hits land on
# generic tutorial / marketing pages that mention RAG/Agent but aren't the
# candidates themselves. Configurable via cfg.ddgs_site_whitelist.
_DEFAULT_WHITELIST = (
    "github.com", "gitee.com", "huggingface.co", "juejin.cn",
    "zhihu.com", "bilibili.com", "arxiv.org", "infoq.cn", "csdn.net",
)


class DdgsProvider(SearchProvider):
    name = "ddgs"

    def _rewrite(self, query: str) -> str:
        """Append a `site:` disjunction so DDGS prefers authored / repo /
        academic surfaces. Returns the query unchanged if the whitelist is
        empty (opt-out via empty config list)."""
        wl = list(getattr(self.cfg, "ddgs_site_whitelist", None) or _DEFAULT_WHITELIST)
        if not wl:
            return query
        sites = " OR ".join(f"site:{d}" for d in wl)
        return f"{query} ({sites})"

    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        try:
            from ddgs import DDGS

            with DDGS() as ddgs:
                hits = list(ddgs.text(self._rewrite(query), max_results=top_k))
        except Exception as e:
            raise ProviderError(f"ddgs failed: {type(e).__name__}: {e}") from e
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
                    signal_score=SOURCE_SIGNAL["ddgs"],
                )
            )
        return out
