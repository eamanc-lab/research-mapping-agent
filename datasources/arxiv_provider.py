"""arXiv search — first-author papers are a strong engineering-depth
signal. The plain Atom export at export.arxiv.org needs no key, returns
authors and abstracts, and is parser-friendly with only stdlib XML.

We deliberately stay conservative on parsing (defusedxml not pulled in to
keep deps lean — arXiv is a known-trusted source, not user input). Any
failure returns [] so retrieval falls back to other providers."""

from __future__ import annotations

import xml.etree.ElementTree as ET

import httpx

from core.schema import SOURCE_SIGNAL, SourceDoc
from datasources.base import ProviderError, SearchProvider

# arXiv now 301-redirects http→https; using https directly avoids one round-trip
# and the redirect-follow flag (httpx defaults to redirect=False).
_API = "https://export.arxiv.org/api/query"
_NS = {"a": "http://www.w3.org/2005/Atom"}
_UA = "research-mapping-agent/0.1 (interview challenge)"


class ArxivProvider(SearchProvider):
    name = "arxiv"

    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        try:
            r = httpx.get(
                _API,
                params={
                    # all-fields search; sort by submission date (recent first
                    # is more relevant than relevance for evaluating actively
                    # publishing practitioners)
                    "search_query": f"all:{query}",
                    "sortBy": "submittedDate",
                    "sortOrder": "descending",
                    "start": 0, "max_results": top_k,
                },
                headers={"User-Agent": _UA},
                # arXiv occasionally takes >15s under load; bumping to 30s
                # keeps the provider useful without making the whole search
                # round wait noticeably longer (other providers run in
                # parallel-by-loop, and 30s is still safely under the agent
                # round budget).
                timeout=30.0,
                follow_redirects=True,
            )
        except Exception as e:
            raise ProviderError(
                f"arxiv failed: {type(e).__name__}: {e}"
            ) from e
        if r.status_code != 200:
            raise ProviderError(f"arxiv HTTP {r.status_code}")
        try:
            root = ET.fromstring(r.text)
        except Exception as e:
            raise ProviderError(f"arxiv parse failed: {e}") from e

        out: list[SourceDoc] = []
        for entry in root.findall("a:entry", _NS):
            link_el = entry.find("a:id", _NS)
            url = link_el.text.strip() if (link_el is not None and link_el.text) else ""
            title_el = entry.find("a:title", _NS)
            title = (title_el.text or "").strip() if title_el is not None else ""
            abs_el = entry.find("a:summary", _NS)
            abstract = (abs_el.text or "").strip() if abs_el is not None else ""
            published_el = entry.find("a:published", _NS)
            published = (published_el.text or "").strip() if published_el is not None else ""
            authors = [
                (a.findtext("a:name", default="", namespaces=_NS) or "").strip()
                for a in entry.findall("a:author", _NS)
            ]
            authors = [a for a in authors if a]
            first_author = authors[0] if authors else ""
            categories = [
                (c.attrib.get("term") or "")
                for c in entry.findall("a:category", _NS)
            ]
            categories = [c for c in categories if c][:5]
            text = (
                f"arxiv paper title={title} | "
                f"first_author={first_author} | "
                f"all_authors={'; '.join(authors)} | "
                f"published={published} | "
                f"categories={','.join(categories)} | "
                f"url={url} | abstract: {abstract}"
            )
            out.append(
                SourceDoc(
                    id="", url=url, title=title,
                    snippet=abstract[:500],
                    source_type="arxiv", raw_text=text,
                    signal_score=SOURCE_SIGNAL["arxiv"],
                )
            )
        return out
