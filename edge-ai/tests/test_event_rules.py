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
from rules import (
    ClassRuleConfig,
    EventRuleEngine,
    RoadDefectSeverityConfig,
    RuleEngineConfig,
    TrafficBehaviorConfig,
    assess_road_defect_severity,
)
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


class TestTrafficBehavioralRules(unittest.TestCase):
    """Test suite for Milestone 6.1 traffic behavioral intelligence in EventRuleEngine."""

    def setUp(self) -> None:
        self.builder = EventBuilder(
            device=DeviceInfo(device_id="BUS-202-EDGE-01", bus_id="BUS-202")
        )
        self.t0 = datetime(2026, 4, 1, 10, 0, 0, tzinfo=timezone.utc)

    def _det(
        self,
        class_name: str,
        track_id: int | str | None,
        timestamp: datetime,
        camera_id: str = "CAM-FRONT",
        confidence: float = 0.90,
        bbox: BBox | None = None,
    ) -> Detection:
        class_ids = {
            "pedestrian": 0,
            "car": 2,
            "motorcycle": 3,
            "bus": 5,
            "truck": 7,
            "pothole": 100,
        }
        return Detection(
            class_id=class_ids[class_name],
            class_name=class_name,
            confidence=confidence,
            bounding_box=bbox or BBox(0.1, 0.1, 0.2, 0.2),
            camera_id=camera_id,
            timestamp=timestamp,
            track_id=str(track_id) if track_id is not None else None,
        )

    def test_vehicle_count_summary_aggregates_unique_tracks_per_window(self) -> None:
        """All 5 traffic classes are accepted; vehicle counts aggregate unique track_ids per window."""
        engine = EventRuleEngine(
            event_builder=self.builder,
            traffic_config=TrafficBehaviorConfig(
                vehicle_count_window_seconds=10.0,
                congestion_min_vehicles_per_frame=10,
                incident_min_overlap_frames=10,
            ),
        )

        # Frame 1 at t0: no summary emitted yet
        ev1 = engine.evaluate(
            [
                self._det("car", 1, self.t0, bbox=BBox(0.05, 0.1, 0.15, 0.2)),
                self._det("motorcycle", 2, self.t0, bbox=BBox(0.25, 0.1, 0.35, 0.2)),
                self._det("pedestrian", 3, self.t0, bbox=BBox(0.45, 0.1, 0.50, 0.2)),
            ]
        )
        self.assertEqual(ev1, [])

        # Frame 2 at t0+5s: repeated track_id=1 must not double-count; bus & truck added
        ev2 = engine.evaluate(
            [
                self._det("car", 1, self.t0 + timedelta(seconds=5), bbox=BBox(0.06, 0.1, 0.16, 0.2)),
                self._det("bus", 4, self.t0 + timedelta(seconds=5), bbox=BBox(0.60, 0.1, 0.75, 0.3)),
                self._det("truck", 5, self.t0 + timedelta(seconds=5), bbox=BBox(0.80, 0.1, 0.95, 0.3)),
            ]
        )
        self.assertEqual(ev2, [])

        # Frame 3 at t0+11s: window elapsed -> emits summary for [t0, t0+11s)
        ev3 = engine.evaluate(
            [self._det("car", 6, self.t0 + timedelta(seconds=11), bbox=BBox(0.1, 0.5, 0.2, 0.6))]
        )
        self.assertEqual(len(ev3), 1)
        summary = ev3[0]
        self.assertEqual(summary["event_type"], "traffic.vehicle_count.summary")
        self.assertTrue(is_valid_event(summary))
        attrs = summary["attributes"]
        self.assertEqual(attrs["total_vehicles"], 4)
        self.assertEqual(
            attrs["counts_by_class"],
            {"car": 1, "motorcycle": 1, "bus": 1, "truck": 1},
        )
        self.assertEqual(attrs["window_seconds"], 10.0)

    def test_per_camera_isolation(self) -> None:
        """Traffic behavioral state is isolated per camera_id."""
        engine = EventRuleEngine(
            event_builder=self.builder,
            traffic_config=TrafficBehaviorConfig(
                vehicle_count_window_seconds=10.0,
                congestion_min_vehicles_per_frame=10,
            ),
        )
        engine.evaluate([self._det("car", 1, self.t0, camera_id="CAM-FRONT")])
        engine.evaluate([self._det("bus", 2, self.t0 + timedelta(seconds=2), camera_id="CAM-REAR")])

        # Advance only CAM-FRONT past 10s -> only CAM-FRONT emits summary
        events = engine.evaluate(
            [self._det("car", 3, self.t0 + timedelta(seconds=11), camera_id="CAM-FRONT")]
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["source"]["camera_id"], "CAM-FRONT")
        self.assertEqual(events[0]["attributes"]["total_vehicles"], 1)

    def test_congestion_requires_sustained_multi_frame_observation_and_cooldown(self) -> None:
        """traffic.congestion.possible requires >= congestion_min_frames and respects cooldown."""
        engine = EventRuleEngine(
            event_builder=self.builder,
            traffic_config=TrafficBehaviorConfig(
                vehicle_count_window_seconds=120.0,
                congestion_min_frames=3,
                congestion_min_vehicles_per_frame=4,
                congestion_min_area_occupancy=0.20,
                congestion_cooldown_seconds=30.0,
                incident_min_overlap_frames=10,
            ),
        )
        vehicles_bboxes = [
            BBox(0.05, 0.1, 0.30, 0.4),
            BBox(0.32, 0.1, 0.57, 0.4),
            BBox(0.60, 0.1, 0.85, 0.4),
            BBox(0.05, 0.5, 0.30, 0.8),
        ]

        for frame_idx in range(2):
            ts = self.t0 + timedelta(seconds=frame_idx)
            dets = [self._det("car", idx + 1, ts, bbox=b) for idx, b in enumerate(vehicles_bboxes)]
            self.assertEqual(engine.evaluate(dets), [])

        # Frame 3 triggers congestion
        ts3 = self.t0 + timedelta(seconds=2)
        events = engine.evaluate(
            [self._det("car", idx + 1, ts3, bbox=b) for idx, b in enumerate(vehicles_bboxes)]
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "traffic.congestion.possible")
        self.assertTrue(is_valid_event(events[0]))

        # Frame 4 within cooldown is suppressed
        ts4 = self.t0 + timedelta(seconds=3)
        self.assertEqual(
            engine.evaluate(
                [self._det("car", idx + 1, ts4, bbox=b) for idx, b in enumerate(vehicles_bboxes)]
            ),
            [],
        )

    def test_missing_track_id_and_empty_detections(self) -> None:
        """Detections without track_id are skipped safely and empty input emits nothing."""
        engine = EventRuleEngine(
            event_builder=self.builder,
            traffic_config=TrafficBehaviorConfig(vehicle_count_window_seconds=5.0),
        )
        self.assertEqual(engine.evaluate([]), [])
        self.assertEqual(engine.evaluate([self._det("car", None, self.t0)]), [])
        self.assertEqual(
            engine.evaluate([self._det("car", None, self.t0 + timedelta(seconds=6))]),
            [],
        )

    def test_pedestrian_crossing_risk_requires_configured_zone(self) -> None:
        """safety.pedestrian_crossing_risk emits only when crossing_zones is configured."""
        ped_box = BBox(0.40, 0.40, 0.48, 0.55)
        car_box = BBox(0.44, 0.42, 0.60, 0.56)

        # Unconfigured camera -> no crossing risk emitted
        unconfigured = EventRuleEngine(
            event_builder=self.builder,
            traffic_config=TrafficBehaviorConfig(
                vehicle_count_window_seconds=120.0,
                incident_min_overlap_frames=10,
            ),
        )
        for idx in range(3):
            ts = self.t0 + timedelta(seconds=idx)
            evs = unconfigured.evaluate(
                [
                    self._det("pedestrian", 1, ts, bbox=ped_box),
                    self._det("car", 2, ts, bbox=car_box),
                ]
            )
            self.assertEqual(
                [e for e in evs if e["event_type"] == "safety.pedestrian_crossing_risk"],
                [],
            )

        # Configured crossing zone -> emits after crossing_min_interaction_frames
        configured = EventRuleEngine(
            event_builder=self.builder,
            traffic_config=TrafficBehaviorConfig(
                vehicle_count_window_seconds=120.0,
                crossing_zones={"CAM-FRONT": BBox(0.35, 0.35, 0.65, 0.65)},
                crossing_min_interaction_frames=2,
                incident_min_overlap_frames=10,
            ),
        )
        self.assertEqual(
            configured.evaluate(
                [
                    self._det("pedestrian", 1, self.t0, bbox=ped_box),
                    self._det("car", 2, self.t0, bbox=car_box),
                ]
            ),
            [],
        )
        ev2 = configured.evaluate(
            [
                self._det("pedestrian", 1, self.t0 + timedelta(seconds=1), bbox=ped_box),
                self._det("car", 2, self.t0 + timedelta(seconds=1), bbox=car_box),
            ]
        )
        self.assertEqual(len(ev2), 1)
        self.assertEqual(ev2[0]["event_type"], "safety.pedestrian_crossing_risk")
        self.assertTrue(is_valid_event(ev2[0]))

    def test_incident_candidate_requires_sustained_multi_frame_overlap(self) -> None:
        """incident.candidate requires >= 3 frames of high-IoU overlap between distinct tracks."""
        engine = EventRuleEngine(
            event_builder=self.builder,
            traffic_config=TrafficBehaviorConfig(
                vehicle_count_window_seconds=120.0,
                incident_min_overlap_frames=3,
                incident_min_iou=0.40,
            ),
        )
        box_a = BBox(0.20, 0.20, 0.45, 0.45)
        box_b = BBox(0.22, 0.22, 0.47, 0.47)

        # Frames 1 & 2 -> insufficient evidence
        for idx in range(2):
            ts = self.t0 + timedelta(seconds=idx)
            self.assertEqual(
                engine.evaluate(
                    [
                        self._det("car", 10, ts, bbox=box_a),
                        self._det("truck", 11, ts, bbox=box_b),
                    ]
                ),
                [],
            )

        # Frame 3 -> emits incident.candidate
        ts3 = self.t0 + timedelta(seconds=2)
        events = engine.evaluate(
            [
                self._det("car", 10, ts3, bbox=box_a),
                self._det("truck", 11, ts3, bbox=box_b),
            ]
        )
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "incident.candidate")
        self.assertTrue(is_valid_event(events[0]))

    def test_existing_road_defect_rules_preserved(self) -> None:
        """Road-defect rules continue to work alongside traffic behavioral evaluation."""
        engine = EventRuleEngine(event_builder=self.builder)
        events = engine.evaluate([self._det("pothole", 99, self.t0)])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "road.pothole.detected")
        self.assertTrue(is_valid_event(events[0])[0])


class TestRoadDefectSeverityIntelligence(unittest.TestCase):
    """Test suite for Milestone 6.2 road-defect severity assessment."""

    def setUp(self) -> None:
        self.builder = EventBuilder(
            device=DeviceInfo(device_id="BUS-202-EDGE-01", bus_id="BUS-202")
        )
        self.t0 = datetime(2026, 4, 1, 12, 0, 0, tzinfo=timezone.utc)

    def _det(
        self,
        class_name: str,
        confidence: float,
        bbox: BBox,
        track_id: str = "t-1",
    ) -> Detection:
        return Detection(
            class_id=0,
            class_name=class_name,
            confidence=confidence,
            bounding_box=bbox,
            camera_id="CAM-FRONT",
            timestamp=self.t0,
            track_id=track_id,
        )

    def test_small_and_large_normalized_bboxes_for_pothole(self) -> None:
        """Small pothole yields low severity; large pothole yields critical severity."""
        engine = EventRuleEngine(event_builder=self.builder)

        small = self._det("pothole", 0.90, BBox(0.10, 0.10, 0.15, 0.15), track_id="p-small")
        ev_small = engine.evaluate([small])
        self.assertEqual(len(ev_small), 1)
        self.assertEqual(ev_small[0]["severity"], "low")
        self.assertEqual(ev_small[0]["confidence"], 0.90)
        self.assertTrue(is_valid_event(ev_small[0])[0])

        large = self._det("pothole", 0.92, BBox(0.10, 0.10, 0.50, 0.50), track_id="p-large")
        ev_large = engine.evaluate([large])
        self.assertEqual(len(ev_large), 1)
        self.assertEqual(ev_large[0]["severity"], "critical")
        self.assertEqual(ev_large[0]["confidence"], 0.92)
        meta = ev_large[0]["attributes"]["severity_assessment"]
        self.assertFalse(meta["calibrated_dimensions"])
        self.assertEqual(meta["assigned_severity"], "critical")
        self.assertIn("rationale", meta)

    def test_separate_thresholds_for_potholes_and_cracks(self) -> None:
        """Same normalized area (0.025) is medium for pothole but low for crack classes."""
        engine = EventRuleEngine(event_builder=self.builder)
        # 0.25 * 0.10 = 0.025 area
        box = BBox(0.10, 0.10, 0.35, 0.20)
        pothole_ev = engine.evaluate([self._det("pothole", 0.85, box, track_id="p1")])[0]
        crack_ev = engine.evaluate([self._det("longitudinal_crack", 0.85, box, track_id="c1")])[0]

        self.assertEqual(pothole_ev["severity"], "medium")
        self.assertEqual(crack_ev["severity"], "low")
        self.assertEqual(
            pothole_ev["attributes"]["severity_assessment"]["threshold_profile"],
            "pothole",
        )
        self.assertEqual(
            crack_ev["attributes"]["severity_assessment"]["threshold_profile"],
            "crack",
        )

    def test_low_confidence_caps_severity_while_preserving_confidence(self) -> None:
        """Low-confidence detection (< 0.60) cannot escalate to high/critical."""
        engine = EventRuleEngine(event_builder=self.builder)
        # alligator_crack has min_confidence=0.50; area=0.25 (>= critical 0.20)
        low_conf_crack = self._det(
            "alligator_crack",
            0.55,
            BBox(0.10, 0.10, 0.60, 0.60),
            track_id="c-low",
        )
        ev = engine.evaluate([low_conf_crack])[0]
        self.assertEqual(ev["severity"], "medium")
        self.assertEqual(ev["confidence"], 0.55)
        self.assertTrue(ev["attributes"]["severity_assessment"]["confidence_capped"])

    def test_boundary_threshold_values(self) -> None:
        """Exact boundary areas map deterministically to expected severity tiers."""
        # Pothole boundaries: 0.015 (medium), 0.050 (high), 0.120 (critical)
        self.assertEqual(
            assess_road_defect_severity("pothole", 0.90, BBox(0.0, 0.0, 0.15, 0.10)).severity,
            "medium",
        )
        self.assertEqual(
            assess_road_defect_severity("pothole", 0.90, BBox(0.0, 0.0, 0.25, 0.20)).severity,
            "high",
        )
        self.assertEqual(
            assess_road_defect_severity("pothole", 0.90, BBox(0.0, 0.0, 0.40, 0.30)).severity,
            "critical",
        )
        # Crack boundaries: 0.030 (medium), 0.090 (high), 0.200 (critical)
        self.assertEqual(
            assess_road_defect_severity("transverse_crack", 0.90, BBox(0.0, 0.0, 0.30, 0.10)).severity,
            "medium",
        )
        self.assertEqual(
            assess_road_defect_severity("transverse_crack", 0.90, BBox(0.0, 0.0, 0.30, 0.30)).severity,
            "high",
        )
        self.assertEqual(
            assess_road_defect_severity("transverse_crack", 0.90, BBox(0.0, 0.0, 0.50, 0.40)).severity,
            "critical",
        )

    def test_invalid_or_missing_bounding_boxes_fallback_safely(self) -> None:
        """Missing, zero-area, negative, or unnormalized bboxes fall back to default_severity."""
        missing = assess_road_defect_severity("pothole", 0.90, None, default_severity="medium")
        self.assertEqual(missing.severity, "medium")
        self.assertEqual(missing.rationale, "missing_or_invalid_bbox_fallback")

        zero_area = assess_road_defect_severity(
            "pothole", 0.90, BBox(0.2, 0.2, 0.2, 0.2), default_severity="medium"
        )
        self.assertEqual(zero_area.severity, "medium")
        self.assertEqual(zero_area.rationale, "zero_area_bbox_fallback")

        unnorm = assess_road_defect_severity(
            "pothole", 0.90, BBox(10.0, 10.0, 200.0, 200.0), default_severity="medium"
        )
        self.assertEqual(unnorm.severity, "medium")
        self.assertEqual(unnorm.rationale, "unnormalized_bbox_without_frame_dims_fallback")

        # Providing frame dimensions normalizes pixel coordinates cleanly (190*190 / (1000*1000) = 0.0361 -> medium)
        normed = assess_road_defect_severity(
            "pothole",
            0.90,
            BBox(10.0, 10.0, 200.0, 200.0),
            default_severity="low",
            frame_width=1000.0,
            frame_height=1000.0,
        )
        self.assertEqual(normed.severity, "medium")
        self.assertAlmostEqual(normed.normalized_area or 0.0, 0.0361, places=4)

    def test_backward_compatibility_when_disabled_and_non_road_classes(self) -> None:
        """Disabling RoadDefectSeverityConfig or evaluating infrastructure keeps static severity."""
        disabled_engine = EventRuleEngine(
            event_builder=self.builder,
            road_severity_config=RoadDefectSeverityConfig(enabled=False),
        )
        ev = disabled_engine.evaluate(
            [self._det("pothole", 0.95, BBox(0.0, 0.0, 0.8, 0.8), track_id="p-dis")]
        )[0]
        self.assertEqual(ev["severity"], "medium")
        self.assertIsNone(ev.get("attributes"))

        infra_ev = disabled_engine.evaluate(
            [self._det("damaged_signboard", 0.90, BBox(0.0, 0.0, 0.8, 0.8), track_id="i-1")]
        )[0]
        self.assertEqual(infra_ev["severity"], "medium")

    def test_invalid_road_defect_severity_config_raises(self) -> None:
        """Invalid RoadDefectSeverityConfig thresholds or caps raise ValueError."""
        with self.assertRaises(ValueError):
            RoadDefectSeverityConfig(low_confidence_cap=-0.1)
        with self.assertRaises(ValueError):
            RoadDefectSeverityConfig(low_confidence_cap=1.1)
        with self.assertRaises(ValueError):
            RoadDefectSeverityConfig(pothole_medium_area=0.06, pothole_high_area=0.05)
        with self.assertRaises(ValueError):
            RoadDefectSeverityConfig(crack_high_area=0.25, crack_critical_area=0.20)
        with self.assertRaises(ValueError):
            RoadDefectSeverityConfig(other_medium_area=0.0)


class TestTrafficStateHardening(unittest.TestCase):
    """Regression tests for Milestone 6.5 cooldown pruning and empty-frame state decay."""

    def setUp(self) -> None:
        self.builder = EventBuilder(
            device=DeviceInfo(device_id="BUS-202-EDGE-01", bus_id="BUS-202")
        )
        self.t0 = datetime(2026, 4, 1, 10, 0, 0, tzinfo=timezone.utc)

    def _det(self, class_name: str, track_id: str, ts: datetime, bbox: BBox, cam: str = "CAM-FRONT") -> Detection:
        return Detection(
            class_id=2,
            class_name=class_name,
            confidence=0.90,
            bounding_box=bbox,
            camera_id=cam,
            timestamp=ts,
            track_id=track_id,
        )

    def test_long_running_cooldown_pruning_keeps_memory_bounded(self) -> None:
        """Expired crossing and incident cooldown entries are pruned while active ones remain."""
        engine = EventRuleEngine(
            event_builder=self.builder,
            traffic_config=TrafficBehaviorConfig(
                vehicle_count_window_seconds=3600.0,
                crossing_zones={"CAM-FRONT": BBox(0.0, 0.0, 1.0, 1.0)},
                crossing_min_interaction_frames=2,
                crossing_risk_cooldown_seconds=10.0,
                incident_min_overlap_frames=2,
                incident_min_iou=0.40,
                incident_cooldown_seconds=10.0,
                congestion_min_vehicles_per_frame=99,
            ),
        )
        box = BBox(0.2, 0.2, 0.5, 0.5)
        # Trigger 50 distinct pairs over 500 seconds (10s apart)
        for idx in range(50):
            ts_a = self.t0 + timedelta(seconds=idx * 10)
            ts_b = ts_a + timedelta(seconds=1)
            for ts in (ts_a, ts_b):
                engine.evaluate(
                    [
                        self._det("pedestrian", f"p-{idx}", ts, box),
                        self._det("car", f"c-{idx}", ts, box),
                    ]
                )

        state = engine._traffic_states["CAM-FRONT"]
        # Expired cooldowns from earlier iterations must be pruned
        self.assertLessEqual(len(state.crossing_pair_cooldowns), 2)
        self.assertLessEqual(len(state.incident_pair_cooldowns), 2)

    def test_empty_frame_decays_streaks_and_flushes_elapsed_window(self) -> None:
        """Empty frames with camera_id reset congestion streaks and flush elapsed count windows."""
        engine = EventRuleEngine(
            event_builder=self.builder,
            traffic_config=TrafficBehaviorConfig(
                vehicle_count_window_seconds=10.0,
                congestion_min_frames=3,
                congestion_min_vehicles_per_frame=2,
                incident_min_overlap_frames=10,
            ),
        )
        # 2 consecutive congested frames on CAM-FRONT + 1 vehicle on CAM-REAR
        for sec in (0, 1):
            ts = self.t0 + timedelta(seconds=sec)
            engine.evaluate(
                [
                    self._det("car", "c1", ts, BBox(0.1, 0.1, 0.2, 0.2), cam="CAM-FRONT"),
                    self._det("car", "c2", ts, BBox(0.3, 0.1, 0.4, 0.2), cam="CAM-FRONT"),
                ]
            )
        engine.evaluate([self._det("bus", "b1", self.t0, BBox(0.1, 0.1, 0.3, 0.3), cam="CAM-REAR")])
        self.assertEqual(engine._traffic_states["CAM-FRONT"].consecutive_congestion_frames, 2)

        # Empty frame on CAM-FRONT at t0+11s decays congestion streak and flushes CAM-FRONT summary
        flushed = engine.evaluate([], camera_id="CAM-FRONT", frame_time=self.t0 + timedelta(seconds=11))
        self.assertEqual(len(flushed), 1)
        self.assertEqual(flushed[0]["event_type"], "traffic.vehicle_count.summary")
        self.assertEqual(flushed[0]["source"]["camera_id"], "CAM-FRONT")
        self.assertEqual(engine._traffic_states["CAM-FRONT"].consecutive_congestion_frames, 0)
        # CAM-REAR state remains isolated
        self.assertEqual(len(engine._traffic_states["CAM-REAR"].vehicle_tracks_by_class["bus"]), 1)


if __name__ == "__main__":
    unittest.main()
