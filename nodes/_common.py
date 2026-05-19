"""Shared helpers for node tools."""

from __future__ import annotations

from typing import Any


def meta(ctx: Any, node: str) -> dict[str, Any]:
    """Trace context for a node's internal LLM call. `round` is 0 because
    node calls are sub-steps, not orchestrator rounds; the MockLLMClient also
    reads `node` to dispatch deterministically."""
    return {"session_id": ctx.session_id, "round": 0, "node": node, "source": "node"}
