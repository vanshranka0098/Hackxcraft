"""
MargDarshak Backend - Pydantic Schemas (API Contract v1.0.0 & Dashboard Extensions)

Enforces strict validation for core contract v1.0.0 fields while permitting
extensible JSON metadata in `attributes` and optional future payload extensions
so new Edge AI models and Dashboard analytics/reporting features integrate
without breaking backward compatibility.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

CONTRACT_VERSION = "1.0.0"
SUPPORTED_MAJOR_VERSIONS = {"1"}

ModuleType = Literal["road_defect", "traffic_safety", "infrastructure", "alpr"]
SeverityType = Literal["info", "low", "medium", "high", "critical"]
DeviceStatusType = Literal["active", "offline", "degraded"]

EVENT_TYPE_TO_MODULE: Dict[str, ModuleType] = {
    "road.pothole.detected": "road_defect",
    "road.surface_damage.detected": "road_defect",
    "road.zebra_crossing.faded": "road_defect",
    "road.zebra_crossing.possible_missing": "road_defect",
    "road.waterlogging.detected": "road_defect",
    "infrastructure.signboard.damaged": "infrastructure",
    "infrastructure.signboard.possible_missing": "infrastructure",
    "infrastructure.divider.damaged": "infrastructure",
    "infrastructure.divider.possible_missing": "infrastructure",
    "traffic.vehicle_count.summary": "traffic_safety",
    "traffic.congestion.possible": "traffic_safety",
    "safety.pedestrian_crossing_risk": "traffic_safety",
    "incident.candidate": "traffic_safety",
    "vehicle.plate.read": "alpr",
}


def utc_now_iso() -> str:
    """Return current UTC timestamp formatted in ISO 8601 ending in 'Z'."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class DeviceSchema(BaseModel):
    """Schema for `device` object (API Contract Section 3.2)."""

    model_config = ConfigDict(extra="allow")

    device_id: str = Field(..., min_length=1, max_length=128)
    bus_id: str = Field(..., min_length=1, max_length=128)

    @field_validator("device_id", "bus_id")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Field must not be blank or whitespace-only")
        return value.strip()


class SourceSchema(BaseModel):
    """Schema for `source` object (API Contract Section 3.3)."""

    model_config = ConfigDict(extra="allow")

    camera_id: str = Field(..., min_length=1, max_length=64)
    module: ModuleType
    model_name: str = Field(..., min_length=1, max_length=128)
    model_version: str = Field(..., min_length=1, max_length=64)

    @field_validator("camera_id", "model_name", "model_version")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Field must not be blank or whitespace-only")
        return value.strip()


class LocationSchema(BaseModel):
    """Schema for `location` object (API Contract Section 3.4)."""

    model_config = ConfigDict(extra="allow")

    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    accuracy_m: Optional[float] = Field(default=None, ge=0.0)
    speed_kmh: Optional[float] = Field(default=None, ge=0.0)
    heading_deg: Optional[float] = Field(default=None, ge=0.0, lt=360.0)


class BBoxSchema(BaseModel):
    """Schema for detection `bbox` object (API Contract Section 3.5)."""

    model_config = ConfigDict(extra="allow")

    x: float
    y: float
    width: float = Field(..., gt=0.0)
    height: float = Field(..., gt=0.0)
    coordinate_space: str = Field(default="normalized_frame", min_length=1)

    @model_validator(mode="after")
    def validate_normalized_bounds(self) -> BBoxSchema:
        if self.coordinate_space == "normalized_frame":
            if not (0.0 <= self.x <= 1.0):
                raise ValueError(f"Normalized bbox.x must be in [0, 1], got {self.x}")
            if not (0.0 <= self.y <= 1.0):
                raise ValueError(f"Normalized bbox.y must be in [0, 1], got {self.y}")
            if not (0.0 < self.width <= 1.0):
                raise ValueError(
                    f"Normalized bbox.width must be in (0, 1], got {self.width}"
                )
            if not (0.0 < self.height <= 1.0):
                raise ValueError(
                    f"Normalized bbox.height must be in (0, 1], got {self.height}"
                )
            if self.x + self.width > 1.0001:
                raise ValueError(
                    f"Normalized bbox x + width ({self.x + self.width}) exceeds 1.0"
                )
            if self.y + self.height > 1.0001:
                raise ValueError(
                    f"Normalized bbox y + height ({self.y + self.height}) exceeds 1.0"
                )
        return self


class DetectionSchema(BaseModel):
    """Schema for each item in `detections` array (API Contract Section 3.5)."""

    model_config = ConfigDict(extra="allow")

    detection_id: str = Field(..., min_length=1, max_length=128)
    class_name: str = Field(..., min_length=1, max_length=128)
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox: Optional[BBoxSchema] = None
    track_id: Optional[str] = None

    @field_validator("detection_id", "class_name")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Field must not be blank or whitespace-only")
        return value.strip()


class EvidenceSchema(BaseModel):
    """Schema for `evidence` object (API Contract Section 3.6)."""

    model_config = ConfigDict(extra="allow")

    available: bool
    image_ref: Optional[str] = None
    clip_ref: Optional[str] = None
    sha256: Optional[str] = None


class PrivacySchema(BaseModel):
    """Schema for `privacy` object (API Contract Section 3.7)."""

    model_config = ConfigDict(extra="allow")

    contains_license_plate: bool
    contains_personal_data: bool


class EventEnvelopeSchema(BaseModel):
    """
    Top-level Event Envelope Schema (API Contract v1.0.0).

    Supports extensible `attributes` and forward-compatible minor versions (1.x.y)
    so future Edge AI models can attach rich telemetry without breaking ingestion.
    """

    model_config = ConfigDict(extra="allow")

    schema_version: str
    event_id: str = Field(..., min_length=1, max_length=128)
    event_type: str
    event_time: str
    device: DeviceSchema
    source: SourceSchema
    location: Optional[LocationSchema] = None
    severity: SeverityType
    confidence: float = Field(..., ge=0.0, le=1.0)
    detections: List[DetectionSchema] = Field(default_factory=list)
    attributes: Optional[Dict[str, Any]] = None
    evidence: EvidenceSchema
    privacy: PrivacySchema

    @field_validator("schema_version")
    @classmethod
    def validate_schema_version(cls, value: str) -> str:
        if not isinstance(value, str) or not value.strip():
            raise ValueError("schema_version must be a non-empty string")
        parts = value.strip().split(".")
        if len(parts) != 3 or parts[0] not in SUPPORTED_MAJOR_VERSIONS:
            raise ValueError(
                f"Unsupported schema_version '{value}'. Expected 1.x.y (contract '{CONTRACT_VERSION}')."
            )
        return value.strip()

    @field_validator("event_id")
    @classmethod
    def validate_event_id(cls, value: str) -> str:
        try:
            uuid.UUID(value)
        except (ValueError, AttributeError) as exc:
            raise ValueError(
                f"event_id must be a valid UUID string, got '{value}'"
            ) from exc
        return str(uuid.UUID(value))

    @field_validator("event_type")
    @classmethod
    def validate_event_type(cls, value: str) -> str:
        if value not in EVENT_TYPE_TO_MODULE:
            raise ValueError(
                f"Unknown event_type '{value}'. Must be one of {sorted(EVENT_TYPE_TO_MODULE.keys())}"
            )
        return value

    @field_validator("event_time")
    @classmethod
    def validate_event_time(cls, value: str) -> str:
        if not isinstance(value, str) or not value.endswith("Z"):
            raise ValueError(
                f"event_time must be an ISO 8601 UTC string ending in 'Z', got '{value}'"
            )
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError as exc:
            raise ValueError(f"Invalid ISO 8601 timestamp '{value}'") from exc

        if parsed.tzinfo is None or parsed.utcoffset() != timezone.utc.utcoffset(None):
            raise ValueError(f"event_time must be in UTC timezone, got '{value}'")
        return value

    @model_validator(mode="after")
    def validate_module_matches_event_type(self) -> EventEnvelopeSchema:
        expected_module = EVENT_TYPE_TO_MODULE.get(self.event_type)
        if expected_module and self.source.module != expected_module:
            raise ValueError(
                f"event_type '{self.event_type}' belongs to module '{expected_module}', "
                f"but source.module is '{self.source.module}'"
            )
        return self


class EventIngestionAckSchema(BaseModel):
    """Response returned on successful single event ingestion (Section 7)."""

    status: Literal["accepted"] = "accepted"
    event_id: str
    duplicate: bool
    received_at: str


class ErrorDetailSchema(BaseModel):
    """Structured error detail (API Contract Section 7)."""

    code: str
    message: str
    retryable: bool = False


class EventRejectionResponseSchema(BaseModel):
    """Response returned when an event fails validation (Section 7)."""

    status: Literal["rejected"] = "rejected"
    error: ErrorDetailSchema
    event_id: Optional[str] = None


class BatchIngestionRequestSchema(BaseModel):
    """Request payload for `POST /api/v1/events/batch`."""

    events: List[Dict[str, Any]] = Field(..., min_length=1)


class BatchItemResultSchema(BaseModel):
    """Per-item result for batch ingestion (Section 10)."""

    event_id: Optional[str] = None
    status: Literal["accepted", "rejected"]
    duplicate: bool = False
    received_at: Optional[str] = None
    error: Optional[ErrorDetailSchema] = None


class BatchIngestionResponseSchema(BaseModel):
    """Response payload for `POST /api/v1/events/batch`."""

    total_submitted: int
    accepted_count: int
    duplicate_count: int
    rejected_count: int
    results: List[BatchItemResultSchema]


class PaginatedEventsResponseSchema(BaseModel):
    """
    Paginated events response matching Frontend `PaginatedEventsResponse`
    and Handoff HO-002.
    """

    items: List[Dict[str, Any]]
    total: int
    limit: int
    offset: int


class DeviceSummarySchema(BaseModel):
    """
    Fleet device summary matching Frontend `DeviceSummary`
    in `frontend/src/types/event.ts`.
    """

    device_id: str
    bus_id: str
    status: DeviceStatusType
    last_seen: str
    pending_queue_count: int = 0
    location: Optional[LocationSchema] = None
    camera_preview_url: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class DeviceHeartbeatRequestSchema(BaseModel):
    """Payload for `POST /api/v1/devices/heartbeat`."""

    model_config = ConfigDict(extra="allow")

    device_id: str = Field(..., min_length=1, max_length=128)
    bus_id: str = Field(..., min_length=1, max_length=128)
    status: DeviceStatusType = "active"
    pending_queue_count: int = Field(default=0, ge=0)
    location: Optional[LocationSchema] = None
    camera_preview_url: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class HotspotClusterSchema(BaseModel):
    """Spatial cluster representing multiple nearby detections of the same issue."""

    cluster_id: str
    event_type: str
    module: ModuleType
    centroid: LocationSchema
    radius_m: float
    report_count: int
    distinct_buses: int
    max_severity: SeverityType
    avg_confidence: float
    first_seen: str
    last_seen: str
    event_ids: List[str]


class TrafficAnalyticsResponseSchema(BaseModel):
    """Response for `GET /api/v1/analytics/traffic`."""

    total_traffic_events: int
    total_vehicles_counted: int
    congestion_events_count: int
    pedestrian_risk_count: int
    incident_candidate_count: int
    vehicle_breakdown: Dict[str, int]
    by_bus: Dict[str, int]
    generated_at: str


class RoadConditionAnalyticsResponseSchema(BaseModel):
    """Response for `GET /api/v1/analytics/road-condition`."""

    total_road_defects: int
    total_infrastructure_defects: int
    by_event_type: Dict[str, int]
    by_severity: Dict[str, int]
    high_priority_Action_items: int
    generated_at: str


class DashboardOverviewReportSchema(BaseModel):
    """Comprehensive dashboard summary & report payload for municipal exports."""

    report_id: str
    generated_at: str
    filters_applied: Dict[str, Any]
    total_events: int
    active_devices: int
    by_module: Dict[str, int]
    by_severity: Dict[str, int]
    by_event_type: Dict[str, int]
    hotspots: List[HotspotClusterSchema]
    recent_critical_events: List[Dict[str, Any]]
