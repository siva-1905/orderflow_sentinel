from datetime import datetime
from typing import List, Literal, Optional
from typing import Any, Dict
from pydantic import BaseModel, Field, field_validator

from contracts.enums import RecoveryAction, RecoveryResult
from contracts.enums import (
    FailureCategory,
    FailureType,
    IncidentStatus,
    RiskLevel,
    Service,
)

class EventErrorDetail(BaseModel):
    """Which request field failed and why (optional on events)."""

    field: str = Field(..., min_length=1, examples=["street_address"])
    rule: Optional[str] = Field(None, examples=["non-empty string"])
    message: Optional[str] = None

class OrderEvent(BaseModel):
    event_id: str = Field(..., min_length=1, examples=["EVT-0001"])
    order_id: str = Field(..., pattern=r"^ORD-\d+$", examples=["ORD-1025"])
    service: Service
    status_code: Optional[int] = Field(None, ge=100, le=599)
    latency_ms: int = Field(..., ge=0)
    retry_count: int = Field(0, ge=0)
    idempotency_key: Optional[str] = None
    error_message: Optional[str] = None
    timestamp: datetime
    payload: Optional[Dict[str, Any]] = None
    error_detail: Optional[EventErrorDetail] = None

    @field_validator("timestamp")
    @classmethod
    def timestamp_must_have_timezone(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must include a timezone, use UTC")
        return value


class IncidentCreate(BaseModel):
    """What the detector sends when it finds a failure."""

    order_id: str = Field(..., pattern=r"^ORD-\d+$")
    category: FailureCategory
    failure_type: FailureType
    failing_service: Service
    evidence: List[str] = Field(default_factory=list)


class Incident(IncidentCreate):
    """The full incident record the backend stores and returns."""

    incident_id: str
    status: IncidentStatus = IncidentStatus.DETECTED
    root_cause: Optional[str] = None
    confidence: Optional[float] = Field(None, ge=0, le=1)
    risk_level: Optional[RiskLevel] = None
    recommended_action: Optional[str] = None
    version: int = 1
    created_at: datetime
    updated_at: datetime

class FailingParameter(BaseModel):
    """The request field that caused a failure, as named by the diagnosis."""

    name: str = Field(..., min_length=1)
    observed: Any = None
    rule: Optional[str] = None
    message: Optional[str] = None


class DiagnosisIn(BaseModel):
    """What the root-cause module sends after analysing an incident."""

    root_cause: str = Field(..., min_length=1)
    confidence: float = Field(..., ge=0, le=1)
    evidence: List[str] = Field(default_factory=list)
    risk_level: RiskLevel
    recommended_action: str = Field(..., min_length=1)
    failing_parameter: Optional[FailingParameter] = None


class FieldChange(BaseModel):
    before: Any = None
    after: Any = None


class FieldFix(BaseModel):
    """A correction made to request fields, with the before and after values."""

    action: str = Field(..., min_length=1)
    changed: Dict[str, FieldChange] = Field(default_factory=dict)

class RecoveryIn(BaseModel):
    """What the resolution engine sends after each recovery attempt."""

    action_type: RecoveryAction
    attempt_number: int = Field(..., ge=1)
    automatic: bool
    result: RecoveryResult
    verified: bool = False
    idempotency_key: Optional[str] = None
    notes: Optional[str] = None
    field_fix: Optional[FieldFix] = None


class ApprovalIn(BaseModel):
    """What the dashboard sends when an operator decides."""

    decision: Literal["approve", "reject"]
    operator: str = Field(..., min_length=1)
    notes: Optional[str] = None


class OrderTimeline(BaseModel):
    """One order's journey: its events in time order plus related incidents."""

    order_id: str
    event_count: int
    events: List[OrderEvent]
    incident_ids: List[str]
    services_seen: List[Service]
    missing_services: List[Service]


class MetricsSummary(BaseModel):
    """Headline numbers for the dashboard."""

    total_events: int
    total_incidents: int
    incidents_by_status: dict[str, int]
    incidents_by_failure_type: dict[str, int]
    resolved_count: int
    escalated_count: int
    auto_resolved_count: int
    auto_resolved_percent: Optional[float] = None
    mttr_seconds: Optional[float] = None
    

from typing import Optional

from pydantic import BaseModel, Field

from contracts.enums import RecoveryAction


class RecoveryCheckIn(BaseModel):
    """Asked before running a recovery operation: may I run this?"""

    action_type: RecoveryAction
    attempt_number: int = Field(..., ge=1)
    automatic: bool
    idempotency_key: Optional[str] = None
