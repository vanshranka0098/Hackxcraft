"""
MargDarshak - Vigilant ALPR Incident Trigger Listener & Bounded Crop Buffer

Implements the on-demand trigger gate and short-duration frame ring buffer
required by ADR-003 (docs/team/TECHNICAL_DECISIONS.md):
  - Remains dormant during normal transit (never runs continuous OCR).
  - Maintains a memory-bounded, per-camera ring buffer of recent `FrameData`.
  - Activates only upon receiving a validated `incident.candidate` event.
  - Extracts vehicle/incident crops from the matching buffered frame for
    downstream plate detection/OCR (Task 4.2) and enforces crop retention limits.
"""

from __future__ import annotations

import logging
import sys
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Sequence

import numpy as np

from common.bbox import BBox
from inference.stream_manager import FrameData

_EVENT_GEN_DIR = str(Path(__file__).resolve().parent.parent.parent / "event-generator")
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

from validator import EventValidationError, validate_event

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BufferConfig:
    """
    Configuration for bounded frame and crop retention.

    Attributes:
        max_frames_per_camera: Maximum recent frames retained per camera stream.
        max_age_seconds: Maximum age (seconds) before buffered frames/crops expire.
        max_timestamp_delta_seconds: Maximum allowed time difference when matching
            an incident trigger timestamp to a buffered frame.
        max_retained_crops: Maximum extracted crops retained awaiting downstream OCR.
    """

    max_frames_per_camera: int = 30
    max_age_seconds: float = 10.0
    max_timestamp_delta_seconds: float = 2.0
    max_retained_crops: int = 20

    def __post_init__(self) -> None:
        if self.max_frames_per_camera < 1:
            raise ValueError("max_frames_per_camera must be >= 1")
        if self.max_age_seconds <= 0.0:
            raise ValueError("max_age_seconds must be > 0.0")
        if self.max_timestamp_delta_seconds < 0.0:
            raise ValueError("max_timestamp_delta_seconds must be >= 0.0")
        if self.max_retained_crops < 1:
            raise ValueError("max_retained_crops must be >= 1")


@dataclass(frozen=True)
class IncidentCrop:
    """
    Extracted image crop and provenance metadata for an authorized incident trigger.
    """

    crop_image: np.ndarray
    related_event_id: str
    camera_id: str
    timestamp: datetime
    bounding_box: BBox
    pixel_bbox: BBox
    class_name: str
    track_id: Optional[str] = None
    captured_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _parse_iso_utc(value: str) -> datetime:
    return _ensure_utc(datetime.fromisoformat(value.replace("Z", "+00:00")))


class FrameRingBuffer:
    """
    Memory-bounded, per-camera ring buffer storing recent `FrameData` instances.
    Automatically evicts oldest frames by count and age.
    """

    def __init__(self, config: Optional[BufferConfig] = None) -> None:
        self.config = config or BufferConfig()
        self._buffers: Dict[str, Deque[FrameData]] = {}

    def push(self, frame: FrameData) -> None:
        """
        Add a frame to its camera's ring buffer and prune expired entries.
        """
        if not isinstance(frame, FrameData):
            raise TypeError(f"Expected FrameData, got {type(frame).__name__}")

        buf = self._buffers.get(frame.camera_id)
        if buf is None:
            buf = deque(maxlen=self.config.max_frames_per_camera)
            self._buffers[frame.camera_id] = buf

        buf.append(frame)
        self._prune_camera(frame.camera_id, reference_time=_ensure_utc(frame.timestamp))

    def _prune_camera(self, camera_id: str, reference_time: datetime) -> int:
        buf = self._buffers.get(camera_id)
        if not buf:
            return 0

        removed = 0
        ref_utc = _ensure_utc(reference_time)
        while buf:
            oldest_ts = _ensure_utc(buf[0].timestamp)
            age = (ref_utc - oldest_ts).total_seconds()
            if age > self.config.max_age_seconds:
                buf.popleft()
                removed += 1
            else:
                break
        return removed

    def prune_expired(self, reference_time: Optional[datetime] = None) -> int:
        """Remove frames older than `max_age_seconds` across all cameras."""
        ref = _ensure_utc(reference_time or datetime.now(timezone.utc))
        total_removed = 0
        for cam_id in list(self._buffers.keys()):
            total_removed += self._prune_camera(cam_id, reference_time=ref)
        return total_removed

    def get_frame_near(
        self,
        camera_id: str,
        target_time: datetime,
        max_delta_seconds: Optional[float] = None,
    ) -> Optional[FrameData]:
        """
        Retrieve the buffered frame for `camera_id` closest to `target_time`
        within `max_delta_seconds`. Returns None if no suitable frame exists.
        """
        buf = self._buffers.get(camera_id)
        if not buf:
            return None

        target_utc = _ensure_utc(target_time)
        limit = (
            self.config.max_timestamp_delta_seconds
            if max_delta_seconds is None
            else max_delta_seconds
        )

        best_frame: Optional[FrameData] = None
        best_delta: Optional[float] = None

        for frame in buf:
            delta = abs((_ensure_utc(frame.timestamp) - target_utc).total_seconds())
            if delta <= limit and (best_delta is None or delta < best_delta):
                best_delta = delta
                best_frame = frame

        return best_frame

    def frame_count(self, camera_id: Optional[str] = None) -> int:
        """Return number of buffered frames for one camera or across all cameras."""
        if camera_id is not None:
            buf = self._buffers.get(camera_id)
            return len(buf) if buf is not None else 0
        return sum(len(buf) for buf in self._buffers.values())

    def clear(self, camera_id: Optional[str] = None) -> None:
        """Explicitly clear buffered frames for a camera or all cameras."""
        if camera_id is not None:
            self._buffers.pop(camera_id, None)
        else:
            self._buffers.clear()


class IncidentTriggerController:
    """
    Listens for authorized `incident.candidate` events and extracts bounded
    image crops from `FrameRingBuffer` without running continuous OCR.
    """

    def __init__(
        self,
        frame_buffer: FrameRingBuffer,
        config: Optional[BufferConfig] = None,
        allowed_trigger_types: Sequence[str] = ("incident.candidate",),
    ) -> None:
        self.frame_buffer = frame_buffer
        self.config = config or frame_buffer.config
        self.allowed_trigger_types = tuple(allowed_trigger_types)
        self._pending_crops: Deque[IncidentCrop] = deque(
            maxlen=self.config.max_retained_crops
        )

    @property
    def pending_crop_count(self) -> int:
        """Number of crops currently retained in the pending queue."""
        return len(self._pending_crops)

    def handle_trigger(self, event: Dict[str, Any]) -> List[IncidentCrop]:
        """
        Validate an incoming trigger event and extract matching crops.

        Returns:
            List of newly extracted `IncidentCrop` instances (empty if the trigger
            is invalid, unauthorized, has no matching frame, or has no valid bboxes).
        """
        try:
            validate_event(event)
        except EventValidationError as exc:
            logger.warning("Rejected invalid trigger event: %s", exc)
            return []

        event_type = event["event_type"]
        if event_type not in self.allowed_trigger_types:
            logger.debug(
                "Ignored non-trigger event_type '%s' in ALPR controller",
                event_type,
            )
            return []

        event_id: str = event["event_id"]
        camera_id: str = event["source"]["camera_id"]
        event_time = _parse_iso_utc(event["event_time"])
        detections = event.get("detections") or []

        if not detections:
            logger.debug(
                "Trigger event %s has no detections; skipping crop extraction",
                event_id,
            )
            return []

        frame = self.frame_buffer.get_frame_near(
            camera_id=camera_id,
            target_time=event_time,
        )
        if frame is None:
            logger.warning(
                "No buffered frame found for trigger %s on %s near %s",
                event_id,
                camera_id,
                event["event_time"],
            )
            return []

        extracted: List[IncidentCrop] = []
        for det in detections:
            crop = self._extract_crop_from_detection(
                frame=frame,
                det=det,
                event_id=event_id,
                camera_id=camera_id,
                event_time=event_time,
            )
            if crop is not None:
                self._pending_crops.append(crop)
                extracted.append(crop)

        return extracted

    @staticmethod
    def _extract_crop_from_detection(
        frame: FrameData,
        det: Dict[str, Any],
        event_id: str,
        camera_id: str,
        event_time: datetime,
    ) -> Optional[IncidentCrop]:
        bbox_dict = det.get("bbox")
        if not isinstance(bbox_dict, dict):
            return None

        try:
            x = float(bbox_dict["x"])
            y = float(bbox_dict["y"])
            width = float(bbox_dict["width"])
            height = float(bbox_dict["height"])
            coord_space = str(bbox_dict.get("coordinate_space", "normalized_frame"))

            if width <= 0.0 or height <= 0.0:
                return None

            raw_bbox = BBox.from_xywh(x=x, y=y, width=width, height=height)
        except (KeyError, TypeError, ValueError):
            return None

        frame_w = float(frame.width)
        frame_h = float(frame.height)

        if coord_space == "normalized_frame":
            norm_bbox = raw_bbox.clip(0.0, 0.0, 1.0, 1.0)
            if norm_bbox.width <= 0.0 or norm_bbox.height <= 0.0:
                return None
            pixel_bbox = norm_bbox.denormalize(frame_width=frame_w, frame_height=frame_h)
        else:
            pixel_bbox = raw_bbox.clip(0.0, 0.0, frame_w, frame_h)
            if pixel_bbox.width <= 0.0 or pixel_bbox.height <= 0.0:
                return None
            norm_bbox = pixel_bbox.normalize(frame_width=frame_w, frame_height=frame_h)

        ix1 = max(0, int(np.floor(pixel_bbox.x1)))
        iy1 = max(0, int(np.floor(pixel_bbox.y1)))
        ix2 = min(frame.width, int(np.ceil(pixel_bbox.x2)))
        iy2 = min(frame.height, int(np.ceil(pixel_bbox.y2)))

        if ix2 <= ix1 or iy2 <= iy1:
            return None

        crop_copy = frame.image[iy1:iy2, ix1:ix2].copy()
        return IncidentCrop(
            crop_image=crop_copy,
            related_event_id=event_id,
            camera_id=camera_id,
            timestamp=event_time,
            bounding_box=norm_bbox,
            pixel_bbox=BBox(float(ix1), float(iy1), float(ix2), float(iy2)),
            class_name=str(det.get("class_name", "unknown")),
            track_id=det.get("track_id"),
        )

    def pop_pending_crops(self) -> List[IncidentCrop]:
        """Drain and return all currently retained crops for downstream processing."""
        crops = list(self._pending_crops)
        self._pending_crops.clear()
        return crops

    def prune_expired_crops(self, reference_time: Optional[datetime] = None) -> int:
        """Remove retained crops older than `max_age_seconds`."""
        ref = _ensure_utc(reference_time or datetime.now(timezone.utc))
        removed = 0
        while self._pending_crops:
            oldest = self._pending_crops[0]
            age = (ref - _ensure_utc(oldest.captured_at)).total_seconds()
            if age > self.config.max_age_seconds:
                self._pending_crops.popleft()
                removed += 1
            else:
                break
        return removed

    def clear_crops(self) -> None:
        """Explicitly delete all retained crops from memory."""
        self._pending_crops.clear()
