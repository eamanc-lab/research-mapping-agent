"""Wikipedia / MediaWiki search — no API key, stable. Used mostly for
fact-checking a person's background. Queries zh then en."""

from __future__ import annotations

import re

import httpx

from core.schema import SOURCE_SIGNAL, SourceDoc
from datasources.base import ProviderError, SearchProvider

_TAG = re.compile(r"<[^>]+>")
_UA = "research-mapping-agent/0.1 (interview challenge; contact: local)"


class WikipediaProvider(SearchProvider):
    name = "wikipedia"

    def _query_lang(self, lang: str, query: str, top_k: int) -> list[SourceDoc]:
        url = f"https://{lang}.wikipedia.org/w/api.php"
        params = {
            "action": "query", "list": "search", "srsearch": query,
            "format": "json", "srlimit": top_k,
        }
        try:
            r = httpx.get(url, params=params, headers={"User-Agent": _UA}, timeout=15.0)
            r.raise_for_status()
            data = r.json()
        except Exception as e:
            raise ProviderError(
                f"wikipedia({lang}) failed: {type(e).__name__}: {e}"
            ) from e
        out: list[SourceDoc] = []
        for item in data.get("query", {}).get("search", []):
            title = item.get("title", "")
            snippet = _TAG.sub("", item.get("snippet", ""))
            page = title.replace(" ", "_")
            out.append(
                SourceDoc(
                    id="", url=f"https://{lang}.wikipedia.org/wiki/{page}",
                    title=title, snippet=snippet,
                    source_type="wikipedia", raw_text=snippet,
                    signal_score=SOURCE_SIGNAL["wikipedia"],
                )
            )
        return out

    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        half = max(1, top_k // 2)
        return (self._query_lang("zh", query, half) +
                self._query_lang("en", query, top_k - half))
