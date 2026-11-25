"""
Unit Tests for Detection dataclass.
"""

import unittest
from datetime import datetime, timezone
from common.bbox import BBox
from common.types import Detection


class TestDetection(unittest.TestCase):
    """Test suite covering Detection instantiation, validation, and contract conversion."""

    def test_detection_valid_creation(self) -> None:
        """Test valid Detection initialization."""
        box = BBox(x1=0.1, y1=0.2, x2=0.4, y2=0.6)
        now = datetime.now(timezone.utc)
        det = Detection(
            class_id=0,
            class_name="pothole",
            confidence=0.88,
            bounding_box=box,
            camera_id="CAM-FRONT",
            timestamp=now,
            track_id="track-001",
        )

        self.assertEqual(det.class_id, 0)
        self.assertEqual(det.class_name, "pothole")
        self.assertEqual(det.confidence, 0.88)
        self.assertEqual(det.bounding_box, box)
        self.assertEqual(det.camera_id, "CAM-FRONT")
        self.assertEqual(det.timestamp, now)
        self.assertEqual(det.track_id, "track-001")
        self.assertTrue(det.detection_id.startswith("det-"))
        self.assertTrue(det.iso_timestamp.endswith("Z"))

    def test_detection_invalid_confidence(self) -> None:
        """Confidence must be in range [0.0, 1.0]."""
        box = BBox(0.0, 0.0, 1.0, 1.0)
        with self.assertRaises(ValueError):
            Detection(
                class_id=1,
                class_name="car",
                confidence=1.2,
                bounding_box=box,
                camera_id="CAM-FRONT",
            )
        with self.assertRaises(ValueError):
            Detection(
                class_id=1,
                class_name="car",
                confidence=-0.05,
                bounding_box=box,
                camera_id="CAM-FRONT",
            )

    def test_detection_empty_strings(self) -> None:
        """Empty class_name or camera_id must raise ValueError."""
        box = BBox(0.0, 0.0, 1.0, 1.0)
        with self.assertRaises(ValueError):
            Detection(
                class_id=1,
                class_name="",
                confidence=0.9,
                bounding_box=box,
                camera_id="CAM-FRONT",
            )
        with self.assertRaises(ValueError):
            Detection(
                class_id=1,
                class_name="car",
                confidence=0.9,
                bounding_box=box,
                camera_id="   ",
            )

    def test_detection_invalid_bbox_type(self) -> None:
        """bounding_box must be a BBox instance."""
        with self.assertRaises(TypeError):
            Detection(
                class_id=1,
                class_name="car",
                confidence=0.9,
                bounding_box=(0, 0, 10, 10),  # type: ignore
                camera_id="CAM-FRONT",
            )

    def test_to_contract_dict_normalized(self) -> None:
        """Test serialization matching API_CONTRACT.md schema Section 3.5."""
        box = BBox(x1=0.42, y1=0.61, x2=0.58, y2=0.73)
        det = Detection(
            class_id=0,
            class_name="pothole",
            confidence=0.94,
            bounding_box=box,
            camera_id="CAM-FRONT",
            detection_id="det-0001",
            track_id="track-front-00088",
        )

        contract_dict = det.to_contract_dict()
        self.assertEqual(contract_dict["detection_id"], "det-0001")
        self.assertEqual(contract_dict["class_name"], "pothole")
        self.assertEqual(contract_dict["confidence"], 0.94)
        self.assertEqual(contract_dict["track_id"], "track-front-00088")

        bbox_dict = contract_dict["bbox"]
        self.assertEqual(bbox_dict["x"], 0.42)
        self.assertEqual(bbox_dict["y"], 0.61)
        self.assertAlmostEqual(bbox_dict["width"], 0.16)
        self.assertAlmostEqual(bbox_dict["height"], 0.12)
        self.assertEqual(bbox_dict["coordinate_space"], "normalized_frame")

    def test_to_contract_dict_pixel_normalization(self) -> None:
        """Test that pixel bboxes are normalized when frame dimensions are provided."""
        pixel_box = BBox(x1=420.0, y1=610.0, x2=580.0, y2=730.0)
        det = Detection(
            class_id=0,
            class_name="pothole",
            confidence=0.94,
            bounding_box=pixel_box,
            camera_id="CAM-FRONT",
        )

        contract_dict = det.to_contract_dict(
            frame_width=1000.0, frame_height=1000.0, coordinate_space="normalized_frame"
        )
        bbox_dict = contract_dict["bbox"]
        self.assertEqual(bbox_dict["x"], 0.42)
        self.assertEqual(bbox_dict["y"], 0.61)
        self.assertAlmostEqual(bbox_dict["width"], 0.16)
        self.assertAlmostEqual(bbox_dict["height"], 0.12)


if __name__ == "__main__":
    unittest.main()
