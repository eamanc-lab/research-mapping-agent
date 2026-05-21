"""One implementation covers OpenAI *and* 通义千问 — DashScope exposes an
OpenAI-compatible endpoint, so the only difference is base_url + api key env.
This is exactly the prior in-house `BaiLianAIGCServiceImpl` insight (talk to
DashScope through `/compatible-mode/v1`), expressed in ~40 lines of Python."""

from __future__ import annotations

import json
import os
from typing import Any

from typing import Iterator

from openai import OpenAI

from core.errors import LLMError
from core.llm.base import LLMClient, StreamChunk
from core.schema import LLMResponse, ToolCall, Usage

# China endpoint by default; override with DASHSCOPE_BASE_URL for intl/HK/US.
QWEN_BASE_URL = os.environ.get(
    "DASHSCOPE_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"
)

# Google Gemini exposes an OpenAI-compatible endpoint; same wire protocol →
# the only thing that changes is base_url + api key env. Used by the Reviewer
# (cross-model verification — a model must not grade its own hallucinations).
GEMINI_BASE_URL = os.environ.get(
    "GEMINI_BASE_URL", "https://generativelanguage.googleapis.com/v1beta/openai/"
)


def _cached_tokens(usage: Any) -> int:
    """OpenAI & Qwen both expose prompt_tokens_details.cached_tokens on a
    prefix-cache hit; surfacing it makes cache savings observable."""
    try:
        details = getattr(usage, "prompt_tokens_details", None)
        if details is None and isinstance(usage, dict):
            details = usage.get("prompt_tokens_details")
        if details is None:
            return 0
        return int(getattr(details, "cached_tokens", None) or details.get("cached_tokens", 0))
    except Exception:
        return 0


class OpenAICompatibleClient(LLMClient):
    def __init__(
        self,
        provider: str,
        model: str,
        api_key: str | None,
        base_url: str | None = None,
        temperature: float = 0.2,
        max_tokens: int = 2048,
    ) -> None:
        if not api_key:
            raise LLMError(f"{provider}: missing API key (set the env var)")
        self.provider = provider
        self.model = model
        self._temperature = temperature
        self._max_tokens = max_tokens
        self._client = OpenAI(api_key=api_key, base_url=base_url, timeout=60.0)

    def generate(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        meta: dict[str, Any] | None = None,
    ) -> LLMResponse:
        kwargs: dict[str, Any] = dict(
            model=self.model,
            messages=messages,
            temperature=self._temperature if temperature is None else temperature,
            max_tokens=self._max_tokens if max_tokens is None else max_tokens,
        )
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        try:
            resp = self._client.chat.completions.create(**kwargs)
        except Exception as e:  # network/auth/server/rate-limit
            raise LLMError(f"{self.provider}:{self.model} call failed: {e}") from e

        choice = resp.choices[0]
        msg = choice.message
        tool_calls: list[ToolCall] = []
        for tc in msg.tool_calls or []:
            raw_args = tc.function.arguments or "{}"
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                # Keep the raw string; ToolRegistry will surface a structured
                # validation error and the loop will ask the model to repair.
                args = {"__unparsed_arguments__": raw_args}
            tool_calls.append(ToolCall(id=tc.id, name=tc.function.name, arguments=args))

        u = resp.usage
        usage = Usage(
            prompt_tokens=getattr(u, "prompt_tokens", 0) or 0,
            completion_tokens=getattr(u, "completion_tokens", 0) or 0,
            total_tokens=getattr(u, "total_tokens", 0) or 0,
            cached_tokens=_cached_tokens(u),
        )
        return LLMResponse(
            text=msg.content or "",
            tool_calls=tool_calls,
            finish_reason=choice.finish_reason or "stop",
            usage=usage,
            provider=self.provider,
            model=self.model,
        )

    def generate_stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
        meta: dict[str, Any] | None = None,
    ) -> Iterator[StreamChunk]:
        """Real provider streaming. Content deltas are yielded as they land;
        tool-call fragments are accumulated by index (OpenAI/DashScope both
        chunk `function.arguments` as a string). `stream_options.include_usage`
        asks for a final usage chunk so token accounting still works. The
        assembled LLMResponse is byte-for-byte what `generate` would return,
        so the agent loop's tool-call/dead-loop logic is unchanged."""
        kwargs: dict[str, Any] = dict(
            model=self.model,
            messages=messages,
            temperature=self._temperature if temperature is None else temperature,
            max_tokens=self._max_tokens if max_tokens is None else max_tokens,
            stream=True,
            stream_options={"include_usage": True},
        )
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        try:
            stream = self._client.chat.completions.create(**kwargs)
        except Exception as e:  # network/auth/server/rate-limit (pre-first-token)
            raise LLMError(f"{self.provider}:{self.model} stream failed: {e}") from e

        text_parts: list[str] = []
        tc_acc: dict[int, dict[str, Any]] = {}
        finish_reason = "stop"
        usage_obj: Any = None
        try:
            for chunk in stream:
                if getattr(chunk, "usage", None):
                    usage_obj = chunk.usage
                if not chunk.choices:
                    continue
                ch = chunk.choices[0]
                delta = ch.delta
                content = getattr(delta, "content", None)
                if content:
                    text_parts.append(content)
                    yield StreamChunk("text", delta=content)
                for tcd in getattr(delta, "tool_calls", None) or []:
                    idx = getattr(tcd, "index", 0) or 0
                    slot = tc_acc.setdefault(idx, {"id": None, "name": None, "args": ""})
                    if getattr(tcd, "id", None):
                        slot["id"] = tcd.id
                    fn = getattr(tcd, "function", None)
                    if fn is not None:
                        if getattr(fn, "name", None):
                            slot["name"] = fn.name
                        if getattr(fn, "arguments", None):
                            slot["args"] += fn.arguments
                if ch.finish_reason:
                    finish_reason = ch.finish_reason
        except Exception as e:  # mid-stream failure (may be after first token)
            raise LLMError(f"{self.provider}:{self.model} stream broke: {e}") from e

        tool_calls: list[ToolCall] = []
        for idx in sorted(tc_acc):
            slot = tc_acc[idx]
            raw_args = slot["args"] or "{}"
            try:
                args = json.loads(raw_args)
            except json.JSONDecodeError:
                args = {"__unparsed_arguments__": raw_args}
            tool_calls.append(
                ToolCall(id=slot["id"] or f"call_{idx}", name=slot["name"] or "", arguments=args)
            )

        if usage_obj is not None:
            usage = Usage(
                prompt_tokens=getattr(usage_obj, "prompt_tokens", 0) or 0,
                completion_tokens=getattr(usage_obj, "completion_tokens", 0) or 0,
                total_tokens=getattr(usage_obj, "total_tokens", 0) or 0,
                cached_tokens=_cached_tokens(usage_obj),
            )
        else:
            usage = Usage(prompt_tokens=0, completion_tokens=0,
                          total_tokens=0, cached_tokens=0)

        yield StreamChunk("final", response=LLMResponse(
            text="".join(text_parts),
            tool_calls=tool_calls,
            finish_reason=finish_reason or "stop",
            usage=usage,
            provider=self.provider,
            model=self.model,
        ))
