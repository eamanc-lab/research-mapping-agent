"""Structured-output plumbing: extract JSON from a possibly-noisy model
reply, validate it against a Pydantic model, and on failure feed the precise
validation error back for one self-repair round before giving up.

This is the concrete answer to the challenge's "结构化校验 + 失败恢复" — the
boundary that turns "the model probably returned the right JSON" into "the
rest of the program can rely on this object"."""

from __future__ import annotations

import json
import re
from typing import Any, TypeVar

from pydantic import BaseModel, ValidationError

from core.errors import LLMError
from core.llm.base import LLMClient

T = TypeVar("T", bound=BaseModel)

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S)


def extract_json(text: str) -> str:
    """Strip code fences / surrounding prose and return the first balanced
    JSON object or array (handles strings/escapes correctly)."""
    text = (text or "").strip()
    m = _FENCE.search(text)
    if m:
        text = m.group(1).strip()
    start = next((i for i, c in enumerate(text) if c in "{["), None)
    if start is None:
        return text
    depth = 0
    in_str = False
    esc = False
    for j in range(start, len(text)):
        c = text[j]
        if esc:
            esc = False
            continue
        if c == "\\" and in_str:
            esc = True
            continue
        if c == '"':
            in_str = not in_str
            continue
        if in_str:
            continue
        if c in "{[":
            depth += 1
        elif c in "}]":
            depth -= 1
            if depth == 0:
                return text[start : j + 1]
    return text[start:]


def parse_model(text: str, model: type[T]) -> T:
    return model.model_validate_json(extract_json(text))


def llm_json(
    client: LLMClient,
    system: str,
    payload: dict[str, Any],
    model: type[T],
    meta: dict[str, Any] | None = None,
    max_repair: int = 1,
) -> T:
    """Ask the model for JSON conforming to `model`. The input payload is
    handed over as `INPUT_JSON:` so a node never builds one giant prompt —
    instructions (system) and data (payload) stay separated."""
    user = "INPUT_JSON:\n" + json.dumps(payload, ensure_ascii=False)
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]
    last_err: Exception | None = None
    for attempt in range(max_repair + 1):
        # A common failure is the JSON being truncated at max_tokens; on a
        # repair pass give it materially more room so the fix isn't cut off too.
        resp = client.generate(
            messages, meta=meta,
            max_tokens=8192 if attempt > 0 else None,
        )
        try:
            return parse_model(resp.text, model)
        except (ValidationError, ValueError, json.JSONDecodeError) as e:
            last_err = e
            messages.append({"role": "assistant", "content": resp.text})
            messages.append(
                {
                    "role": "user",
                    "content": (
                        f"Your previous output failed schema validation:\n{e}\n"
                        "Return ONLY valid MINIFIED JSON matching the schema "
                        "(no whitespace/newlines, no prose, no markdown fences). "
                        "Keep every string field short."
                    ),
                }
            )
    raise LLMError(f"structured output failed validation after repair: {last_err}")
