"""稀土掘金 (Juejin) search — main Chinese-developer blog platform with
higher signal density than the generic web. Article authors are the people
we are actually trying to find; the article body gives extractor verbatim
evidence in the right language.

Public search API, no auth. Be defensive — the platform has anti-scraping
quirks, so any failure degrades to [] (same contract as every other
provider). Articles only; we skip "pins" and "advice" which add noise."""

from __future__ import annotations

import httpx

from core.schema import SOURCE_SIGNAL, SourceDoc
from datasources.base import ProviderError, SearchProvider

_API = "https://api.juejin.cn/search_api/v1/search_ai/search"
_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)


class JuejinProvider(SearchProvider):
    name = "juejin"

    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        try:
            r = httpx.get(
                _API,
                params={
                    "aid": "2608", "uuid": "", "spider": "0",
                    "query": query, "id_type": "0", "cursor": "0",
                    "limit": str(top_k), "search_type": "0",
                },
                headers={
                    "User-Agent": _UA,
                    "Accept": "application/json",
                    "Referer": "https://juejin.cn/",
                },
                timeout=15.0,
            )
        except Exception as e:
            raise ProviderError(
                f"juejin failed: {type(e).__name__}: {e}"
            ) from e
        if r.status_code != 200:
            raise ProviderError(f"juejin HTTP {r.status_code}")
        try:
            data = r.json()
        except Exception as e:
            raise ProviderError(f"juejin parse failed: {e}") from e
        if not isinstance(data, dict) or data.get("err_no", -1) != 0:
            # the API returned a structured error code rather than HTTP error;
            # treat as transient (rate-limit / anti-bot) and don't cache
            raise ProviderError(f"juejin err_no={data.get('err_no') if isinstance(data, dict) else 'n/a'}")
        items = (data.get("data") or [])[:top_k]
        out: list[SourceDoc] = []
        for it in items:
            article = it.get("article_info") or {}
            author = it.get("author_user_info") or {}
            aid = article.get("article_id") or ""
            if not aid:
                continue
            title = article.get("title", "")
            brief = article.get("brief_content", "")
            tags = ",".join(t.get("tag_name", "") for t in (it.get("tags") or [])[:6])
            text = (
                f"juejin article id={aid} title={title} | "
                f"author={author.get('user_name', '')} ({author.get('company', '')}) | "
                f"views={article.get('view_count', 0)} "
                f"likes={article.get('digg_count', 0)} "
                f"comments={article.get('comment_count', 0)} | "
                f"tags=[{tags}] | "
                f"published={article.get('ctime', '')} | "
                f"brief: {brief}"
            )
            out.append(
                SourceDoc(
                    id="", url=f"https://juejin.cn/post/{aid}",
                    title=title,
                    snippet=brief[:500],
                    source_type="juejin", raw_text=text,
                    signal_score=SOURCE_SIGNAL["juejin"],
                )
            )
        return out
