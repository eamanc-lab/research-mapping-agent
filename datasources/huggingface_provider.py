"""HuggingFace Hub search — where AI Agent / RAG / LLM practitioners actually
ship things. An uploaded model, a published Space, or a curated dataset is
much stronger evidence of hands-on work than a blog post about the topic.

Public API, no token required (rate-limited but generous). We search models,
spaces, datasets separately so one query yields evidence across surfaces;
each result records the author handle so the extractor can cluster them."""

from __future__ import annotations

import httpx

from core.schema import SOURCE_SIGNAL, SourceDoc
from datasources.base import ProviderError, SearchProvider

_BASE = "https://huggingface.co/api"
_UA = "research-mapping-agent/0.1"


class HuggingFaceProvider(SearchProvider):
    name = "huggingface"

    def _get(self, path: str, params: dict | None = None) -> list | dict:
        """All HF endpoints we hit are main searches; raise on failure so the
        searcher doesn't cache an empty result for 24h after a single 5xx."""
        try:
            r = httpx.get(f"{_BASE}{path}", params=params or {},
                          headers={"User-Agent": _UA, "Accept": "application/json"},
                          timeout=15.0)
        except Exception as e:
            raise ProviderError(
                f"huggingface GET {path} failed: {type(e).__name__}: {e}"
            ) from e
        if r.status_code != 200:
            raise ProviderError(f"huggingface GET {path} -> HTTP {r.status_code}")
        try:
            return r.json()
        except Exception as e:
            raise ProviderError(f"huggingface GET {path} parse: {e}") from e

    def _model_text(self, m: dict) -> str:
        bits = [
            f"hf model {m.get('id') or m.get('modelId') or ''}",
            f"author {m.get('author', '')}",
            f"likes {m.get('likes', 0)}",
            f"downloads {m.get('downloads', 0)}",
            f"pipeline_tag {m.get('pipeline_tag', '')}",
            f"library {m.get('library_name', '')}",
            f"updated {m.get('lastModified', '')}",
            f"tags {','.join(m.get('tags', [])[:8])}",
        ]
        return " | ".join(b for b in bits if b and not b.endswith(" "))

    def _space_text(self, s: dict) -> str:
        bits = [
            f"hf space {s.get('id', '')}",
            f"author {s.get('author', '')}",
            f"likes {s.get('likes', 0)}",
            f"sdk {s.get('sdk', '')}",
            f"updated {s.get('lastModified', '')}",
            f"tags {','.join(s.get('tags', [])[:8])}",
        ]
        return " | ".join(b for b in bits if b and not b.endswith(" "))

    def _dataset_text(self, d: dict) -> str:
        bits = [
            f"hf dataset {d.get('id', '')}",
            f"author {d.get('author', '')}",
            f"downloads {d.get('downloads', 0)}",
            f"likes {d.get('likes', 0)}",
            f"updated {d.get('lastModified', '')}",
            f"tags {','.join(d.get('tags', [])[:8])}",
        ]
        return " | ".join(b for b in bits if b and not b.endswith(" "))

    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        out: list[SourceDoc] = []
        # Split top_k roughly across models / spaces / datasets so one query
        # surfaces multi-modal evidence; sort by likes (popularity proxy)
        # since the API has no relevance score, and likes-rank tends to match
        # the "real practitioner shipped this" intuition the task needs.
        n_models = max(2, top_k // 2)
        n_spaces = max(1, top_k // 3)
        n_datasets = max(1, top_k - n_models - n_spaces)

        models = self._get("/models", {"search": query, "limit": n_models,
                                       "sort": "likes", "direction": "-1"})
        for m in models if isinstance(models, list) else []:
            mid = m.get("id") or m.get("modelId") or ""
            out.append(
                SourceDoc(
                    id="", url=f"https://huggingface.co/{mid}",
                    title=f"hf model {mid}",
                    snippet=self._model_text(m)[:500],
                    source_type="huggingface", raw_text=self._model_text(m),
                    signal_score=SOURCE_SIGNAL["huggingface"],
                )
            )
        spaces = self._get("/spaces", {"search": query, "limit": n_spaces,
                                       "sort": "likes", "direction": "-1"})
        for s in spaces if isinstance(spaces, list) else []:
            sid = s.get("id", "")
            out.append(
                SourceDoc(
                    id="", url=f"https://huggingface.co/spaces/{sid}",
                    title=f"hf space {sid}",
                    snippet=self._space_text(s)[:500],
                    source_type="huggingface", raw_text=self._space_text(s),
                    signal_score=SOURCE_SIGNAL["huggingface"],
                )
            )
        datasets = self._get("/datasets", {"search": query, "limit": n_datasets,
                                           "sort": "likes", "direction": "-1"})
        for d in datasets if isinstance(datasets, list) else []:
            did = d.get("id", "")
            out.append(
                SourceDoc(
                    id="", url=f"https://huggingface.co/datasets/{did}",
                    title=f"hf dataset {did}",
                    snippet=self._dataset_text(d)[:500],
                    source_type="huggingface", raw_text=self._dataset_text(d),
                    signal_score=SOURCE_SIGNAL["huggingface"],
                )
            )
        return out
