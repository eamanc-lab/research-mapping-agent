"""Tool abstraction.

The prior in-house Java framework generated its function-calling schema via
reflection over annotated input classes (`ToolSchemaBuilder`). Pydantic does the same thing
far more elegantly: one model is the input contract, the JSON schema handed
to the model, *and* the validator for whatever the model sends back.

A "node" (Planner/Searcher/Extractor/…) is just a tool. The agent decides
which to call and in what order — there is no hardcoded pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from pydantic import BaseModel, ValidationError

from core.errors import ToolExecutionError, ToolValidationError

# A tool receives the shared RunContext (typed loosely to avoid an import
# cycle with agent_loop) plus its validated, typed arguments.
ToolFunc = Callable[[Any, BaseModel], dict[str, Any]]


@dataclass
class Tool:
    name: str
    description: str
    input_model: type[BaseModel]
    func: ToolFunc

    def openai_schema(self) -> dict[str, Any]:
        schema = self.input_model.model_json_schema()
        schema.pop("title", None)
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": schema,
            },
        }


def tool(name: str, description: str, input_model: type[BaseModel]) -> Callable[[ToolFunc], Tool]:
    def deco(fn: ToolFunc) -> Tool:
        return Tool(name=name, description=description, input_model=input_model, func=fn)

    return deco


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, *tools: Tool) -> "ToolRegistry":
        for t in tools:
            self._tools[t.name] = t
        return self

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def openai_schemas(self) -> list[dict[str, Any]]:
        return [t.openai_schema() for t in self._tools.values()]

    def dispatch(self, name: str, raw_args: dict[str, Any], ctx: Any) -> dict[str, Any]:
        """Validate args against the tool's schema, then execute.

        A `ToolValidationError` is *recoverable*: the loop feeds the message
        back so the model can repair its own call. A `ToolExecutionError`
        means the tool ran but failed (e.g. data source down)."""
        t = self._tools.get(name)
        if t is None:
            raise ToolExecutionError(f"unknown tool {name!r}")
        try:
            args = t.input_model.model_validate(raw_args or {})
        except ValidationError as e:
            raise ToolValidationError(
                f"arguments for tool '{name}' are invalid: {e.errors(include_url=False)}"
            ) from e
        try:
            return t.func(ctx, args)
        except (ToolValidationError, ToolExecutionError):
            raise
        except Exception as e:  # noqa: BLE001 - normalize to typed error
            raise ToolExecutionError(f"tool '{name}' raised: {type(e).__name__}: {e}") from e
