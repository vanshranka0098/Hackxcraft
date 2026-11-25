"""
MargDarshak - API Contract v1.0.0 Event Builder

Constructs contract-compliant JSON event envelopes from Edge AI Detection
objects, device metadata, GPS readings, and evidence references.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Sequence

from common.types import Detection
from validator import (
    CONTRACT_VERSION,
    EVENT_TYPE_TO_MODULE,
    ModuleType,
    SeverityType,
    validate_event,
)


@dataclass(frozen=True)
class DeviceInfo:
    """Originating edge device and bus identity (API Contract Section 3.2)."""

    device_id: str
    bus_id: str

    def to_dict(self) -> Dict[str, str]:
        return {
            "device_id": self.device_id,
            "bus_id": self.bus_id,
        }


@dataclass(frozen=True)
class SourceInfo:
    """Camera and AI module/model provenance (API Contract Section 3.3)."""

    camera_id: str
    module: ModuleType
    model_name: str
    model_version: str

    def to_dict(self) -> Dict[str, str]:
        return {
            "camera_id": self.camera_id,
            "module": self.module,
            "model_name": self.model_name,
            "model_version": self.model_version,
        }


@dataclass(frozen=True)
class LocationInfo:
    """WGS 84 GPS position and kinematics (API Contract Section 3.4)."""

    latitude: float
    longitude: float
    accuracy_m: Optional[float] = None
    speed_kmh: Optional[float] = None
    heading_deg: Optional[float] = None

    def to_dict(self) -> Dict[str, Optional[float]]:
        return {
            "latitude": self.latitude,
            "longitude": self.longitude,
            "accuracy_m": self.accuracy_m,
            "speed_kmh": self.speed_kmh,
            "heading_deg": self.heading_deg,
        }


@dataclass(frozen=True)
class EvidenceInfo:
    """Evidence availability and references (API Contract Section 3.6)."""

    available: bool = False
    image_ref: Optional[str] = None
    clip_ref: Optional[str] = None
    sha256: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "available": self.available,
            "image_ref": self.image_ref,
            "clip_ref": self.clip_ref,
            "sha256": self.sha256,
        }


@dataclass(frozen=True)
class PrivacyInfo:
    """Data sensitivity flags (API Contract Section 3.7)."""

    contains_license_plate: bool = False
    contains_personal_data: bool = False

    def to_dict(self) -> Dict[str, bool]:
        return {
            "contains_license_plate": self.contains_license_plate,
            "contains_personal_data": self.contains_personal_data,
        }


def format_utc_timestamp(dt: Optional[datetime] = None) -> str:
    """
    Format a datetime as an ISO 8601 UTC string ending in 'Z'.

    If `dt` is None, uses the current UTC time.
    If `dt` is naive, assumes UTC.
    """
    if dt is None:
        utc_dt = datetime.now(timezone.utc)
    elif dt.tzinfo is None:
        utc_dt = dt.replace(tzinfo=timezone.utc)
    else:
        utc_dt = dt.astimezone(timezone.utc)

    return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"


class EventBuilder:
    """
    Builds and validates MargDarshak event envelopes conforming to API Contract v1.0.0.
    """

    def __init__(self, device: DeviceInfo) -> None:
        self.device = device

    def build_event(
        self,
        event_type: str,
        source: SourceInfo,
        detections: Sequence[Detection],
        severity: SeverityType,
        confidence: Optional[float] = None,
        location: Optional[LocationInfo] = None,
        attributes: Optional[Dict[str, Any]] = None,
        evidence: Optional[EvidenceInfo] = None,
        privacy: Optional[PrivacyInfo] = None,
        event_time: Optional[datetime] = None,
        event_id: Optional[str] = None,
        frame_width: Optional[float] = None,
        frame_height: Optional[float] = None,
        validate: bool = True,
    ) -> Dict[str, Any]:
        """
        Assemble an event envelope dictionary from detections and metadata.

        Args:
            event_type: Stable dotted event identifier from API Contract Section 4.
            source: Camera and AI module provenance.
            detections: Sequence of Detection objects supporting this event.
            severity: One of 'info', 'low', 'medium', 'high', 'critical'.
            confidence: Overall event confidence in [0.0, 1.0]. Defaults to max
                detection confidence (or 1.0 if detections is empty and not provided).
            location: Optional LocationInfo. If None, serializes as `None` (`null`).
            attributes: Optional event-specific structured attributes dict.
            evidence: Optional EvidenceInfo. Defaults to unavailable (`available=False`).
            privacy: Optional PrivacyInfo. Defaults to plate/personal flags based on event_type.
            event_time: Optional UTC datetime. Defaults to current UTC time.
            event_id: Optional UUID string. Generates a new UUIDv4 if omitted.
            frame_width: Optional frame pixel width for normalizing pixel-space BBoxes.
            frame_height: Optional frame pixel height for normalizing pixel-space BBoxes.
            validate: Whether to run strict contract validation before returning.

        Returns:
            A dictionary strictly conforming to API Contract v1.0.0.
        """
        if event_type not in EVENT_TYPE_TO_MODULE:
            raise ValueError(f"Unsupported event_type: '{event_type}'")

        resolved_event_id = event_id or str(uuid.uuid4())
        resolved_event_time = format_utc_timestamp(event_time)

        if confidence is not None:
            resolved_confidence = round(float(confidence), 4)
        elif detections:
            resolved_confidence = round(max(d.confidence for d in detections), 4)
        else:
            raise ValueError(
                "Event confidence must be provided explicitly when detections is empty."
            )

        serialized_detections = [
            det.to_contract_dict(
                frame_width=frame_width,
                frame_height=frame_height,
                coordinate_space="normalized_frame",
            )
            for det in detections
        ]

        resolved_evidence = (evidence or EvidenceInfo()).to_dict()

        if privacy is not None:
            resolved_privacy = privacy.to_dict()
        elif event_type == "vehicle.plate.read":
            resolved_privacy = PrivacyInfo(
                contains_license_plate=True,
                contains_personal_data=True,
            ).to_dict()
        else:
            resolved_privacy = PrivacyInfo().to_dict()

        payload: Dict[str, Any] = {
            "schema_version": CONTRACT_VERSION,
            "event_id": resolved_event_id,
            "event_type": event_type,
            "event_time": resolved_event_time,
            "device": self.device.to_dict(),
            "source": source.to_dict(),
            "location": location.to_dict() if location is not None else None,
            "severity": severity,
            "confidence": resolved_confidence,
            "detections": serialized_detections,
            "evidence": resolved_evidence,
            "privacy": resolved_privacy,
        }

        if attributes is not None:
            payload["attributes"] = attributes

        if validate:
            validate_event(payload)

        return payload
