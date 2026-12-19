"""Shared data contracts. Owned by the primary agent - do not fork these."""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class WorkflowState(str, Enum):
    IDLE = "IDLE"
    UNDERSTANDING = "UNDERSTANDING"
    NEEDS_INFORMATION = "NEEDS_INFORMATION"
    PLANNING = "PLANNING"
    RESEARCHING = "RESEARCHING"
    ANALYZING = "ANALYZING"
    VERIFYING = "VERIFYING"
    WALLET_READY = "WALLET_READY"
    WAITING_FOR_APPROVAL = "WAITING_FOR_APPROVAL"
    PREPARING_CHECKOUT = "PREPARING_CHECKOUT"
    WAITING_FOR_USER = "WAITING_FOR_USER"
    CHECKOUT_READY = "CHECKOUT_READY"
    PAUSED = "PAUSED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class AgentStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING = "waiting"
    COMPLETED = "completed"
    FAILED = "failed"


class DataMode(str, Enum):
    LIVE = "live"
    RECORDED = "recorded"


class VerificationResult(str, Enum):
    VERIFIED = "VERIFIED"
    PARTIALLY_VERIFIED = "PARTIALLY_VERIFIED"
    PRICE_CHANGED = "PRICE_CHANGED"
    UNAVAILABLE = "UNAVAILABLE"
    REQUIRES_USER_INPUT = "REQUIRES_USER_INPUT"
    VERIFICATION_FAILED = "VERIFICATION_FAILED"


class Requirements(BaseModel):
    """Extracted from natural language. Missing fields drive the clarification UI."""
    city: str | None = None
    country: str | None = None
    check_in: str | None = None
    check_out: str | None = None
    nights: int | None = Field(default=None, ge=1)
    guests: int | None = Field(default=None, ge=1)
    rooms: int = Field(default=1, ge=1)
    budget_total: float | None = Field(default=None, gt=0, allow_inf_nan=False)
    currency: str = "INR"
    attractions: list[str] = Field(default_factory=list)
    # Hard constraints: only set when the user says must / only / required.
    breakfast_required: bool = False
    free_cancellation_required: bool = False
    min_rating: float | None = Field(default=None, ge=0, le=5)
    min_stars: int | None = Field(default=None, ge=1, le=5)
    near_airport: bool = False
    # Soft preferences: "prefer", "would like", "ideally". These bias the ranking,
    # they never eliminate a candidate. Conflating the two eliminates everything.
    breakfast_preferred: bool = False
    free_cancellation_preferred: bool = False
    near_transport: bool = False
    raw_request: str = ""

    def missing_mandatory(self) -> list[str]:
        gaps = []
        if not self.city:
            gaps.append("city")
        if not self.check_in:
            gaps.append("check_in")
        if not (self.check_out or self.nights):
            gaps.append("check_out")
        if not self.guests:
            gaps.append("guests")
        return gaps


class Charge(BaseModel):
    """A single line of money. `confidence` keeps estimates honest per spec section 3."""
    label: str
    amount: float
    confidence: Literal["confirmed", "conditional", "estimated", "unknown"]
    source: str = ""


class SiteRate(BaseModel):
    provider: str
    total: int = Field(gt=0)


class Hotel(BaseModel):
    id: str
    name: str
    provider: str
    source_url: str
    retrieved_at: datetime
    data_mode: DataMode = DataMode.LIVE
    comparison_only: bool = False
    comparison_url: str | None = None
    site_rates: list[SiteRate] = Field(default_factory=list)

    rating: float | None = None
    stars: int | None = Field(default=None, ge=1, le=5)
    review_count: int | None = None
    room_type: str | None = None
    image_url: str | None = None
    address: str | None = None
    lat: float | None = None
    lon: float | None = None
    amenities: list[str] = Field(default_factory=list)
    breakfast_included: bool | None = None
    free_cancellation: bool | None = None
    cancellation_policy: str | None = None

    base_price: float | None = None
    currency: str = "INR"
    charges: list[Charge] = Field(default_factory=list)

    # Derived by the deterministic finance engine - never by the LLM.
    booking_total: float | None = None
    transport_estimate: float | None = None
    effective_total: float | None = None
    daily_travel_minutes: float | None = None
    distance_km: dict[str, float] = Field(default_factory=dict)

    score: float | None = None
    score_breakdown: dict[str, float] = Field(default_factory=dict)
    missing_financials: list[str] = Field(default_factory=list)
    verification: VerificationResult | None = None


class OlostepCall(BaseModel):
    """Per-call telemetry surfaced in the Agent Tray data layer panel."""
    call_id: str
    endpoint: str
    method: str = "POST"
    target_url: str
    mode: Literal["llm_extract", "parser", "markdown", "html"]
    parser_id: str | None = None
    credits: int = 0
    latency_ms: int = 0
    http_status: int | None = None
    cached: bool = False
    ok: bool = False
    error: str | None = None
    rows_extracted: int = 0
    started_at: datetime


class AgentState(BaseModel):
    id: str
    name: str
    responsibility: str
    status: AgentStatus = AgentStatus.PENDING
    current_task: str = ""
    allowed_tools: list[str] = Field(default_factory=list)
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    retry_count: int = 0
    findings: list[str] = Field(default_factory=list)
    output: dict[str, Any] = Field(default_factory=dict)


class Checkpoint(BaseModel):
    id: str
    label: str
    status: Literal["pending", "active", "done", "failed"] = "pending"
    timestamp: datetime | None = None
    agent_id: str | None = None
    output: dict[str, Any] = Field(default_factory=dict)
    error: str | None = None
    next_action: str | None = None


class AppEvent(BaseModel):
    task_id: str
    agent_id: str
    agent_name: str
    event_type: str
    status: str
    message: str
    provider: str | None = None
    timestamp: datetime
    data: dict[str, Any] = Field(default_factory=dict)
