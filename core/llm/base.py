"""The one abstraction every model provider implements.

Mirrors the prior in-house framework's `AIGCService`: a single `generate`
entry point plus a provider tag.

`generate` stays synchronous: structured node turns (Planner/Extractor/Ranker
/Reviewer) must validate a *whole* JSON document against Pydantic — a half
token stream cannot be validated, so streaming there would buy nothing and
cost correctness. Observability for those comes from the logged full call.

`generate_stream` is the opt-in token path used **only** for the conversational
layer (the orchestrator's narrative + follow-up answers) so the Claude-app-
style UI can type them out live. The default implementation below delegates to
`generate` and emits the text in one block, so every client (mock included)
is streamable for free; raw providers override it with real `stream=True`.
Either way the LoggingDecorator still persists one complete call row, so
replay/observability are identical regardless of which path was taken.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Iterator

from core.schema import LLMResponse


@dataclass
class StreamChunk:
    """One streamed delta.

      * kind="text"  — `delta` is an incremental content fragment to append
                        to the live assistant bubble.
      * kind="final" — `response` is the fully assembled LLMResponse; emitted
                        exactly once, last. Carries tool_calls/usage/finish so
                        the agent loop proceeds exactly as in the sync path.
    """

    kind: str
    delta: str = ""
    response: "LLMResponse | None" = None


class LLMClient(ABC):
    provider: str = "base"
    model: str = ""

    # Pluggable prefix-cache contract. OpenAI / Gemini OpenAI-endpoint / Qwen
    # OpenAI-compat all do prompt caching IMPLICITLY (auto-hit on a stable
    # ≥1024-token prefix), so the default implementation is a no-op and they
    # piggyback on the platform's automatic hit. Providers with an EXPLICIT
    # cache marker (Anthropic `cache_control`, Qwen native `cacheable_messages`,
    # Gemini `cachedContents`) override `hint_cacheable_prefix` to annotate the
    # prefix. Call sites stay provider-agnostic — they always call the hook;
    # the client decides what (if anything) to do. This is the canonical
    # "capability lives in the implementation class" extensibility pattern.
    supports_explicit_cache: bool = False

    def hint_cacheable_prefix(
        self,
        messages: list[dict[str, Any]],
        prefix_count: int,
    ) -> list[dict[str, Any]]:
        """Mark the first `prefix_count` messages as cacheable. Default: no-op.

        A provider with an explicit-cache mechanism overrides this to inject
        whatever marker it needs (e.g. a `cache_control` field on the boundary
        message, or to create+attach a Qwen cache_id, etc.). The return type
        is the (possibly augmented) messages list — callers must use the
        return value, not the original input, to remain provider-agnostic.
        """
        return messages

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

    def generate_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        meta: dict[str, Any] | None = None,
    ) -> Iterator[StreamChunk]:
        """Default: no real streaming — run `generate`, emit the text once,
        then the final response. Keeps mock/tests correct and lets decorators
        wrap a uniform interface. Real providers override this."""
        resp = self.generate(messages, tools, temperature, max_tokens, meta)
        if resp.text:
            yield StreamChunk("text", delta=resp.text)
        yield StreamChunk("final", response=resp)

    def __repr__(self) -> str:  # pragma: no cover - cosmetic
        return f"<{self.__class__.__name__} {self.provider}:{self.model}>"
