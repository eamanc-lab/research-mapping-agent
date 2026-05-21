"""Build LLM clients from config. Provider is chosen by name only — adding
豆包/DeepSeek/etc. is "register one more builder", nothing else changes.

A missing API key never breaks the demo: the provider silently degrades to
the deterministic mock and the bundle records `mock_mode=True` so the UI/CLI
can say so honestly."""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable

from core.config import Config, LLMSpec
from core.errors import LLMError
from core.llm.base import LLMClient
from core.llm.decorators import FallbackDecorator, LoggingDecorator, RetryDecorator
from core.llm.mock import MockLLMClient
from core.llm.openai_compatible import GEMINI_BASE_URL, QWEN_BASE_URL, OpenAICompatibleClient
from core.trace import TraceStore


def _build_qwen(spec: LLMSpec) -> LLMClient:
    return OpenAICompatibleClient(
        "qwen", spec.model, os.environ.get("DASHSCOPE_API_KEY"),
        base_url=QWEN_BASE_URL, temperature=spec.temperature, max_tokens=spec.max_tokens,
    )


def _build_openai(spec: LLMSpec) -> LLMClient:
    return OpenAICompatibleClient(
        "openai", spec.model, os.environ.get("OPENAI_API_KEY"),
        base_url=os.environ.get("OPENAI_BASE_URL"),
        temperature=spec.temperature, max_tokens=spec.max_tokens,
    )


def _build_gemini(spec: LLMSpec) -> LLMClient:
    # Gemini's OpenAI-compatible endpoint accepts the same wire protocol. We
    # reuse OpenAICompatibleClient unchanged — provider is "gemini" only for
    # trace/log clarity (so a Reviewer call is obviously cross-model).
    return OpenAICompatibleClient(
        "gemini", spec.model, os.environ.get("GEMINI_API_KEY"),
        base_url=GEMINI_BASE_URL,
        temperature=spec.temperature, max_tokens=spec.max_tokens,
    )


_BUILDERS: dict[str, Callable[[LLMSpec], LLMClient]] = {
    "qwen": _build_qwen,
    "openai": _build_openai,
    "gemini": _build_gemini,
    "mock": lambda spec: MockLLMClient(),
}


def build_raw(spec: LLMSpec) -> tuple[LLMClient, bool]:
    """Returns (client, is_mock). Falls back to mock if the key is absent."""
    builder = _BUILDERS.get(spec.provider)
    if builder is None:
        raise LLMError(f"unknown provider {spec.provider!r}; known: {list(_BUILDERS)}")
    if spec.provider == "mock":
        return MockLLMClient(), True
    try:
        return builder(spec), False
    except LLMError:
        return MockLLMClient(), True


def build_mock_bundle(cfg: Config, tracer: TraceStore) -> "LLMBundle":
    """Fully-decorated all-mock bundle for hermetic tests/eval. Uses the SAME
    decorator sandwich as production so the logging/trace path is exercised
    (and `llm_call_log` is populated) without any network or key."""
    mk = lambda: _decorate(MockLLMClient(), cfg, tracer)  # noqa: E731
    return LLMBundle(
        main=FallbackDecorator(mk(), [mk()]),
        reviewer=mk(),
        mock_mode=True,
        reviewer_mock=True,
    )


@dataclass
class LLMBundle:
    main: LLMClient          # decorated: Fallback(Logging(Retry(...)), [...])
    reviewer: LLMClient      # decorated; a *different* provider on purpose
    mock_mode: bool          # the MAIN loop has no real LLM (fully offline)
    reviewer_mock: bool = False  # reviewer degraded -> no cross-model check


def _decorate(raw: LLMClient, cfg: Config, tracer: TraceStore) -> LLMClient:
    return LoggingDecorator(
        RetryDecorator(raw, cfg.retry_max_attempts, cfg.retry_base_delay), tracer
    )


def build_bundle(cfg: Config, tracer: TraceStore) -> LLMBundle:
    main_raw, m1 = build_raw(cfg.main)

    fb_clients: list[LLMClient] = []
    fb_has_real = False
    for spec in cfg.fallback:
        raw, mm = build_raw(spec)
        if not mm:
            fb_has_real = True
        fb_clients.append(_decorate(raw, cfg, tracer))
    main = FallbackDecorator(_decorate(main_raw, cfg, tracer), fb_clients)

    rev_raw, m2 = build_raw(cfg.reviewer)
    reviewer = _decorate(rev_raw, cfg, tracer)

    # mock_mode reflects the MAIN loop only. The reviewer degrading (e.g. no
    # OpenAI key) must NOT force the whole system offline — it only disables
    # cross-model verification. Search providers key off mock_mode, so real
    # web search keeps working whenever the main model is real.
    return LLMBundle(
        main=main,
        reviewer=reviewer,
        mock_mode=(m1 and not fb_has_real),
        reviewer_mock=m2,
    )
