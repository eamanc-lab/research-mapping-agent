"""Typed exceptions. Catching by type lets the loop/decorators decide whether
to retry, fall back, or feed the error back to the model for self-repair."""


class RMAError(Exception):
    """Base class for all framework errors."""


class LLMError(RMAError):
    """An LLM provider call failed (network, auth, server, bad response)."""


class ToolValidationError(RMAError):
    """The model called a tool with arguments that fail schema validation.

    This is recoverable: the loop feeds the validation message back so the
    model can repair its own call on the next round.
    """


class ToolExecutionError(RMAError):
    """A tool raised while executing (e.g. a data source was unreachable)."""


class SearchError(RMAError):
    """A search provider failed; the searcher falls back to another provider."""
