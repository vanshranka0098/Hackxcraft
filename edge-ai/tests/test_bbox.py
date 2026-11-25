"""
Unit Tests for BBox value object.
"""

import unittest
from common.bbox import BBox


class TestBBox(unittest.TestCase):
    """Test suite covering BBox creation, geometry calculations, clipping, and transformations."""

    def test_bbox_valid_initialization(self) -> None:
        """Test standard initialization with valid coordinates."""
        box = BBox(x1=10.0, y1=20.0, x2=110.0, y2=220.0)
        self.assertEqual(box.x1, 10.0)
        self.assertEqual(box.y1, 20.0)
        self.assertEqual(box.x2, 110.0)
        self.assertEqual(box.y2, 220.0)
        self.assertEqual(box.width, 100.0)
        self.assertEqual(box.height, 200.0)
        self.assertEqual(box.area, 20000.0)
        self.assertEqual(box.center, (60.0, 120.0))
        self.assertEqual(box.aspect_ratio, 0.5)

    def test_bbox_invalid_coordinates(self) -> None:
        """Test that invalid coordinates raise ValueError."""
        # x2 < x1
        with self.assertRaises(ValueError):
            BBox(x1=100.0, y1=20.0, x2=50.0, y2=220.0)

        # y2 < y1
        with self.assertRaises(ValueError):
            BBox(x1=10.0, y1=200.0, x2=110.0, y2=50.0)

    def test_from_xywh(self) -> None:
        """Test factory method from_xywh."""
        box = BBox.from_xywh(x=15.0, y=25.0, width=50.0, height=80.0)
        self.assertEqual(box.x1, 15.0)
        self.assertEqual(box.y1, 25.0)
        self.assertEqual(box.x2, 65.0)
        self.assertEqual(box.y2, 105.0)
        self.assertEqual(box.to_xywh(), (15.0, 25.0, 50.0, 80.0))

        # Negative dimensions should fail
        with self.assertRaises(ValueError):
            BBox.from_xywh(x=0.0, y=0.0, width=-10.0, height=20.0)

    def test_iou_identical_boxes(self) -> None:
        """Identical boxes should have IoU == 1.0."""
        b1 = BBox(0.0, 0.0, 100.0, 100.0)
        b2 = BBox(0.0, 0.0, 100.0, 100.0)
        self.assertAlmostEqual(b1.iou(b2), 1.0)

    def test_iou_non_overlapping_boxes(self) -> None:
        """Non-overlapping boxes should have IoU == 0.0."""
        b1 = BBox(0.0, 0.0, 50.0, 50.0)
        b2 = BBox(100.0, 100.0, 150.0, 150.0)
        self.assertEqual(b1.iou(b2), 0.0)

    def test_iou_partial_overlap(self) -> None:
        """
        Partial overlap calculation check.
        Box 1: (0, 0, 10, 10) -> area = 100
        Box 2: (5, 0, 15, 10) -> area = 100
        Intersection: (5, 0, 10, 10) -> width = 5, height = 10 -> area = 50
        Union: 100 + 100 - 50 = 150
        IoU: 50 / 150 = 1/3 ~ 0.3333333333
        """
        b1 = BBox(0.0, 0.0, 10.0, 10.0)
        b2 = BBox(5.0, 0.0, 15.0, 10.0)
        self.assertAlmostEqual(b1.iou(b2), 50.0 / 150.0)

    def test_clip(self) -> None:
        """Test boundary clipping."""
        # Box partially outside boundaries
        box = BBox(x1=-20.0, y1=50.0, x2=120.0, y2=250.0)
        clipped = box.clip(min_x=0.0, min_y=0.0, max_x=100.0, max_y=200.0)
        self.assertEqual(clipped.x1, 0.0)
        self.assertEqual(clipped.y1, 50.0)
        self.assertEqual(clipped.x2, 100.0)
        self.assertEqual(clipped.y2, 200.0)

    def test_normalize_and_denormalize(self) -> None:
        """Test normalization to [0.0, 1.0] and denormalization back to pixels."""
        frame_w = 1920.0
        frame_h = 1080.0
        pixel_box = BBox(x1=192.0, y1=108.0, x2=960.0, y2=540.0)

        normalized = pixel_box.normalize(frame_width=frame_w, frame_height=frame_h)
        self.assertAlmostEqual(normalized.x1, 0.1)
        self.assertAlmostEqual(normalized.y1, 0.1)
        self.assertAlmostEqual(normalized.x2, 0.5)
        self.assertAlmostEqual(normalized.y2, 0.5)

        denormalized = normalized.denormalize(frame_width=frame_w, frame_height=frame_h)
        self.assertAlmostEqual(denormalized.x1, pixel_box.x1)
        self.assertAlmostEqual(denormalized.y1, pixel_box.y1)
        self.assertAlmostEqual(denormalized.x2, pixel_box.x2)
        self.assertAlmostEqual(denormalized.y2, pixel_box.y2)

    def test_roi_coordinate_transforms(self) -> None:
        """
        Test transformation between cropped ROI space and full frame space.
        Scenario: Road-defect detector operates on lower half of 1080p frame (y_offset = 540).
        """
        roi_offset_x = 0.0
        roi_offset_y = 540.0

        # Detection inside ROI
        box_in_roi = BBox(x1=100.0, y1=50.0, x2=200.0, y2=150.0)
        box_in_original = box_in_roi.to_original_frame(
            roi_offset_x=roi_offset_x, roi_offset_y=roi_offset_y
        )
        self.assertEqual(box_in_original.x1, 100.0)
        self.assertEqual(box_in_original.y1, 590.0)
        self.assertEqual(box_in_original.x2, 200.0)
        self.assertEqual(box_in_original.y2, 690.0)

        # Roundtrip back to ROI
        back_to_roi = box_in_original.to_roi_frame(
            roi_offset_x=roi_offset_x, roi_offset_y=roi_offset_y
        )
        self.assertEqual(back_to_roi, box_in_roi)

    def test_to_contract_dict(self) -> None:
        """Test serialization matching API_CONTRACT.md format."""
        box = BBox(x1=0.42, y1=0.61, x2=0.58, y2=0.73)
        contract_dict = box.to_contract_dict(coordinate_space="normalized_frame")

        self.assertEqual(contract_dict["x"], 0.42)
        self.assertEqual(contract_dict["y"], 0.61)
        self.assertAlmostEqual(contract_dict["width"], 0.16)
        self.assertAlmostEqual(contract_dict["height"], 0.12)
        self.assertEqual(contract_dict["coordinate_space"], "normalized_frame")


if __name__ == "__main__":
    unittest.main()
