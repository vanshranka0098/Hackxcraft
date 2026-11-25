"""
MargDarshak - API Contract v1.0.0 Event Validator

Validates edge-generated event dictionaries against the canonical schema
defined in docs/API_CONTRACT.md (version 1.0.0).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

CONTRACT_VERSION = "1.0.0"

ModuleType = Literal["road_defect", "traffic_safety", "infrastructure", "alpr"]
SeverityType = Literal["info", "low", "medium", "high", "critical"]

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


class EventValidationError(ValueError):
    """Raised when an event payload fails API Contract v1.0.0 validation."""


class DeviceSchema(BaseModel):
    """Schema for `device` object (API Contract Section 3.2)."""

    model_config = ConfigDict(strict=True)

    device_id: str = Field(..., min_length=1, max_length=128)
    bus_id: str = Field(..., min_length=1, max_length=128)

    @field_validator("device_id", "bus_id")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must not be blank or whitespace-only")
        return value


class SourceSchema(BaseModel):
    """Schema for `source` object (API Contract Section 3.3)."""

    model_config = ConfigDict(strict=True)

    camera_id: str = Field(..., min_length=1, max_length=64)
    module: ModuleType
    model_name: str = Field(..., min_length=1, max_length=128)
    model_version: str = Field(..., min_length=1, max_length=64)

    @field_validator("camera_id", "model_name", "model_version")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must not be blank or whitespace-only")
        return value


class LocationSchema(BaseModel):
    """Schema for `location` object (API Contract Section 3.4)."""

    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    accuracy_m: Optional[float] = Field(default=None, ge=0.0)
    speed_kmh: Optional[float] = Field(default=None, ge=0.0)
    heading_deg: Optional[float] = Field(default=None, ge=0.0, lt=360.0)


class BBoxSchema(BaseModel):
    """Schema for detection `bbox` object (API Contract Section 3.5)."""

    x: float
    y: float
    width: float = Field(..., gt=0.0)
    height: float = Field(..., gt=0.0)
    coordinate_space: str = Field(..., min_length=1)

    @model_validator(mode="after")
    def validate_normalized_bounds(self) -> BBoxSchema:
        if self.coordinate_space == "normalized_frame":
            if not (0.0 <= self.x <= 1.0):
                raise ValueError(f"Normalized bbox.x must be in [0, 1], got {self.x}")
            if not (0.0 <= self.y <= 1.0):
                raise ValueError(f"Normalized bbox.y must be in [0, 1], got {self.y}")
            if not (0.0 < self.width <= 1.0):
                raise ValueError(f"Normalized bbox.width must be in (0, 1], got {self.width}")
            if not (0.0 < self.height <= 1.0):
                raise ValueError(f"Normalized bbox.height must be in (0, 1], got {self.height}")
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

    detection_id: str = Field(..., min_length=1, max_length=128)
    class_name: str = Field(..., min_length=1, max_length=128)
    confidence: float = Field(..., ge=0.0, le=1.0)
    bbox: Optional[BBoxSchema] = None
    track_id: Optional[str] = None

    @field_validator("detection_id", "class_name")
    @classmethod
    def must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Field must not be blank or whitespace-only")
        return value


class EvidenceSchema(BaseModel):
    """Schema for `evidence` object (API Contract Section 3.6)."""

    model_config = ConfigDict(strict=True)

    available: bool
    image_ref: Optional[str]
    clip_ref: Optional[str]
    sha256: Optional[str]


class PrivacySchema(BaseModel):
    """Schema for `privacy` object (API Contract Section 3.7)."""

    model_config = ConfigDict(strict=True)

    contains_license_plate: bool
    contains_personal_data: bool


class EventEnvelopeSchema(BaseModel):
    """Top-level event envelope schema (API Contract v1.0.0)."""

    schema_version: str
    event_id: str = Field(..., min_length=1, max_length=128)
    event_type: str
    event_time: str
    device: DeviceSchema
    source: SourceSchema
    location: Optional[LocationSchema]
    severity: SeverityType
    confidence: float = Field(..., ge=0.0, le=1.0)
    detections: List[DetectionSchema]
    attributes: Optional[Dict[str, Any]] = None
    evidence: EvidenceSchema
    privacy: PrivacySchema

    @field_validator("schema_version")
    @classmethod
    def validate_schema_version(cls, value: str) -> str:
        if value != CONTRACT_VERSION:
            raise ValueError(
                f"Unsupported schema_version '{value}'. Expected '{CONTRACT_VERSION}'."
            )
        return value

    @field_validator("event_id")
    @classmethod
    def validate_event_id(cls, value: str) -> str:
        try:
            uuid.UUID(value)
        except (ValueError, AttributeError) as exc:
            raise ValueError(f"event_id must be a valid UUID string, got '{value}'") from exc
        return value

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


def validate_event(payload: Dict[str, Any]) -> Dict[str, Any]:
    """
    Validate an event dictionary against API Contract v1.0.0.

    Args:
        payload: Event envelope dictionary.

    Returns:
        The validated event dictionary (serialized cleanly).

    Raises:
        EventValidationError: If validation fails.
    """
    if not isinstance(payload, dict):
        raise EventValidationError(f"Event payload must be a dict, got {type(payload).__name__}")

    try:
        validated = EventEnvelopeSchema.model_validate(payload)
        return validated.model_dump(exclude_none=False)
    except ValidationError as exc:
        raise EventValidationError(str(exc)) from exc


def is_valid_event(payload: Dict[str, Any]) -> Tuple[bool, Optional[str]]:
    """
    Non-throwing check for event contract validity.

    Returns:
        (True, None) if valid, else (False, error_message).
    """
    try:
        validate_event(payload)
        return True, None
    except EventValidationError as exc:
        return False, str(exc)
