"""Shared helpers for node tools."""

from __future__ import annotations

import re
from typing import Any


def meta(ctx: Any, node: str) -> dict[str, Any]:
    """Trace context for a node's internal LLM call. `round` is 0 because
    node calls are sub-steps, not orchestrator rounds; the MockLLMClient also
    reads `node` to dispatch deterministically."""
    return {"session_id": ctx.session_id, "round": 0, "node": node, "source": "node"}


# --------------------------------------------------------------------------- #
# Deterministic evidence grounding (zero-token, highest-ROI anti-hallucination)
#
# Before this, the "deterministic citation check" only verified that an
# evidence's `source_id` *existed*. A model could attach a real source id to a
# completely fabricated `quote` and it passed — silently breaking the whole
# evidence-bound promise. These helpers add the missing teeth: the quote must
# actually appear (verbatim, whitespace/case-insensitive) in the cited source,
# and the evidence url, if given, must match that source's url.
# --------------------------------------------------------------------------- #

_WS = re.compile(r"\s+")


def norm_text(s: str) -> str:
    """Whitespace- and case-insensitive normalization for substring matching.
    Robust to the model reflowing/whitespacing a verbatim quote, while still
    requiring the quote's actual characters to be present in the source."""
    return _WS.sub("", (s or "")).lower()


def source_match_text(src: Any) -> str:
    """Everything a verbatim quote is allowed to match against: the page
    raw_text + snippet + title. For the offline mock corpus raw_text is the
    entry JSON, so a quote that is one of its string values is still a
    substring — keeping hermetic tests grounded without special-casing."""
    return f"{getattr(src, 'raw_text', '')}\n{getattr(src, 'snippet', '')}\n{getattr(src, 'title', '')}"


def quote_grounded(quote: str, src: Any) -> bool:
    """True iff `quote` (normalized) is a non-empty substring of the cited
    source. A fabricated quote on a real source_id returns False."""
    q = norm_text(quote)
    return bool(q) and q in norm_text(source_match_text(src))


def url_consistent(url: str, src: Any) -> bool:
    """Evidence url must be empty or equal the cited source's url (a
    fabricated url on a real source_id is itself a hallucination)."""
    if not url:
        return True
    canon = lambda u: (u or "").rstrip("/").lower()
    return canon(url) == canon(getattr(src, "url", ""))
