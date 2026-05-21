"""Retrieval layer behind a single `SearchProvider` abstraction.

Default is real keyword/API search (DDGS + Wikipedia + GitHub) — the
challenge only requires keyword *or* vector retrieval, and there is no static
corpus to embed. A `VectorSearchProvider` would be a drop-in here; not built
on purpose (see README task-three Q4). `local_mock` gives a fully offline,
deterministic corpus so everything runs with zero keys/network."""

from core.config import Config
from datasources.arxiv_provider import ArxivProvider
from datasources.base import SearchProvider
from datasources.ddgs_provider import DdgsProvider
from datasources.gitee_provider import GiteeProvider
from datasources.github_provider import GithubProvider
from datasources.huggingface_provider import HuggingFaceProvider
from datasources.juejin_provider import JuejinProvider
from datasources.local_mock import LocalMockProvider
from datasources.wikipedia_provider import WikipediaProvider

_REGISTRY: dict[str, type[SearchProvider]] = {
    "ddgs": DdgsProvider,
    "wikipedia": WikipediaProvider,
    "github": GithubProvider,
    "gitee": GiteeProvider,
    "huggingface": HuggingFaceProvider,
    "juejin": JuejinProvider,
    "arxiv": ArxivProvider,
    "mock": LocalMockProvider,
}


def build_providers(cfg: Config) -> list[SearchProvider]:
    """Instantiate providers in configured preference order. Unknown names
    are skipped rather than fatal (resilience over strictness)."""
    out: list[SearchProvider] = []
    for name in cfg.search_providers:
        cls = _REGISTRY.get(name)
        if cls is not None:
            out.append(cls(cfg))
    if not out:
        out.append(LocalMockProvider(cfg))
    return out
