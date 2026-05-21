"""SearchProvider contract + a SQLite query cache shared by all providers.

Caching is a cost-control lever (challenge bonus): identical (provider, query,
top_k) within TTL never hits the network/API again."""

from __future__ import annotations

import hashlib
import json
import sqlite3
import threading
import time
from abc import ABC, abstractmethod
from pathlib import Path

from core.config import ROOT, Config
from core.schema import SourceDoc


class ProviderError(Exception):
    """Transient retrieval failure (network / 5xx / parse / rate-limit).

    Providers raise this so the searcher can tell a legitimate "0 hits"
    apart from "I couldn't talk to the API". The distinction matters because
    SearchCache must NOT cache a transient failure: caching [] for 24h after
    a single 503 would poison the next 24h of identical queries. Raising lets
    the searcher record the error in the trace event and skip the cache.put
    branch entirely."""


class SearchProvider(ABC):
    name: str = "base"

    def __init__(self, cfg: Config) -> None:
        self.cfg = cfg

    @abstractmethod
    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        """Return SourceDocs (id left empty; RunContext assigns stable ids).

        Raise `ProviderError` on a transient failure (timeout / 5xx / parse
        error) so the searcher does not cache the empty result. Return [] only
        for a legitimate zero-hit query — that IS cached so we don't re-ask
        within the TTL. Returning [] on failure (the old contract) silently
        poisoned the cache for 24h after every flaky 503; do not regress."""


class SearchCache:
    """Tiny SQLite KV cache. Separate file from the trace db on purpose."""

    def __init__(self, ttl_hours: int) -> None:
        path = ROOT / "runs" / "search_cache.db"
        path.parent.mkdir(parents=True, exist_ok=True)
        self._ttl = ttl_hours * 3600
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS cache(k TEXT PRIMARY KEY, ts REAL, payload TEXT)"
        )
        self._db.commit()
        self._lock = threading.Lock()

    @staticmethod
    def key(provider: str, query: str, top_k: int) -> str:
        return hashlib.sha1(f"{provider}|{query}|{top_k}".encode()).hexdigest()

    def get(self, k: str) -> list[SourceDoc] | None:
        cur = self._db.execute("SELECT ts,payload FROM cache WHERE k=?", (k,))
        row = cur.fetchone()
        if not row or (time.time() - row[0]) > self._ttl:
            return None
        return [SourceDoc(**d) for d in json.loads(row[1])]

    def put(self, k: str, docs: list[SourceDoc]) -> None:
        with self._lock:
            self._db.execute(
                "INSERT OR REPLACE INTO cache(k,ts,payload) VALUES(?,?,?)",
                (k, time.time(), json.dumps([d.model_dump() for d in docs], ensure_ascii=False)),
            )
            self._db.commit()
