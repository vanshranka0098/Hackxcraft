"""
MargDarshak - Vigilant ALPR On-Demand Incident Trigger Controller

Enforces ADR-003: ALPR never runs continuously on live video. Instead, recent
frames are retained in a memory-bounded per-camera ring buffer (`FrameRingBuffer`),
and vehicle candidate regions are extracted only when an `incident.candidate`
event is emitted by the safety rule engine.
"""

from __future__ import annotations

import logging
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Deque, Dict, List, Optional

import numpy as np

from common.bbox import BBox
from inference.stream_manager import FrameData

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BufferConfig:
    """
    Configuration for the on-demand ALPR frame ring buffer and crop queue.

    Attributes:
        max_frames_per_camera: Maximum recent frames retained per camera.
        max_frame_age_seconds: Maximum age (in seconds) before buffered frames expire.
        max_pending_crops: Maximum extracted vehicle crops retained awaiting OCR.
    """

    max_frames_per_camera: int = 30
    max_frame_age_seconds: float = 10.0
    max_pending_crops: int = 20

    def __post_init__(self) -> None:
        if self.max_frames_per_camera < 1:
            raise ValueError("max_frames_per_camera must be >= 1")
        if self.max_frame_age_seconds <= 0.0:
            raise ValueError("max_frame_age_seconds must be > 0.0")
        if self.max_pending_crops < 1:
            raise ValueError("max_pending_crops must be >= 1")


@dataclass(frozen=True)
class IncidentCrop:
    """
    Extracted vehicle/incident image crop produced upon an `incident.candidate` trigger.
    """

    trigger_event_id: str
    camera_id: str
    frame_number: int
    timestamp: datetime
    crop_image: np.ndarray
    crop_bbox_pixel: BBox
    full_frame_width: int
    full_frame_height: int
    track_id: Optional[str] = None


class FrameRingBuffer:
    """
    Per-camera memory-bounded ring buffer storing recent `FrameData` instances.
    """

    def __init__(self, config: Optional[BufferConfig] = None) -> None:
        self.config = config or BufferConfig()
        self._buffers: Dict[str, Deque[FrameData]] = {}

    def push(self, frame: FrameData) -> None:
        """Add a frame to its camera's ring buffer and evict expired frames."""
        if not isinstance(frame, FrameData):
            raise TypeError(f"Expected FrameData, got {type(frame).__name__}")

        buf = self._buffers.get(frame.camera_id)
        if buf is None:
            buf = deque(maxlen=self.config.max_frames_per_camera)
            self._buffers[frame.camera_id] = buf

        buf.append(frame)
        self._evict_expired(frame.camera_id, reference_time=frame.timestamp)

    def _evict_expired(self, camera_id: str, reference_time: datetime) -> None:
        buf = self._buffers.get(camera_id)
        if not buf:
            return
        ref_utc = (
            reference_time.astimezone(timezone.utc)
            if reference_time.tzinfo
            else reference_time.replace(tzinfo=timezone.utc)
        )
        while buf:
            oldest = buf[0].timestamp
            oldest_utc = (
                oldest.astimezone(timezone.utc)
                if oldest.tzinfo
                else oldest.replace(tzinfo=timezone.utc)
            )
            if (ref_utc - oldest_utc).total_seconds() > self.config.max_frame_age_seconds:
                buf.popleft()
            else:
                break

    def get_latest(
        self,
        camera_id: str,
        now: Optional[datetime] = None,
    ) -> Optional[FrameData]:
        """Return the most recent non-expired frame for `camera_id`, or None."""
        buf = self._buffers.get(camera_id)
        if not buf:
            return None
        if now is not None:
            self._evict_expired(camera_id, reference_time=now)
        return buf[-1] if buf else None

    def clear(self, camera_id: Optional[str] = None) -> None:
        if camera_id is None:
            self._buffers.clear()
        else:
            self._buffers.pop(camera_id, None)


class IncidentTriggerController:
    """
    Listens for `incident.candidate` events and extracts bounded vehicle crops
    from the `FrameRingBuffer` for on-demand ALPR processing.
    """

    def __init__(
        self,
        ring_buffer: FrameRingBuffer,
        config: Optional[BufferConfig] = None,
    ) -> None:
        self.ring_buffer = ring_buffer
        self.config = config or ring_buffer.config
        self._pending_crops: Deque[IncidentCrop] = deque(
            maxlen=self.config.max_pending_crops
        )

    @property
    def pending_count(self) -> int:
        return len(self._pending_crops)

    def handle_event(
        self,
        event: Dict[str, Any],
        now: Optional[datetime] = None,
    ) -> List[IncidentCrop]:
        """
        Inspect an emitted event; if `event_type == 'incident.candidate'`,
        extract crops from the latest buffered frame for that camera.
        """
        if not isinstance(event, dict) or event.get("event_type") != "incident.candidate":
            return []

        event_id = str(event.get("event_id", ""))
        source = event.get("source") or {}
        camera_id = str(source.get("camera_id", ""))
        if not event_id or not camera_id:
            return []

        frame = self.ring_buffer.get_latest(camera_id, now=now)
        if frame is None:
            logger.debug("No buffered frame available for ALPR trigger on %s", camera_id)
            return []

        fh, fw = frame.height, frame.width
        detections = event.get("detections") or []
        extracted: List[IncidentCrop] = []

        for det in detections:
            bbox_dict = det.get("bbox")
            if not isinstance(bbox_dict, dict):
                continue

            try:
                x = float(bbox_dict["x"])
                y = float(bbox_dict["y"])
                w = float(bbox_dict["width"])
                h = float(bbox_dict["height"])
                coord_space = str(bbox_dict.get("coordinate_space", "normalized_frame"))
            except (KeyError, TypeError, ValueError):
                continue

            if w <= 0.0 or h <= 0.0:
                continue

            if coord_space == "normalized_frame":
                px_x1 = int(round(max(0.0, x * fw)))
                px_y1 = int(round(max(0.0, y * fh)))
                px_x2 = int(round(min(float(fw), (x + w) * fw)))
                px_y2 = int(round(min(float(fh), (y + h) * fh)))
            else:
                px_x1 = int(round(max(0.0, x)))
                px_y1 = int(round(max(0.0, y)))
                px_x2 = int(round(min(float(fw), x + w)))
                px_y2 = int(round(min(float(fh), y + h)))

            if px_x2 <= px_x1 or px_y2 <= px_y1:
                continue

            crop_img = frame.image[px_y1:px_y2, px_x1:px_x2].copy()
            if crop_img.size == 0:
                continue

            crop = IncidentCrop(
                trigger_event_id=event_id,
                camera_id=camera_id,
                frame_number=frame.frame_number,
                timestamp=frame.timestamp,
                crop_image=crop_img,
                crop_bbox_pixel=BBox(
                    x1=float(px_x1),
                    y1=float(px_y1),
                    x2=float(px_x2),
                    y2=float(px_y2),
                ),
                full_frame_width=fw,
                full_frame_height=fh,
                track_id=det.get("track_id"),
            )
            self._pending_crops.append(crop)
            extracted.append(crop)

        return extracted

    def pop_pending_crops(self) -> List[IncidentCrop]:
        """Drain and return all queued `IncidentCrop` items for on-demand OCR."""
        items = list(self._pending_crops)
        self._pending_crops.clear()
        return items
