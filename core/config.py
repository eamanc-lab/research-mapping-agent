"""Config + .env loading. No provider/model detail is hardcoded anywhere in
code — change `config.yaml` or implement a new core.llm.base.LLMClient and
register it in core.llm.factory to add a provider (e.g. 豆包)."""

from __future__ import annotations

import os
from pathlib import Path

import yaml
from pydantic import BaseModel, field_validator

from core.schema import DIMENSIONS  # safe: schema imports nothing from config

ROOT = Path(__file__).resolve().parent.parent


# Secrets convention (open-source safe):
#   precedence = real process env var  >  .env file  >  unset(→mock)
# A real environment variable is NEVER overridden by .env. The .env file is
# an optional local convenience only; it is gitignored and never committed —
# the repo ships only .env.example. So the recommended, zero-leak workflow is
# `export DASHSCOPE_API_KEY=...` (shell / profile / CI secret), no file needed.
_DOTENV_LOADED: set[str] = set()


def load_env(path: str | Path | None = None) -> None:
    """Optional local .env loader (no extra dependency). Fills ONLY names that
    are not already set in the environment — a real env var always wins."""
    p = Path(path) if path else ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        k, v = k.strip(), v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v
            _DOTENV_LOADED.add(k)


def key_source(name: str) -> str:
    """Where a secret resolved from — for an honest, value-free startup line.
    'environment' (real env var) | 'dotenv' (.env fallback) | 'missing'."""
    if not os.environ.get(name):
        return "missing"
    return "dotenv" if name in _DOTENV_LOADED else "environment"


class LLMSpec(BaseModel):
    provider: str
    model: str
    temperature: float = 0.2
    max_tokens: int = 2048


class Config(BaseModel):
    main: LLMSpec
    reviewer: LLMSpec
    fallback: list[LLMSpec]
    max_rounds: int = 8
    follow_up_max_rounds: int = 6
    max_run_tokens: int = 200_000  # hard per-run token budget (cost control)
    tool_result_max_chars: int = 8000
    dead_loop_threshold: int = 2
    retry_max_attempts: int = 3
    retry_base_delay: float = 1.0
    search_top_k: int = 6
    search_cache_ttl_hours: int = 24
    search_providers: list[str] = ["ddgs", "wikipedia", "github"]
    search_max_extract: int = 24
    search_max_total: int = 80
    search_extract_batch: int = 6
    # Empty list = no whitelist (original DDGS open-web behavior); otherwise
    # ddgs queries are auto-rewritten with `site:` disjunction to bias results
    # toward developer-authored / high-signal surfaces (`DdgsProvider._rewrite`).
    ddgs_site_whitelist: list[str] = []
    github_token_env: str = "GITHUB_TOKEN"
    # History-compaction thresholds (used by AgentLoop._maybe_compact). Real
    # config-driven values now flow in instead of the hard-coded getattr
    # defaults that an earlier draft of the compaction code carried.
    compact_at_prompt_tokens: int = 60_000
    compact_at_message_count: int = 30
    scoring_weights: dict[str, float]
    trace_db_path: str = "runs/trace.db"

    @field_validator("scoring_weights")
    @classmethod
    def _weights_valid(cls, v: dict[str, float]) -> dict[str, float]:
        # the key set must be EXACTLY the rubric dimensions — a missing or
        # extra key would silently skew the deterministic weighted aggregation
        if set(v) != set(DIMENSIONS):
            missing = sorted(set(DIMENSIONS) - set(v))
            extra = sorted(set(v) - set(DIMENSIONS))
            raise ValueError(
                f"scoring_weights keys must equal DIMENSIONS {DIMENSIONS}; "
                f"missing={missing} extra={extra}")
        total = sum(v.values())
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"scoring weights must sum to 1.0, got {total}")
        return v

    @property
    def trace_db_abspath(self) -> str:
        p = Path(self.trace_db_path)
        return str(p if p.is_absolute() else ROOT / p)


def load_config(path: str | Path | None = None) -> Config:
    load_env()
    p = Path(path) if path else ROOT / "config.yaml"
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    return Config(
        main=LLMSpec(**raw["llm"]["main"]),
        reviewer=LLMSpec(**raw["llm"]["reviewer"]),
        fallback=[LLMSpec(**x) for x in raw["llm"]["fallback"]],
        max_rounds=raw["agent"]["max_rounds"],
        follow_up_max_rounds=raw["agent"].get("follow_up_max_rounds", 6),
        max_run_tokens=raw["agent"].get("max_run_tokens", 200_000),
        tool_result_max_chars=raw["agent"]["tool_result_max_chars"],
        dead_loop_threshold=raw["agent"]["dead_loop_threshold"],
        retry_max_attempts=raw["retry"]["max_attempts"],
        retry_base_delay=raw["retry"]["base_delay"],
        search_top_k=raw["search"]["default_top_k"],
        search_cache_ttl_hours=raw["search"]["cache_ttl_hours"],
        search_providers=raw["search"]["providers"],
        search_max_extract=raw["search"].get("max_sources_per_extract", 24),
        search_max_total=raw["search"].get("max_total_sources", 80),
        search_extract_batch=raw["search"].get("extract_batch_size", 6),
        ddgs_site_whitelist=raw["search"].get("ddgs_site_whitelist", []),
        github_token_env=raw["github"]["token_env"],
        compact_at_prompt_tokens=raw["agent"].get("compact_at_prompt_tokens", 60_000),
        compact_at_message_count=raw["agent"].get("compact_at_message_count", 30),
        scoring_weights=raw["scoring"]["weights"],
        trace_db_path=raw["trace"]["db_path"],
    )
