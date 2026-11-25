"""
Unit Tests for EventBuilder and API Contract v1.0.0 Validator.
"""

import copy
import sys
import unittest
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

# Allow importing from edge-ai/event-generator alongside edge-ai/common
_EVENT_GEN_DIR = str(Path(__file__).resolve().parent.parent / "event-generator")
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

from builder import (
    DeviceInfo,
    EventBuilder,
    EvidenceInfo,
    LocationInfo,
    PrivacyInfo,
    SourceInfo,
)
from common.bbox import BBox
from common.types import Detection
from validator import (
    CONTRACT_VERSION,
    EventValidationError,
    is_valid_event,
    validate_event,
)


class TestEventBuilderAndValidator(unittest.TestCase):
    """Test suite for contract-compliant event generation and validation."""

    def setUp(self) -> None:
        self.device = DeviceInfo(device_id="BUS-999-EDGE-01", bus_id="BUS-999")
        self.builder = EventBuilder(device=self.device)
        self.sample_location = LocationInfo(
            latitude=21.1702,
            longitude=72.8311,
            accuracy_m=6.5,
            speed_kmh=24.2,
            heading_deg=92.0,
        )
        self.sample_time = datetime(2026, 11, 25, 8, 30, 15, 123000, tzinfo=timezone.utc)

    def test_build_valid_road_defect_event(self) -> None:
        """Build and validate a road.pothole.detected event matching API Contract v1.0.0."""
        source = SourceInfo(
            camera_id="CAM-FRONT",
            module="road_defect",
            model_name="road-defect-yolo",
            model_version="0.1.0",
        )
        det = Detection(
            class_id=0,
            class_name="pothole",
            confidence=0.94,
            bounding_box=BBox(0.42, 0.61, 0.58, 0.73),
            camera_id="CAM-FRONT",
            timestamp=self.sample_time,
            detection_id="det-0001",
            track_id="track-front-00088",
        )
        evidence = EvidenceInfo(
            available=True,
            image_ref="local://evidence/2026/11/25/sample-road.jpg",
        )

        event = self.builder.build_event(
            event_type="road.pothole.detected",
            source=source,
            detections=[det],
            severity="medium",
            location=self.sample_location,
            attributes={"road_surface": "asphalt"},
            evidence=evidence,
            event_time=self.sample_time,
        )

        self.assertEqual(event["schema_version"], CONTRACT_VERSION)
        # Verify valid UUID
        uuid.UUID(event["event_id"])
        self.assertEqual(event["event_type"], "road.pothole.detected")
        self.assertEqual(event["event_time"], "2026-11-25T08:30:15.123Z")
        self.assertEqual(event["device"], {"device_id": "BUS-999-EDGE-01", "bus_id": "BUS-999"})
        self.assertEqual(event["confidence"], 0.94)
        self.assertEqual(len(event["detections"]), 1)
        self.assertEqual(event["detections"][0]["bbox"]["coordinate_space"], "normalized_frame")
        self.assertEqual(event["privacy"], {"contains_license_plate": False, "contains_personal_data": False})

        valid, err = is_valid_event(event)
        self.assertTrue(valid, msg=f"Expected valid event, got error: {err}")

    def test_build_valid_traffic_count_event(self) -> None:
        """Build and validate a traffic.vehicle_count.summary event."""
        source = SourceInfo(
            camera_id="CAM-FRONT",
            module="traffic_safety",
            model_name="traffic-yolo",
            model_version="0.1.0",
        )
        event = self.builder.build_event(
            event_type="traffic.vehicle_count.summary",
            source=source,
            detections=[],
            severity="info",
            confidence=0.91,
            location=self.sample_location,
            attributes={
                "window_start": "2026-11-25T08:29:00Z",
                "window_end": "2026-11-25T08:30:00Z",
                "count": 18,
                "vehicle_counts": {"car": 8, "motorcycle": 6, "bus": 1, "truck": 3},
                "measurement_region": "front-camera-line-1",
            },
            event_time=self.sample_time,
        )
        validated = validate_event(event)
        self.assertEqual(validated["event_type"], "traffic.vehicle_count.summary")
        self.assertEqual(validated["detections"], [])

    def test_build_valid_infrastructure_event(self) -> None:
        """Build and validate an infrastructure.signboard.damaged event."""
        source = SourceInfo(
            camera_id="CAM-SIDE-LEFT",
            module="infrastructure",
            model_name="infra-yolo",
            model_version="0.1.0",
        )
        det = Detection(
            class_id=2,
            class_name="damaged_signboard",
            confidence=0.82,
            bounding_box=BBox(100.0, 200.0, 300.0, 400.0),
            camera_id="CAM-SIDE-LEFT",
            timestamp=self.sample_time,
        )
        event = self.builder.build_event(
            event_type="infrastructure.signboard.damaged",
            source=source,
            detections=[det],
            severity="low",
            frame_width=1000.0,
            frame_height=1000.0,
            event_time=self.sample_time,
        )
        bbox = event["detections"][0]["bbox"]
        self.assertAlmostEqual(bbox["x"], 0.1)
        self.assertAlmostEqual(bbox["y"], 0.2)
        self.assertAlmostEqual(bbox["width"], 0.2)
        self.assertAlmostEqual(bbox["height"], 0.2)

    def test_build_valid_alpr_event_uses_synthetic_plate_and_privacy_flags(self) -> None:
        """ALPR event must set privacy flags to True by default and use synthetic fixtures."""
        source = SourceInfo(
            camera_id="CAM-FRONT",
            module="alpr",
            model_name="vigilant-alpr",
            model_version="0.1.0",
        )
        det = Detection(
            class_id=0,
            class_name="license_plate",
            confidence=0.90,
            bounding_box=BBox(0.45, 0.55, 0.55, 0.60),
            camera_id="CAM-FRONT",
            timestamp=self.sample_time,
        )
        related_id = str(uuid.uuid4())
        event = self.builder.build_event(
            event_type="vehicle.plate.read",
            source=source,
            detections=[det],
            severity="high",
            attributes={
                "plate_text": "XX00YY0000",  # Synthetic test fixture
                "plate_detection_confidence": 0.93,
                "ocr_confidence": 0.88,
                "review_status": "unverified",
                "related_event_id": related_id,
            },
            event_time=self.sample_time,
        )
        self.assertTrue(event["privacy"]["contains_license_plate"])
        self.assertTrue(event["privacy"]["contains_personal_data"])

    def test_optional_gps_null_and_partial_fields(self) -> None:
        """Test that unavailable GPS serializes as None and partial GPS validates cleanly."""
        source = SourceInfo("CAM-FRONT", "road_defect", "road-defect-yolo", "0.1.0")
        det = Detection(0, "pothole", 0.85, BBox(0.1, 0.2, 0.3, 0.4), "CAM-FRONT")

        # Case 1: GPS completely unavailable -> location is None
        event_no_gps = self.builder.build_event(
            event_type="road.pothole.detected",
            source=source,
            detections=[det],
            severity="medium",
            location=None,
        )
        self.assertIsNone(event_no_gps["location"])
        self.assertTrue(is_valid_event(event_no_gps)[0])

        # Case 2: GPS with only lat/lon (optional fields None)
        partial_loc = LocationInfo(latitude=23.0225, longitude=72.5714)
        event_partial_gps = self.builder.build_event(
            event_type="road.pothole.detected",
            source=source,
            detections=[det],
            severity="medium",
            location=partial_loc,
        )
        self.assertEqual(event_partial_gps["location"]["latitude"], 23.0225)
        self.assertIsNone(event_partial_gps["location"]["accuracy_m"])
        self.assertTrue(is_valid_event(event_partial_gps)[0])

    def test_non_utc_datetime_converted_to_utc(self) -> None:
        """Non-UTC timezone-aware datetime should be converted to UTC ending in 'Z'."""
        ist = timezone(timedelta(hours=5, minutes=30))
        ist_time = datetime(2026, 11, 25, 14, 0, 0, tzinfo=ist)
        source = SourceInfo("CAM-FRONT", "road_defect", "road-defect-yolo", "0.1.0")
        det = Detection(0, "pothole", 0.85, BBox(0.1, 0.2, 0.3, 0.4), "CAM-FRONT")

        event = self.builder.build_event(
            event_type="road.pothole.detected",
            source=source,
            detections=[det],
            severity="low",
            event_time=ist_time,
        )
        self.assertEqual(event["event_time"], "2026-11-25T08:30:00.000Z")

    def test_missing_required_fields_rejected(self) -> None:
        """Removing any required top-level field must fail validation."""
        source = SourceInfo("CAM-FRONT", "road_defect", "road-defect-yolo", "0.1.0")
        det = Detection(0, "pothole", 0.85, BBox(0.1, 0.2, 0.3, 0.4), "CAM-FRONT")
        base_event = self.builder.build_event(
            event_type="road.pothole.detected",
            source=source,
            detections=[det],
            severity="medium",
        )

        required_fields = [
            "schema_version",
            "event_id",
            "event_type",
            "event_time",
            "device",
            "source",
            "location",
            "severity",
            "confidence",
            "detections",
            "evidence",
            "privacy",
        ]
        for field_name in required_fields:
            broken = copy.deepcopy(base_event)
            del broken[field_name]
            with self.subTest(missing_field=field_name):
                with self.assertRaises(EventValidationError):
                    validate_event(broken)

    def test_invalid_timestamps_rejected(self) -> None:
        """Non-UTC, missing 'Z', or malformed timestamps must be rejected."""
        source = SourceInfo("CAM-FRONT", "road_defect", "road-defect-yolo", "0.1.0")
        det = Detection(0, "pothole", 0.85, BBox(0.1, 0.2, 0.3, 0.4), "CAM-FRONT")
        base_event = self.builder.build_event(
            event_type="road.pothole.detected",
            source=source,
            detections=[det],
            severity="medium",
        )

        bad_timestamps = [
            "2026-11-25T14:00:00+05:30",  # Not UTC Z
            "2026-11-25T14:00:00",        # Naive / no Z
            "not-a-timestampZ",           # Unparseable
            "",                           # Empty
        ]
        for bad_ts in bad_timestamps:
            broken = copy.deepcopy(base_event)
            broken["event_time"] = bad_ts
            with self.subTest(event_time=bad_ts):
                with self.assertRaises(EventValidationError):
                    validate_event(broken)

    def test_invalid_event_types_and_module_mismatch_rejected(self) -> None:
        """Unknown event types or mismatched source.module must fail validation."""
        source_road = SourceInfo("CAM-FRONT", "road_defect", "road-defect-yolo", "0.1.0")
        det = Detection(0, "pothole", 0.85, BBox(0.1, 0.2, 0.3, 0.4), "CAM-FRONT")

        # Unknown event_type in builder
        with self.assertRaises(ValueError):
            self.builder.build_event(
                event_type="road.unknown.event",
                source=source_road,
                detections=[det],
                severity="low",
            )

        # Mismatched module (road_defect event sent with traffic_safety module)
        source_traffic = SourceInfo("CAM-FRONT", "traffic_safety", "traffic-yolo", "0.1.0")
        with self.assertRaises(EventValidationError):
            self.builder.build_event(
                event_type="road.pothole.detected",
                source=source_traffic,
                detections=[det],
                severity="low",
            )

    def test_invalid_payload_values_rejected(self) -> None:
        """Out-of-range coordinates, confidences, UUIDs, and severities must be rejected."""
        source = SourceInfo("CAM-FRONT", "road_defect", "road-defect-yolo", "0.1.0")
        det = Detection(0, "pothole", 0.85, BBox(0.1, 0.2, 0.3, 0.4), "CAM-FRONT")
        base_event = self.builder.build_event(
            event_type="road.pothole.detected",
            source=source,
            detections=[det],
            severity="medium",
            location=self.sample_location,
        )

        # 1. Invalid schema_version
        bad = copy.deepcopy(base_event)
        bad["schema_version"] = "2.0.0"
        with self.assertRaises(EventValidationError):
            validate_event(bad)

        # 2. Invalid UUID
        bad = copy.deepcopy(base_event)
        bad["event_id"] = "not-a-uuid"
        with self.assertRaises(EventValidationError):
            validate_event(bad)

        # 3. Invalid severity
        bad = copy.deepcopy(base_event)
        bad["severity"] = "extreme"
        with self.assertRaises(EventValidationError):
            validate_event(bad)

        # 4. Confidence > 1.0
        bad = copy.deepcopy(base_event)
        bad["confidence"] = 1.5
        with self.assertRaises(EventValidationError):
            validate_event(bad)

        # 5. Latitude > 90
        bad = copy.deepcopy(base_event)
        bad["location"]["latitude"] = 95.0
        with self.assertRaises(EventValidationError):
            validate_event(bad)

        # 6. Heading >= 360
        bad = copy.deepcopy(base_event)
        bad["location"]["heading_deg"] = 360.0
        with self.assertRaises(EventValidationError):
            validate_event(bad)

        # 7. Zero-width bounding box
        bad = copy.deepcopy(base_event)
        bad["detections"][0]["bbox"]["width"] = 0.0
        with self.assertRaises(EventValidationError):
            validate_event(bad)

        # 8. Normalized bounding box exceeding 1.0
        bad = copy.deepcopy(base_event)
        bad["detections"][0]["bbox"]["x"] = 0.9
        bad["detections"][0]["bbox"]["width"] = 0.2
        with self.assertRaises(EventValidationError):
            validate_event(bad)


if __name__ == "__main__":
    unittest.main()
