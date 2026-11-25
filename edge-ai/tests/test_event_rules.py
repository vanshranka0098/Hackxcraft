"""
Unit Tests for EventRuleEngine and Cooldown Suppression.
"""

import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

_EVENT_GEN_DIR = str(Path(__file__).resolve().parent.parent / "event-generator")
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

from builder import DeviceInfo, EventBuilder, LocationInfo
from common.bbox import BBox
from common.types import Detection
from rules import ClassRuleConfig, EventRuleEngine, RuleEngineConfig
from validator import is_valid_event


class TestEventRuleEngine(unittest.TestCase):
    """Test suite for EventRuleEngine filtering, cooldowns, and event emission."""

    def setUp(self) -> None:
        self.builder = EventBuilder(
            device=DeviceInfo(device_id="BUS-202-EDGE-01", bus_id="BUS-202")
        )
        self.rules = {
            "pothole": ClassRuleConfig(
                event_type="road.pothole.detected",
                module="road_defect",
                min_confidence=0.70,
                cooldown_seconds=10.0,
                severity="medium",
                model_name="road-defect-yolo",
            ),
            "damaged_signboard": ClassRuleConfig(
                event_type="infrastructure.signboard.damaged",
                module="infrastructure",
                min_confidence=0.75,
                cooldown_seconds=15.0,
                severity="low",
                model_name="infra-yolo",
            ),
        }
        self.engine = EventRuleEngine(
            event_builder=self.builder,
            class_rules=self.rules,
        )
        self.t0 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)

    def _make_det(
        self,
        class_name: str = "pothole",
        confidence: float = 0.88,
        camera_id: str = "CAM-FRONT",
        track_id: str | None = "track-front-00001",
        timestamp: datetime | None = None,
    ) -> Detection:
        return Detection(
            class_id=0,
            class_name=class_name,
            confidence=confidence,
            bounding_box=BBox(0.2, 0.5, 0.35, 0.65),
            camera_id=camera_id,
            timestamp=timestamp or self.t0,
            track_id=track_id,
        )

    def test_emit_valid_event_for_supported_detection(self) -> None:
        """Supported high-confidence detection emits a contract-compliant event."""
        det = self._make_det(class_name="pothole", confidence=0.88)
        loc = LocationInfo(latitude=21.1702, longitude=72.8311)

        events = self.engine.evaluate([det], location=loc)
        self.assertEqual(len(events), 1)
        event = events[0]
        self.assertEqual(event["event_type"], "road.pothole.detected")
        self.assertEqual(event["severity"], "medium")
        self.assertEqual(event["detections"][0]["track_id"], "track-front-00001")
        self.assertTrue(is_valid_event(event)[0])

    def test_reject_low_confidence_detection(self) -> None:
        """Detections below min_confidence must not emit events."""
        low_det = self._make_det(class_name="pothole", confidence=0.69)
        events = self.engine.evaluate([low_det])
        self.assertEqual(events, [])

    def test_reject_unsupported_class(self) -> None:
        """Detections for classes not in class_rules must not emit events."""
        unsupported = self._make_det(class_name="bicycle", confidence=0.95)
        events = self.engine.evaluate([unsupported])
        self.assertEqual(events, [])

    def test_duplicate_suppression_and_expiry_after_cooldown(self) -> None:
        """Same tracked object is suppressed during cooldown and allowed after expiry."""
        # t0: emitted
        ev1 = self.engine.evaluate([self._make_det(timestamp=self.t0)])
        self.assertEqual(len(ev1), 1)

        # t0 + 5s (< 10s cooldown): suppressed
        ev2 = self.engine.evaluate(
            [self._make_det(timestamp=self.t0 + timedelta(seconds=5))]
        )
        self.assertEqual(ev2, [])

        # t0 + 10s (== 10s cooldown): allowed
        ev3 = self.engine.evaluate(
            [self._make_det(timestamp=self.t0 + timedelta(seconds=10))]
        )
        self.assertEqual(len(ev3), 1)

    def test_independent_cooldown_per_camera(self) -> None:
        """Cooldown on CAM-FRONT does not suppress CAM-REAR even with same track_id."""
        det_front = self._make_det(camera_id="CAM-FRONT", track_id="track-00001")
        det_rear = self._make_det(camera_id="CAM-REAR", track_id="track-00001")

        self.assertEqual(len(self.engine.evaluate([det_front])), 1)
        self.assertEqual(len(self.engine.evaluate([det_rear])), 1)

    def test_empty_detections_returns_empty_list(self) -> None:
        """Empty detection sequence returns empty list without error."""
        self.assertEqual(self.engine.evaluate([]), [])

    def test_missing_track_id_handled_safely(self) -> None:
        """
        Untracked detections (track_id=None) never invent a track_id.
        With require_track_id=False, they emit with track_id=None and respect class cooldown.
        With require_track_id=True, they are safely skipped.
        """
        untracked = self._make_det(track_id=None, timestamp=self.t0)
        events = self.engine.evaluate([untracked])
        self.assertEqual(len(events), 1)
        self.assertIsNone(events[0]["detections"][0]["track_id"])

        # Duplicate untracked within cooldown is suppressed
        untracked_soon = self._make_det(
            track_id=None, timestamp=self.t0 + timedelta(seconds=2)
        )
        self.assertEqual(self.engine.evaluate([untracked_soon]), [])

        # Strict mode: require_track_id=True skips untracked detections
        strict_engine = EventRuleEngine(
            event_builder=self.builder,
            class_rules=self.rules,
            config=RuleEngineConfig(require_track_id=True),
        )
        self.assertEqual(strict_engine.evaluate([untracked]), [])

    def test_reset_clears_cooldown_state(self) -> None:
        """reset() clears cooldown state either for a single camera or all cameras."""
        det_front = self._make_det(camera_id="CAM-FRONT", timestamp=self.t0)
        det_rear = self._make_det(camera_id="CAM-REAR", timestamp=self.t0)

        self.engine.evaluate([det_front, det_rear])

        # Reset only CAM-FRONT
        self.engine.reset(camera_id="CAM-FRONT")

        t1 = self.t0 + timedelta(seconds=2)
        self.assertEqual(len(self.engine.evaluate([self._make_det(camera_id="CAM-FRONT", timestamp=t1)])), 1)
        self.assertEqual(len(self.engine.evaluate([self._make_det(camera_id="CAM-REAR", timestamp=t1)])), 0)

        # Global reset allows CAM-REAR immediately
        self.engine.reset()
        self.assertEqual(len(self.engine.evaluate([self._make_det(camera_id="CAM-REAR", timestamp=t1)])), 1)


if __name__ == "__main__":
    unittest.main()
