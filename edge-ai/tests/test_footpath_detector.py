"""Unit tests for `edge-ai/models/footpath/detector.py`."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from common.bbox import BBox
from common.types import Detection
from inference.base_detector import DetectorConfig, ModelLoadError
from models.footpath.detector import (
    FootpathDetector,
    check_encroachment_on_footpath,
    point_in_polygon,
)


class _FakeBoxes:
    def __init__(self, xyxy, conf, cls):
        self.xyxy = np.asarray(xyxy, dtype=np.float64)
        self.conf = np.asarray(conf, dtype=np.float64)
        self.cls = np.asarray(cls, dtype=np.float64)

    def __len__(self) -> int:
        return len(self.conf)


class _FakeModel:
    def __init__(self, results):
        self._results = results

    def predict(self, image, **kwargs):
        return self._results


class TestFootpathDetector(unittest.TestCase):
    def test_missing_local_weights_raises_model_load_error(self) -> None:
        detector = FootpathDetector(model_path="nonexistent_footpath_weights.pt")
        with self.assertRaises(ModelLoadError):
            detector.load()

    def test_predict_maps_boxes_and_segmentation_polygons(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_weights = Path(tmp) / "footpath-yolo11s-seg-v0.1.pt"
            fake_weights.write_bytes(b"stub")

            fake_result = SimpleNamespace(
                boxes=_FakeBoxes(
                    xyxy=[
                        [0.0, 240.0, 320.0, 480.0],   # class 0 -> footpath
                        [320.0, 240.0, 640.0, 480.0], # class 1 -> footpath_damaged
                        [10.0, 10.0, 50.0, 50.0],     # class 99 -> unmapped, ignored
                    ],
                    conf=[0.88, 0.76, 0.95],
                    cls=[0, 1, 99],
                ),
                masks=SimpleNamespace(
                    xyn=[
                        [[0.0, 0.5], [0.5, 0.5], [0.5, 1.0], [0.0, 1.0]],
                        [[0.5, 0.5], [1.0, 0.5], [1.0, 1.0], [0.5, 1.0]],
                        [[0.01, 0.01], [0.05, 0.01], [0.05, 0.05]],
                    ]
                ),
            )

            detector = FootpathDetector(
                model_path=fake_weights,
                config=DetectorConfig(conf_threshold=0.25, iou_threshold=0.45, imgsz=640),
                model_factory=lambda _: _FakeModel([fake_result]),
            )
            detector.load()

            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            ts = datetime(2026, 12, 14, 12, 0, 0, tzinfo=timezone.utc)
            dets = detector.predict(frame, camera_id="CAM-FRONT", timestamp=ts)

            self.assertEqual(len(dets), 2)
            self.assertEqual(dets[0].class_name, "footpath")
            self.assertAlmostEqual(dets[0].bounding_box.x2, 0.5, places=4)
            self.assertAlmostEqual(dets[0].bounding_box.y1, 0.5, places=4)
            self.assertIsNotNone(dets[0].attributes)
            self.assertEqual(len(dets[0].attributes["polygon"]), 4)
            self.assertAlmostEqual(dets[0].attributes["mask_area_ratio"], 0.25, places=4)

            self.assertEqual(dets[1].class_name, "footpath_damaged")
            self.assertAlmostEqual(dets[1].confidence, 0.76, places=4)

    def test_encroachment_polygon_check(self) -> None:
        poly = [[0.0, 0.6], [0.4, 0.6], [0.4, 1.0], [0.0, 1.0]]
        self.assertTrue(point_in_polygon((0.2, 0.8), poly))
        self.assertFalse(point_in_polygon((0.7, 0.8), poly))

        fp_det = Detection(
            class_id=0,
            class_name="footpath",
            confidence=0.85,
            bounding_box=BBox(0.0, 0.6, 0.4, 1.0),
            camera_id="CAM-FRONT",
            attributes={"polygon": poly, "mask_area_ratio": 0.16},
        )

        # Motorcycle parked on the footpath (bottom-center = (0.20, 0.85))
        bike_on_footpath = BBox(0.15, 0.65, 0.25, 0.85)
        self.assertIs(check_encroachment_on_footpath(bike_on_footpath, [fp_det]), fp_det)

        # Car driving on road (bottom-center = (0.70, 0.85))
        car_on_road = BBox(0.60, 0.60, 0.80, 0.85)
        self.assertIsNone(check_encroachment_on_footpath(car_on_road, [fp_det]))


if __name__ == "__main__":
    unittest.main()
