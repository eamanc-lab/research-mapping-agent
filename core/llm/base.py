"""The one abstraction every model provider implements.

Mirrors 粉象 AI Brain's `AIGCService`: a single `generate` entry point plus a
provider tag. Kept synchronous on purpose — the Java streaming machinery was
explicitly identified as overhead to drop for a simple Python port; the agent
loop's observability comes from per-round trace events, not token streaming.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from core.schema import LLMResponse


class LLMClient(ABC):
    provider: str = "base"
    model: str = ""

    @abstractmethod
    def generate(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        meta: dict[str, Any] | None = None,
    ) -> LLMResponse:
        """Run one chat-completion turn.

        `meta` carries trace context (session_id, round, node) so decorators
        can log without changing the call sites' concern. Implementations of
        the raw client ignore it; the LoggingDecorator consumes it.
        """

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"<{self.__class__.__name__} {self.provider}:{self.model}>"
