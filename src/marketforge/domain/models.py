from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

DataMode = Literal["live", "synthetic", "fallback"]
PriceSegment = Literal["low", "mid", "high"]
CandidateStatus = Literal["candidate", "confirmed"]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def require_aware(value: datetime | None) -> datetime | None:
    if value is None:
        return None
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("datetime must include a timezone")
    return value.astimezone(timezone.utc)


class MFModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BusinessProfile(MFModel):
    name: str = Field(min_length=1)
    product: str = Field(min_length=1)
    niche: str = Field(min_length=1)
    region: str = Field(default="Россия", min_length=1)
    channels: list[str] = Field(default_factory=list)
    price_segment: PriceSegment = "mid"
    goals: list[str] = Field(default_factory=list)
    unit_cost: float | None = Field(default=None, ge=0)
    current_price: float | None = Field(default=None, ge=0)


class Candidate(MFModel):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    url: str = Field(min_length=1)
    snippet: str = ""
    source_id: str = Field(min_length=1)
    observed_at: datetime
    relevance: float | None = Field(default=None, ge=0, le=1)
    reasons: list[str] = Field(default_factory=list)
    status: CandidateStatus = "candidate"
    confirmed_at: datetime | None = None

    @field_validator("observed_at")
    @classmethod
    def observed_at_must_be_aware(cls, value: datetime) -> datetime:
        if value is None:
            raise ValueError("observed_at must include a timezone")
        return require_aware(value) or value
    @field_validator("confirmed_at")
    @classmethod
    def confirmed_at_must_be_aware(cls, value: datetime | None) -> datetime | None:
        return require_aware(value)


class Evidence(MFModel):
    id: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    source_url: str | None = None
    observed_at: datetime
    entity_id: str = Field(min_length=1)
    payload: dict[str, Any]
    quality: str = "ok"

    _aware = field_validator("observed_at")(require_aware)


class Observation(MFModel):
    entity_id: str = Field(min_length=1)
    entity_name: str = Field(min_length=1)
    source_id: str = Field(min_length=1)
    source_url: str | None = None
    observed_at: datetime
    price: float | None = Field(default=None, ge=0)
    rating: float | None = Field(default=None, ge=0, le=5)
    review_count: int | None = Field(default=None, ge=0)
    snippet: str = ""
    evidence_id: str = Field(min_length=1)
    raw_payload: dict[str, Any] = Field(default_factory=dict)

    _aware = field_validator("observed_at")(require_aware)


class Snapshot(MFModel):
    id: str = Field(min_length=1)
    observed_at: datetime
    data_mode: DataMode
    observations: list[Observation]

    _aware = field_validator("observed_at")(require_aware)


class Change(MFModel):
    entity_id: str
    entity_name: str
    metric: str
    unit: str
    before: float | None
    after: float | None
    delta_pct: float | None
    evidence_refs: list[str] = Field(min_length=1)
    significance: Literal["low", "medium", "high"]


class BusinessImpact(MFModel):
    market_median_price: float | None
    current_price: float | None
    current_unit_margin: float | None
    suggested_scenarios: list[dict[str, float | str]]
    assumptions: list[str]
    evidence_refs: list[str] = Field(default_factory=list)


class AgentAnalysis(MFModel):
    id: str = Field(min_length=1)
    title: str
    question: str
    data_mode: DataMode
    facts: list[str]
    calculations: list[str]
    hypotheses: list[str]
    recommendation: str
    assumptions: list[str]
    unknowns: list[str]
    evidence_refs: list[str] = Field(min_length=1)
    provider: str = "rule-based"
    # "agent": an LLM agent planned the steps and wrote this; "rule_based": template text, not an agent.
    run_mode: Literal["agent", "rule_based"] = "rule_based"
    run_id: str | None = None
    significant_change: bool | None = None
    next_actions: list[str] = Field(default_factory=list)
    created_at: datetime

    _aware = field_validator("created_at")(require_aware)


class DiscoveryResult(MFModel):
    data_mode: DataMode
    query: str
    candidates: list[Candidate]
    evidence_refs: list[str]
    limitations: list[str] = Field(default_factory=list)


class ScanResult(MFModel):
    snapshot: Snapshot
    records_added: int
    limitations: list[str] = Field(default_factory=list)
