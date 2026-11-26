"""Typed Pydantic data contracts matching /docs/schemas/*.json."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

StatusLiteral = Literal["SAFE", "AT RISK", "ACTION REQUIRED", "LOW CONFIDENCE"]
CauseLiteral = Literal[
    "compressor",
    "door",
    "delay",
    "mixed",
    "uncertain",
    "unknown",
    "healthy",
    "dropout",
]
SourceProvenance = Literal["starter_kit", "simulated"]
ControlCommandLiteral = Literal[
    "compressor",
    "door",
    "traffic",
    "dropout",
    "overlap",
    "unknown",
    "healthy",
    "reset",
]


class NormalizedTelemetryEvent(BaseModel):
    """Validated, unit-normalized telemetry event on topic telemetry.norm."""

    vehicle_id: str = Field(..., min_length=1)
    consignment_id: str = Field(..., min_length=1)
    event_time: datetime
    ingest_time: datetime
    lat: float = Field(..., ge=-90.0, le=90.0)
    lon: float = Field(..., ge=-180.0, le=180.0)
    speed_kmph: float = Field(..., ge=0.0)
    cargo_temp_c: float = Field(..., ge=-80.0, le=80.0)
    door_open: bool
    reefer_power_pct: float = Field(..., ge=0.0, le=100.0)
    route_id: str = Field(..., min_length=1)
    next_drop_id: str = Field(..., min_length=1)
    eta_min: float = Field(..., ge=0.0)
    valid: bool = True
    stop_off_route: bool = False
    source: dict[str, SourceProvenance] = Field(default_factory=dict)

    @field_validator("vehicle_id", "consignment_id", "route_id", "next_drop_id")
    @classmethod
    def strip_non_empty(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("identifier must not be blank")
        return cleaned


class ConsignmentMetadata(BaseModel):
    """Static consignment & delivery window contract."""

    consignment_id: str = Field(..., min_length=1)
    name: str = ""
    cargo_class: str = Field(..., min_length=1)
    value_inr: float = Field(..., ge=0.0)
    drop_id: str = Field(..., min_length=1)
    window_start_min: float = Field(..., ge=0.0)
    window_end_min: float = Field(..., ge=0.0)
    window_penalty_inr_per_min: float = Field(..., ge=0.0)

    @model_validator(mode="after")
    def validate_window(self) -> "ConsignmentMetadata":
        if self.window_end_min < self.window_start_min:
            raise ValueError("window_end_min must be >= window_start_min")
        return self


class ConsignmentDecision(BaseModel):
    """Per-consignment deterministic evaluation inside a DecisionEvent."""

    id: str
    name: str = ""
    cargo_class: str = ""
    drop_id: str = ""
    value_inr: float = Field(default=0.0, ge=0.0)
    status: StatusLiteral
    budget_pct: float = Field(..., ge=0.0, le=100.0)
    ttl_min: float | None = Field(default=None, ge=0.0)
    ttl_band_min: list[float] | None = None
    eta_min: float = Field(..., ge=0.0)
    p_arrival_after_loss: float = Field(..., ge=0.0, le=1.0)
    confidence: str

    @field_validator("ttl_band_min")
    @classmethod
    def check_band_len(cls, value: list[float] | None) -> list[float] | None:
        if value is not None and len(value) != 2:
            raise ValueError("ttl_band_min must have length 2")
        return value


class CauseSummary(BaseModel):
    """Cause attribution scores and triggering signals."""

    label: CauseLiteral
    scores: dict[str, float]
    signals: list[str]


class PlanCandidate(BaseModel):
    """Candidate route or intervention plan ranked by modeled objective."""

    name: str
    action: str = "REORDER"
    drops: list[str]
    modeled_objective_inr: float = Field(..., ge=0.0)
    current: bool = False
    recommended: bool = False


class Recommendation(BaseModel):
    """Single top-level operational recommendation."""

    action: str
    text: str
    shipment_id: str = ""
    reason: str = ""
    current_objective_inr: float = Field(..., ge=0.0)
    best_objective_inr: float = Field(..., ge=0.0)
    avoidable_loss_inr: float = Field(..., ge=0.0)


class DecisionEvent(BaseModel):
    """Deterministic decision published on topic decisions."""

    vehicle_id: str = Field(..., min_length=1)
    window_end: datetime
    scenario: str = "healthy"
    scenario_label: str = "Healthy route"
    generated_at: datetime
    mode: str = "normal"
    banner: str = ""
    params_version: str = Field(..., min_length=1)
    thresholds: dict[str, float] = Field(default_factory=dict)
    processing_ms: float = Field(..., ge=0.0)
    ingest_to_decision_ms: float = Field(default=0.0, ge=0.0)
    vehicle: dict[str, Any] = Field(default_factory=dict)
    consignments: list[ConsignmentDecision]
    cause: CauseSummary
    plans: list[PlanCandidate]
    recommendation: Recommendation
    timeline: list[dict[str, Any]] = Field(default_factory=list)
    evidence: dict[str, Any] = Field(default_factory=dict)
    fleet_join: dict[str, Any] | None = None
    explanation: dict[str, Any] | None = None


class SimControlCommand(BaseModel):
    """Fault injection command published by gateway POST /scenario to sim.control."""

    vehicle_id: str = Field(..., min_length=1)
    command: ControlCommandLiteral
    params: dict[str, Any] = Field(default_factory=dict)
    seed: int | None = None
    issued_at: datetime


class DeadLetterEvent(BaseModel):
    """Malformed telemetry event routed to telemetry.dlq."""

    vehicle_id: str = "UNKNOWN"
    reason: str
    raw_payload: dict[str, Any]
    rejected_at: datetime


class ExplanationEvent(BaseModel):
    """Optional async plain-English explanation published to topic explanations."""

    vehicle_id: str
    window_end: datetime
    text: str
    label: str = "Explanation, not decision."
    source: str = "template"
    generated_at: datetime

