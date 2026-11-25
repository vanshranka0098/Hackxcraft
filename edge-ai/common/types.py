"""
MargDarshak - Edge AI Common Types & Detection Data Structures

This module defines the foundational Detection dataclass representing an object
or defect detected by any Edge AI module (Road Defect, Traffic & Safety,
Infrastructure, or ALPR).
"""

from __future__ import annotations
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional, Dict, Any

from common.bbox import BBox


@dataclass(frozen=True)
class Detection:
    """
    Structured representation of a single object, defect, or hazard detection.

    Attributes:
        class_id: Numerical identifier of the detected class (e.g. from YOLO model).
        class_name: Human-readable class name (e.g. 'pothole', 'car', 'damaged_sign').
        confidence: Model prediction confidence score, bounded strictly in [0.0, 1.0].
        bounding_box: BBox instance representing spatial location.
        camera_id: Identifier of the source camera (e.g. 'CAM-FRONT', 'CAM-REAR', 'CAM-SIDE-LEFT').
        timestamp: UTC timestamp when the detection/frame was captured.
        detection_id: Unique identifier for this detection (auto-generated UUIDv4 if omitted).
        track_id: Optional short-lived tracking identifier assigned by ByteTrack.
        attributes: Optional domain-specific attributes (e.g. OCR text, severity rating).
    """
    class_id: int
    class_name: str
    confidence: float
    bounding_box: BBox
    camera_id: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    detection_id: str = field(default_factory=lambda: f"det-{uuid.uuid4().hex[:12]}")
    track_id: Optional[str] = None
    attributes: Optional[Dict[str, Any]] = None

    def __post_init__(self) -> None:
        """Validate detection fields for boundary safety and contract adherence."""
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(
                f"Detection confidence must be in range [0.0, 1.0], got {self.confidence}"
            )
        if not self.class_name or not self.class_name.strip():
            raise ValueError("Detection class_name cannot be empty")
        if not self.camera_id or not self.camera_id.strip():
            raise ValueError("Detection camera_id cannot be empty")
        if not isinstance(self.bounding_box, BBox):
            raise TypeError(
                f"bounding_box must be an instance of BBox, got {type(self.bounding_box).__name__}"
            )
        if self.timestamp.tzinfo is None:
            # Enforce UTC timezone awareness if a naive datetime was supplied
            object.__setattr__(
                self, "timestamp", self.timestamp.replace(tzinfo=timezone.utc)
            )

    @property
    def iso_timestamp(self) -> str:
        """Return the UTC timestamp formatted as ISO-8601 ending in 'Z'."""
        utc_dt = self.timestamp.astimezone(timezone.utc)
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"

    def to_contract_dict(
        self,
        frame_width: Optional[float] = None,
        frame_height: Optional[float] = None,
        coordinate_space: str = "normalized_frame",
    ) -> Dict[str, Any]:
        """
        Serialize this detection into the exact format specified by API_CONTRACT.md.

        If frame_width and frame_height are provided and coordinate_space is 'normalized_frame',
        the bounding box will be normalized to [0.0, 1.0] if not already normalized.

        Returns:
            Dictionary matching API_CONTRACT.md Section 3.5:
            {
                "detection_id": "det-0001",
                "class_name": "pothole",
                "confidence": 0.94,
                "bbox": {
                    "x": 0.42,
                    "y": 0.61,
                    "width": 0.16,
                    "height": 0.12,
                    "coordinate_space": "normalized_frame"
                },
                "track_id": "track-front-00088"
            }
        """
        bbox = self.bounding_box
        if frame_width is not None and frame_height is not None and coordinate_space == "normalized_frame":
            # If coordinates are > 1.0, they are in pixel space and need normalization
            if bbox.x2 > 1.0 or bbox.y2 > 1.0:
                bbox = bbox.normalize(frame_width=frame_width, frame_height=frame_height)

        payload: Dict[str, Any] = {
            "detection_id": self.detection_id,
            "class_name": self.class_name,
            "confidence": round(float(self.confidence), 4),
            "bbox": bbox.to_contract_dict(coordinate_space=coordinate_space),
            "track_id": self.track_id,
        }
        return payload
