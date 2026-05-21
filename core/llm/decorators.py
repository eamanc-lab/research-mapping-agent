"""A prior in-house framework's "decorator sandwich", ported.

Assembly (see factory): Fallback( Logging( Retry( raw ) ), [fallback clients] )

  * Retry    — exponential backoff within one provider (transient failures)
  * Logging  — writes one llm_call_log row + a trace event per attempt; the
               single highest-ROI pattern from that framework. Never throws.
  * Fallback — on a hard provider failure, walk an ordered chain (e.g.
               qwen-plus → qwen-turbo → mock) so a demo never dies on a 500.

Each decorator *is* an LLMClient, so they compose transparently.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any, Iterator

from core.errors import LLMError
from core.llm.base import LLMClient, StreamChunk
from core.schema import LLMResponse

if TYPE_CHECKING:
    from core.trace import TraceStore


def _retryable(err: Exception) -> bool:
    """Only transient failures are worth retrying. Deterministic client
    errors (400 invalid/oversize, 401/403 auth, content moderation) return
    the SAME result on identical input — retrying just burns quota/latency
    and delays the fallback. 429 is *usually* transient rate-limiting → retry,
    but 429 carrying `insufficient_quota` / `invalid_api_key` is a permanent
    account state (the OpenAI quota-empty case we hit live) → fail-fast so the
    fallback chain triggers immediately instead of after three useless waits.
    Timeouts / 5xx remain transient → retry.

    Only ever called for LLMError (RetryDecorator catches just that); other
    exception types bypass RetryDecorator entirely and are never retried."""
    m = str(err)
    # permanent-state 429s — same input will fail the same way forever
    for permanent_429 in ("insufficient_quota", "invalid_api_key",
                          "billing_hard_limit_reached", "account_deactivated"):
        if permanent_429 in m:
            return False
    if "Error code: 429" in m or "timeout" in m.lower():
        return True
    for nonretry in ("data_inspection_failed", "Error code: 400",
                     "Error code: 401", "Error code: 403", "Error code: 404",
                     "Error code: 422"):
        if nonretry in m:
            return False
    return True


class RetryDecorator(LLMClient):
    def __init__(self, inner: LLMClient, max_attempts: int = 3, base_delay: float = 1.0) -> None:
        self._inner = inner
        self._max_attempts = max_attempts
        self._base_delay = base_delay
        self.provider = inner.provider
        self.model = inner.model
        self.supports_explicit_cache = inner.supports_explicit_cache

    def hint_cacheable_prefix(self, messages, prefix_count):
        return self._inner.hint_cacheable_prefix(messages, prefix_count)

    def generate(self, messages, tools=None, temperature=None, max_tokens=None, meta=None) -> LLMResponse:
        last: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            try:
                return self._inner.generate(messages, tools, temperature, max_tokens, meta)
            except LLMError as e:
                last = e
                if not _retryable(e) or attempt == self._max_attempts:
                    break
                time.sleep(self._base_delay * (2 ** (attempt - 1)))
        raise LLMError(f"attempts exhausted ({self.provider}:{self.model}): {last}")

    def generate_stream(self, messages, tools=None, temperature=None,
                        max_tokens=None, meta=None) -> Iterator[StreamChunk]:
        """Retry only *before the first chunk* — once a token has been shown
        to the user it cannot be un-shown, so a mid-stream break propagates
        (a truncated answer + safety net beats a silent duplicate)."""
        last: Exception | None = None
        for attempt in range(1, self._max_attempts + 1):
            gen = self._inner.generate_stream(messages, tools, temperature, max_tokens, meta)
            try:
                first = next(gen)
            except StopIteration:
                return
            except LLMError as e:
                last = e
                if not _retryable(e) or attempt == self._max_attempts:
                    break
                time.sleep(self._base_delay * (2 ** (attempt - 1)))
                continue
            yield first
            for chunk in gen:  # post-first failure propagates (no restart)
                yield chunk
            return
        raise LLMError(f"attempts exhausted ({self.provider}:{self.model}): {last}")


class LoggingDecorator(LLMClient):
    """Persists every call for the observability/replay/debug requirement.
    Logging failures must never break the agent, so the store write is
    defensive."""

    def __init__(self, inner: LLMClient, tracer: "TraceStore") -> None:
        self._inner = inner
        self._tracer = tracer
        self.provider = inner.provider
        self.model = inner.model
        self.supports_explicit_cache = inner.supports_explicit_cache

    def hint_cacheable_prefix(self, messages, prefix_count):
        return self._inner.hint_cacheable_prefix(messages, prefix_count)

    def generate(self, messages, tools=None, temperature=None, max_tokens=None, meta=None) -> LLMResponse:
        meta = meta or {}
        t0 = time.time()
        error: str | None = None
        resp: LLMResponse | None = None
        try:
            resp = self._inner.generate(messages, tools, temperature, max_tokens, meta)
            return resp
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            raise
        finally:
            latency_ms = int((time.time() - t0) * 1000)
            try:
                self._tracer.log_llm_call(
                    session_id=meta.get("session_id", ""),
                    round_no=meta.get("round", 0),
                    node=meta.get("node", ""),
                    provider=self.provider,
                    model=self.model,
                    request={"messages": messages, "tools": tools,
                             "temperature": temperature, "max_tokens": max_tokens},
                    response=resp.model_dump() if resp else None,
                    finish_reason=resp.finish_reason if resp else "error",
                    usage=resp.usage.model_dump() if resp else {},
                    latency_ms=latency_ms,
                    error=error,
                    source=meta.get("source", "agent_chat"),
                )
            except Exception:
                pass  # observability must never crash the run

    def generate_stream(self, messages, tools=None, temperature=None,
                        max_tokens=None, meta=None) -> Iterator[StreamChunk]:
        """Streamed or not, exactly one llm_call_log row is written with the
        *assembled* response — so replay/observability are identical to the
        sync path and the trace-detail/replay console needs no special case."""
        meta = meta or {}
        t0 = time.time()
        error: str | None = None
        final_resp: LLMResponse | None = None
        text_acc: list[str] = []
        try:
            for chunk in self._inner.generate_stream(
                messages, tools, temperature, max_tokens, meta
            ):
                if chunk.kind == "text":
                    text_acc.append(chunk.delta)
                elif chunk.kind == "final":
                    final_resp = chunk.response
                yield chunk
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
            raise
        finally:
            latency_ms = int((time.time() - t0) * 1000)
            try:
                if final_resp is not None:
                    response = final_resp.model_dump()
                    finish = final_resp.finish_reason
                    usage = final_resp.usage.model_dump()
                elif text_acc:  # stream broke before the final chunk
                    response = {"text": "".join(text_acc), "partial": True}
                    finish = "error"
                    usage = {}
                else:
                    response = None
                    finish = "error"
                    usage = {}
                self._tracer.log_llm_call(
                    session_id=meta.get("session_id", ""),
                    round_no=meta.get("round", 0),
                    node=meta.get("node", ""),
                    provider=self.provider,
                    model=self.model,
                    request={"messages": messages, "tools": tools,
                             "temperature": temperature, "max_tokens": max_tokens,
                             "stream": True},
                    response=response,
                    finish_reason=finish,
                    usage=usage,
                    latency_ms=latency_ms,
                    error=error,
                    source=meta.get("source", "agent_chat"),
                )
            except Exception:
                pass  # observability must never crash the run


class FallbackDecorator(LLMClient):
    def __init__(self, primary: LLMClient, fallbacks: list[LLMClient]) -> None:
        self._chain = [primary, *fallbacks]
        self.provider = primary.provider
        self.model = primary.model
        self.supports_explicit_cache = primary.supports_explicit_cache

    def hint_cacheable_prefix(self, messages, prefix_count):
        # Use the primary's hinting; fallbacks may be different providers but
        # the primary's annotations are typically harmless to a fallback client
        return self._chain[0].hint_cacheable_prefix(messages, prefix_count)

    def generate(self, messages, tools=None, temperature=None, max_tokens=None, meta=None) -> LLMResponse:
        last: Exception | None = None
        for i, client in enumerate(self._chain):
            try:
                return client.generate(messages, tools, temperature, max_tokens, meta)
            except LLMError as e:
                last = e
                continue  # hard provider failure -> next link in the chain
        raise LLMError(f"all {len(self._chain)} providers failed: {last}")

    def generate_stream(self, messages, tools=None, temperature=None,
                        max_tokens=None, meta=None) -> Iterator[StreamChunk]:
        """Fall back only if a provider dies *before its first chunk*. After
        the first token the chain is committed — switching providers mid-
        visible-stream would garble the bubble."""
        last: Exception | None = None
        for client in self._chain:
            gen = client.generate_stream(messages, tools, temperature, max_tokens, meta)
            try:
                first = next(gen)
            except StopIteration:
                return
            except LLMError as e:
                last = e
                continue  # hard failure before any token -> next provider
            yield first
            for chunk in gen:  # committed: post-first failure propagates
                yield chunk
            return
        raise LLMError(f"all {len(self._chain)} providers failed: {last}")
