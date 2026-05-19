"""Single source of truth for every structured payload.

Why this file matters (challenge bonus "结构化校验 / Zod·Pydantic"):
an LLM is a text generator, so any JSON it emits may be malformed, miss a
field, use the wrong type, or invent fields. Every tool I/O and every final
artifact is declared here as a Pydantic model; we `model_validate` whatever
the model produces. On failure we get a precise error that the agent loop
feeds back for one self-repair attempt before falling back. The same models
also auto-generate the OpenAI function-calling JSON schema (see core/tool.py),
so one declaration both constrains generation and validates receipt.
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

# --------------------------------------------------------------------------- #
# LLM layer (provider-neutral; OpenAI Chat Completions is the wire contract)   #
# --------------------------------------------------------------------------- #


class Usage(BaseModel):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0
    cached_tokens: int = 0  # prefix/KV cache hit (cost control observability)


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)


class LLMResponse(BaseModel):
    text: str = ""
    tool_calls: list[ToolCall] = Field(default_factory=list)
    finish_reason: str = "stop"
    usage: Usage = Field(default_factory=Usage)
    provider: str = ""
    model: str = ""


# --------------------------------------------------------------------------- #
# Domain models                                                                #
# --------------------------------------------------------------------------- #

SourceType = Literal["ddgs", "wikipedia", "github", "mock"]


class SourceDoc(BaseModel):
    """One retrieved document. `id` is a short stable handle (S1, S2, …)
    assigned by the searcher; every claim must cite one of these ids."""

    id: str
    url: str
    title: str = ""
    snippet: str = ""
    source_type: SourceType
    raw_text: str = ""
    fetched_at: str = ""


class EvidenceSpan(BaseModel):
    """A verbatim quote that grounds a claim, tied to a SourceDoc.id."""

    source_id: str
    quote: str
    url: str = ""


class Work(BaseModel):
    name: str
    url: str = ""
    description: str = ""


class CandidateRecord(BaseModel):
    """A person extracted from sources. Anything not supported by evidence
    must be left empty / null — never guessed (evidence-bound extraction)."""

    id: str  # normalized: e.g. "gh:torvalds" or a name slug
    name: str
    handle: str = ""
    tech_directions: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    representative_works: list[Work] = Field(default_factory=list)
    public_links: list[str] = Field(default_factory=list)
    evidence: list[EvidenceSpan] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    confidence: Literal["high", "medium", "low"] = "low"
    confidence_reason: str = ""


DIMENSIONS: list[str] = [
    "direction_match",
    "engineering_depth",
    "risk_management",
    "work_habits",
    "influence_evidence",
]


class DimensionScore(BaseModel):
    dimension: str
    score: float = Field(ge=0, le=100)
    reason: str
    evidence_ids: list[str] = Field(default_factory=list)

    @field_validator("dimension")
    @classmethod
    def _known_dimension(cls, v: str) -> str:
        if v not in DIMENSIONS:
            raise ValueError(f"unknown dimension {v!r}; expected one of {DIMENSIONS}")
        return v


class RankedCandidate(BaseModel):
    candidate: CandidateRecord
    dimension_scores: list[DimensionScore] = Field(default_factory=list)
    weighted_total: float = 0.0
    rank: int = 0
    recommendation_reason: str = ""


class ReviewVerdict(BaseModel):
    candidate_id: str
    verdict: Literal["pass", "hallucination", "insufficient_evidence", "over_match"]
    offending_claim: str = ""
    reason: str = ""
    needs_research: bool = False
    suggested_query: str = ""


class PlannerOutput(BaseModel):
    search_keywords: list[str] = Field(min_length=1)
    filters: list[str] = Field(default_factory=list)
    scoring_priorities: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    target_count: int = 5


class FinalReport(BaseModel):
    query: str
    summary: str
    ranked_candidates: list[RankedCandidate]
    methodology: str = ""
    risks: list[str] = Field(default_factory=list)
    sources: list[SourceDoc] = Field(default_factory=list)
