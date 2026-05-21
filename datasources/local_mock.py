"""Offline deterministic corpus. Each entry becomes a SourceDoc whose
raw_text is the candidate JSON, so the (mock or real) extractor has concrete,
citable text to work from. Always succeeds — zero network, zero keys."""

from __future__ import annotations

import json
from pathlib import Path

from core.config import ROOT
from core.schema import SOURCE_SIGNAL, SourceDoc
from datasources.base import SearchProvider

_CORPUS = ROOT / "tests" / "fixtures" / "mock_corpus.json"


class LocalMockProvider(SearchProvider):
    name = "mock"

    def search(self, query: str, top_k: int) -> list[SourceDoc]:
        if not _CORPUS.exists():
            return []
        entries = json.loads(_CORPUS.read_text(encoding="utf-8"))
        tokens = [t for t in query.lower().replace("/", " ").split() if len(t) > 1]

        def relevant(e: dict) -> bool:
            blob = json.dumps(e, ensure_ascii=False).lower()
            return not tokens or any(t in blob for t in tokens)

        hits = [e for e in entries if relevant(e)] or entries
        out: list[SourceDoc] = []
        for e in hits[:top_k]:
            out.append(
                SourceDoc(
                    id="",
                    url=e.get("url", f"mock://{e.get('id', e.get('name'))}"),
                    title=e.get("name", ""),
                    snippet=e.get("evidence_quote", "")[:500],
                    source_type="mock",
                    raw_text=json.dumps(e, ensure_ascii=False),
                    signal_score=SOURCE_SIGNAL["mock"],
                )
            )
        return out
