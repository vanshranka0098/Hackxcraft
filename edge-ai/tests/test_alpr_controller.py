"""
Unit Tests for Vigilant ALPR IncidentTriggerController and FrameRingBuffer.
"""

import copy
import importlib.util
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict

import numpy as np

from common.bbox import BBox
from common.types import Detection
from inference.stream_manager import FrameData

_EVENT_GEN_DIR = str(Path(__file__).resolve().parent.parent / "event-generator")
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

from builder import DeviceInfo, EventBuilder, SourceInfo

_CTRL_PATH = (
    Path(__file__).resolve().parent.parent / "models" / "vigilant-alpr" / "controller.py"
)
_SPEC = importlib.util.spec_from_file_location("vigilant_alpr_controller", _CTRL_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = _MOD
_SPEC.loader.exec_module(_MOD)

BufferConfig = _MOD.BufferConfig
FrameRingBuffer = _MOD.FrameRingBuffer
IncidentTriggerController = _MOD.IncidentTriggerController


class TestALPRControllerAndBuffer(unittest.TestCase):
    """Test suite for bounded frame buffering and on-demand incident crop extraction."""

    def setUp(self) -> None:
        self.t0 = datetime(2026, 11, 25, 15, 0, 0, tzinfo=timezone.utc)
        self.builder = EventBuilder(
            device=DeviceInfo(device_id="BUS-404-EDGE-01", bus_id="BUS-404")
        )
        self.source_traffic = SourceInfo(
            camera_id="CAM-FRONT",
            module="traffic_safety",
            model_name="traffic-safety-yolo",
            model_version="0.1.0",
        )

    def _make_frame(
        self,
        camera_id: str = "CAM-FRONT",
        frame_number: int = 0,
        offset_seconds: float = 0.0,
        width: int = 200,
        height: int = 100,
    ) -> FrameData:
        img = np.zeros((height, width, 3), dtype=np.uint8)
        return FrameData(
            image=img,
            camera_id=camera_id,
            frame_number=frame_number,
            timestamp=self.t0 + timedelta(seconds=offset_seconds),
        )

    def _make_incident_event(
        self,
        camera_id: str = "CAM-FRONT",
        offset_seconds: float = 0.0,
        bbox: BBox | None = None,
        track_id: str | None = "track-front-00012",
    ) -> Dict[str, Any]:
        ts = self.t0 + timedelta(seconds=offset_seconds)
        source = SourceInfo(
            camera_id=camera_id,
            module="traffic_safety",
            model_name="traffic-safety-yolo",
            model_version="0.1.0",
        )
        det = Detection(
            class_id=2,
            class_name="car",
            confidence=0.91,
            bounding_box=bbox or BBox(0.2, 0.3, 0.5, 0.8),
            camera_id=camera_id,
            timestamp=ts,
            track_id=track_id,
        )
        return self.builder.build_event(
            event_type="incident.candidate",
            source=source,
            detections=[det],
            severity="high",
            attributes={
                "incident_kind": "possible_collision",
                "trigger_rule": "vehicle_motion_risk_v1",
                "review_status": "pending",
            },
            event_time=ts,
        )

    def test_buffer_insertion_and_nearest_timestamp_retrieval(self) -> None:
        """Buffer returns the frame closest to target_time within max_delta."""
        buf = FrameRingBuffer(BufferConfig(max_frames_per_camera=10, max_timestamp_delta_seconds=1.5))
        buf.push(self._make_frame(frame_number=0, offset_seconds=0.0))
        buf.push(self._make_frame(frame_number=1, offset_seconds=1.0))
        buf.push(self._make_frame(frame_number=2, offset_seconds=2.0))

        matched = buf.get_frame_near("CAM-FRONT", self.t0 + timedelta(seconds=1.2))
        self.assertIsNotNone(matched)
        assert matched is not None
        self.assertEqual(matched.frame_number, 1)

        # Too far from any frame
        far = buf.get_frame_near("CAM-FRONT", self.t0 + timedelta(seconds=10.0))
        self.assertIsNone(far)

    def test_buffer_per_camera_isolation(self) -> None:
        """Frames from CAM-FRONT and CAM-REAR are stored and cleared independently."""
        buf = FrameRingBuffer()
        buf.push(self._make_frame(camera_id="CAM-FRONT", frame_number=0))
        buf.push(self._make_frame(camera_id="CAM-REAR", frame_number=0))

        self.assertEqual(buf.frame_count("CAM-FRONT"), 1)
        self.assertEqual(buf.frame_count("CAM-REAR"), 1)
        self.assertEqual(buf.frame_count(), 2)

        buf.clear("CAM-FRONT")
        self.assertEqual(buf.frame_count("CAM-FRONT"), 0)
        self.assertEqual(buf.frame_count("CAM-REAR"), 1)

    def test_buffer_eviction_by_count_and_age(self) -> None:
        """Ring buffer enforces max_frames_per_camera and max_age_seconds."""
        buf = FrameRingBuffer(BufferConfig(max_frames_per_camera=3, max_age_seconds=5.0))
        for i in range(5):
            buf.push(self._make_frame(frame_number=i, offset_seconds=float(i)))

        # Only last 3 frames remain (2, 3, 4)
        self.assertEqual(buf.frame_count("CAM-FRONT"), 3)
        self.assertIsNone(buf.get_frame_near("CAM-FRONT", self.t0, max_delta_seconds=0.5))

        # Pushing a frame at t0 + 10s evicts frames older than 5s
        buf.push(self._make_frame(frame_number=10, offset_seconds=10.0))
        self.assertEqual(buf.frame_count("CAM-FRONT"), 1)

    def test_valid_incident_trigger_and_crop_coordinate_correctness(self) -> None:
        """Valid incident.candidate trigger extracts exact pixel crop and preserves metadata."""
        buf = FrameRingBuffer()
        controller = IncidentTriggerController(frame_buffer=buf)

        # Create 100x200 frame where region x=[40:100], y=[30:80] (norm: 0.2..0.5, 0.3..0.8)
        # has a distinct BGR value [42, 99, 211]
        frame = self._make_frame(camera_id="CAM-FRONT", frame_number=7, width=200, height=100)
        frame.image[30:80, 40:100] = [42, 99, 211]
        buf.push(frame)

        trigger_event = self._make_incident_event(
            camera_id="CAM-FRONT",
            offset_seconds=0.1,
            bbox=BBox(0.2, 0.3, 0.5, 0.8),
            track_id="track-front-00012",
        )

        crops = controller.handle_trigger(trigger_event)
        self.assertEqual(len(crops), 1)
        crop = crops[0]

        self.assertEqual(crop.related_event_id, trigger_event["event_id"])
        self.assertEqual(crop.camera_id, "CAM-FRONT")
        self.assertEqual(crop.track_id, "track-front-00012")
        self.assertEqual(crop.class_name, "car")
        self.assertEqual(crop.crop_image.shape, (50, 60, 3))
        self.assertTrue(np.all(crop.crop_image == np.array([42, 99, 211], dtype=np.uint8)))
        self.assertEqual(crop.pixel_bbox, BBox(40.0, 30.0, 100.0, 80.0))
        self.assertEqual(controller.pending_crop_count, 1)

    def test_missing_frame_for_trigger_returns_empty(self) -> None:
        """Trigger arriving when no matching frame is buffered returns [] safely."""
        buf = FrameRingBuffer(BufferConfig(max_timestamp_delta_seconds=1.0))
        controller = IncidentTriggerController(frame_buffer=buf)

        # Buffer has CAM-REAR only, trigger is for CAM-FRONT
        buf.push(self._make_frame(camera_id="CAM-REAR", offset_seconds=0.0))
        trigger_event = self._make_incident_event(camera_id="CAM-FRONT", offset_seconds=0.0)
        self.assertEqual(controller.handle_trigger(trigger_event), [])

    def test_invalid_or_out_of_frame_bbox_handled_safely(self) -> None:
        """Detections with missing or invalid/non-positive bboxes are skipped safely."""
        buf = FrameRingBuffer()
        controller = IncidentTriggerController(frame_buffer=buf)
        buf.push(self._make_frame(camera_id="CAM-FRONT", offset_seconds=0.0))

        # Construct valid event, then mutate bbox to invalid/missing cases
        valid_event = self._make_incident_event(camera_id="CAM-FRONT", offset_seconds=0.0)

        # Case 1: bbox is None
        ev_no_bbox = copy.deepcopy(valid_event)
        ev_no_bbox["detections"][0]["bbox"] = None
        self.assertEqual(controller.handle_trigger(ev_no_bbox), [])

        # Case 2: out-of-frame pixel bbox (rejected by validator or zero area after clip)
        ev_bad_bbox = copy.deepcopy(valid_event)
        ev_bad_bbox["detections"][0]["bbox"] = {
            "x": 500.0,
            "y": 500.0,
            "width": 10.0,
            "height": 10.0,
            "coordinate_space": "pixel_frame",
        }
        self.assertEqual(controller.handle_trigger(ev_bad_bbox), [])

    def test_invalid_and_non_trigger_events_rejected_safely(self) -> None:
        """Non-incident events and malformed payloads do not wake ALPR crop capture."""
        buf = FrameRingBuffer()
        controller = IncidentTriggerController(frame_buffer=buf)
        buf.push(self._make_frame(camera_id="CAM-FRONT", offset_seconds=0.0))

        # Malformed event
        self.assertEqual(controller.handle_trigger({"not": "valid"}), [])

        # Valid road.pothole.detected event is NOT an ALPR trigger
        det = Detection(0, "pothole", 0.9, BBox(0.1, 0.5, 0.3, 0.7), "CAM-FRONT", self.t0)
        pothole_event = self.builder.build_event(
            event_type="road.pothole.detected",
            source=SourceInfo("CAM-FRONT", "road_defect", "road-defect-yolo", "0.1.0"),
            detections=[det],
            severity="medium",
            event_time=self.t0,
        )
        self.assertEqual(controller.handle_trigger(pothole_event), [])
        self.assertEqual(controller.pending_crop_count, 0)

    def test_crop_cleanup_and_retention_limits(self) -> None:
        """Verify bounded crop queue, pop_pending_crops, prune_expired_crops, and clear_crops."""
        cfg = BufferConfig(max_frames_per_camera=10, max_age_seconds=5.0, max_retained_crops=2)
        buf = FrameRingBuffer(cfg)
        controller = IncidentTriggerController(frame_buffer=buf, config=cfg)
        buf.push(self._make_frame(camera_id="CAM-FRONT", offset_seconds=0.0))

        for _ in range(3):
            ev = self._make_incident_event(camera_id="CAM-FRONT", offset_seconds=0.0)
            controller.handle_trigger(ev)

        # Bounded at max_retained_crops=2
        self.assertEqual(controller.pending_crop_count, 2)

        # Prune after 10 seconds removes expired crops
        pruned = controller.prune_expired_crops(
            reference_time=datetime.now(timezone.utc) + timedelta(seconds=10)
        )
        self.assertEqual(pruned, 2)
        self.assertEqual(controller.pending_crop_count, 0)

        # Pop drains queue
        ev = self._make_incident_event(camera_id="CAM-FRONT", offset_seconds=0.0)
        controller.handle_trigger(ev)
        popped = controller.pop_pending_crops()
        self.assertEqual(len(popped), 1)
        self.assertEqual(controller.pending_crop_count, 0)

        # clear_crops empties queue
        controller.handle_trigger(ev)
        controller.clear_crops()
        self.assertEqual(controller.pending_crop_count, 0)


if __name__ == "__main__":
    unittest.main()
