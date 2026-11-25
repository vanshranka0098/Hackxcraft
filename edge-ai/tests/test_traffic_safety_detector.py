"""
Unit Tests for Traffic & Safety Detector and ByteTracker Compatibility.
"""

import importlib.util
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import numpy as np

from common.types import Detection
from inference.base_detector import DetectorConfig
from inference.stream_manager import FrameData
from tracking.tracker import ByteTracker

# Load edge-ai/models/traffic-safety/detector.py cleanly despite hyphenated dir name
_DETECTOR_PATH = (
    Path(__file__).resolve().parent.parent / "models" / "traffic-safety" / "detector.py"
)
_SPEC = importlib.util.spec_from_file_location("traffic_safety_detector", _DETECTOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

TRAFFIC_SAFETY_CLASS_MAP: Dict[int, str] = _MOD.TRAFFIC_SAFETY_CLASS_MAP
TrafficSafetyDetector = _MOD.TrafficSafetyDetector


class _DummyBoxes:
    def __init__(self, xyxy: List[List[float]], conf: List[float], cls: List[int]) -> None:
        self.xyxy = np.asarray(xyxy, dtype=np.float32)
        self.conf = np.asarray(conf, dtype=np.float32)
        self.cls = np.asarray(cls, dtype=np.float32)

    def __len__(self) -> int:
        return len(self.conf)


class _DummyResult:
    def __init__(self, boxes: _DummyBoxes | None, names: Dict[int, str]) -> None:
        self.boxes = boxes
        self.names = names


class _MockYOLOModel:
    def __init__(self, results: List[_DummyResult], names: Dict[int, str]) -> None:
        self._results = results
        self.names = names

    def predict(self, source: np.ndarray, **kwargs: Any) -> List[_DummyResult]:
        return self._results


class TestTrafficSafetyDetector(unittest.TestCase):
    """Test suite for TrafficSafetyDetector."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.dummy_weights = Path(self._tmp_dir.name) / "traffic_dummy.pt"
        self.dummy_weights.write_bytes(b"placeholder")
        self.coco_names = {
            0: "person",
            1: "bicycle",
            2: "car",
            3: "motorcycle",
            5: "bus",
            7: "truck",
            9: "traffic light",
            16: "dog",
        }

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_supported_coco_class_mapping(self) -> None:
        """Verify exact COCO class ID to MargDarshak class name mapping."""
        self.assertEqual(
            TRAFFIC_SAFETY_CLASS_MAP,
            {
                0: "pedestrian",
                2: "car",
                3: "motorcycle",
                5: "bus",
                7: "truck",
            },
        )

    def test_all_five_classes_converted_with_camera_and_timestamp(self) -> None:
        """Detect person, car, motorcycle, bus, truck and preserve camera_id & timestamp."""
        boxes = _DummyBoxes(
            xyxy=[
                [10.0, 10.0, 50.0, 100.0],    # 0: person -> pedestrian
                [100.0, 200.0, 300.0, 400.0], # 2: car
                [350.0, 250.0, 420.0, 380.0], # 3: motorcycle
                [500.0, 100.0, 800.0, 450.0], # 5: bus
                [820.0, 120.0, 980.0, 460.0], # 7: truck
            ],
            conf=[0.88, 0.92, 0.79, 0.95, 0.84],
            cls=[0, 2, 3, 5, 7],
        )
        mock_model = _MockYOLOModel(
            results=[_DummyResult(boxes, self.coco_names)],
            names=self.coco_names,
        )

        detector = TrafficSafetyDetector(
            model_path=self.dummy_weights,
            config=DetectorConfig(conf_threshold=0.65),
            model_factory=lambda _: mock_model,
        )
        detector.load()

        t0 = datetime(2026, 11, 25, 12, 0, 0, tzinfo=timezone.utc)
        frame = FrameData(
            image=np.zeros((1000, 1000, 3), dtype=np.uint8),
            camera_id="CAM-REAR",
            frame_number=4,
            timestamp=t0,
        )

        detections = detector.predict(frame)
        self.assertEqual(len(detections), 5)
        self.assertEqual(
            [d.class_name for d in detections],
            ["pedestrian", "car", "motorcycle", "bus", "truck"],
        )
        self.assertTrue(all(d.camera_id == "CAM-REAR" for d in detections))
        self.assertTrue(all(d.timestamp == t0 for d in detections))
        self.assertAlmostEqual(detections[1].bounding_box.x1, 0.1)
        self.assertAlmostEqual(detections[1].bounding_box.y1, 0.2)

    def test_unsupported_classes_and_low_confidence_filtered(self) -> None:
        """Unsupported COCO classes (bicycle, dog, traffic light) and low confidences are excluded."""
        boxes = _DummyBoxes(
            xyxy=[
                [10.0, 10.0, 50.0, 50.0],     # 1: bicycle (unsupported)
                [60.0, 60.0, 120.0, 120.0],   # 9: traffic light (unsupported)
                [150.0, 150.0, 250.0, 250.0], # 2: car, low conf 0.50 < 0.65
                [300.0, 300.0, 450.0, 450.0], # 2: car, valid conf 0.82
                [500.0, 500.0, 600.0, 600.0], # 16: dog (unsupported)
            ],
            conf=[0.95, 0.91, 0.50, 0.82, 0.89],
            cls=[1, 9, 2, 2, 16],
        )
        mock_model = _MockYOLOModel(
            results=[_DummyResult(boxes, self.coco_names)],
            names=self.coco_names,
        )

        detector = TrafficSafetyDetector(
            model_path=self.dummy_weights,
            config=DetectorConfig(conf_threshold=0.65),
            model_factory=lambda _: mock_model,
        )
        detector.load()

        frame = np.zeros((1000, 1000, 3), dtype=np.uint8)
        detections = detector.predict(frame, camera_id="CAM-FRONT")
        self.assertEqual(len(detections), 1)
        self.assertEqual(detections[0].class_name, "car")
        self.assertAlmostEqual(detections[0].confidence, 0.82, places=4)

    def test_empty_predictions_and_invalid_frames(self) -> None:
        """Empty predictions return [] and invalid frames raise TypeError/ValueError."""
        mock_model = _MockYOLOModel(results=[], names=self.coco_names)
        detector = TrafficSafetyDetector(
            model_path=self.dummy_weights,
            model_factory=lambda _: mock_model,
        )
        detector.load()

        valid_frame = np.zeros((480, 640, 3), dtype=np.uint8)
        self.assertEqual(detector.predict(valid_frame, camera_id="CAM-FRONT"), [])

        with self.assertRaises(ValueError):
            detector.predict(np.array([], dtype=np.uint8), camera_id="CAM-FRONT")
        with self.assertRaises(TypeError):
            detector.predict(None, camera_id="CAM-FRONT")  # type: ignore[arg-type]

    def test_compatibility_with_bytetracker(self) -> None:
        """TrafficSafetyDetector output passes directly into ByteTracker.update()."""
        boxes_f1 = _DummyBoxes(
            xyxy=[[100.0, 100.0, 200.0, 200.0]],
            conf=[0.90],
            cls=[2],  # car
        )
        boxes_f2 = _DummyBoxes(
            xyxy=[[110.0, 102.0, 210.0, 202.0]],
            conf=[0.89],
            cls=[2],  # car
        )

        # Return f1 on first call, f2 on second call
        call_results = [
            [_DummyResult(boxes_f1, self.coco_names)],
            [_DummyResult(boxes_f2, self.coco_names)],
        ]

        class _SequenceModel:
            names = self.coco_names

            def predict(self, source: np.ndarray, **kwargs: Any) -> List[_DummyResult]:
                return call_results.pop(0)

        detector = TrafficSafetyDetector(
            model_path=self.dummy_weights,
            model_factory=lambda _: _SequenceModel(),
        )
        detector.load()
        tracker = ByteTracker(camera_id="CAM-FRONT")

        frame = np.zeros((1000, 1000, 3), dtype=np.uint8)
        dets_1: List[Detection] = detector.predict(frame, camera_id="CAM-FRONT")
        tracked_1 = tracker.update(dets_1)

        dets_2: List[Detection] = detector.predict(frame, camera_id="CAM-FRONT")
        tracked_2 = tracker.update(dets_2)

        self.assertEqual(len(tracked_1), 1)
        self.assertEqual(len(tracked_2), 1)
        self.assertIsNotNone(tracked_1[0].track_id)
        self.assertEqual(tracked_1[0].track_id, tracked_2[0].track_id)
        self.assertEqual(tracked_2[0].class_name, "car")


if __name__ == "__main__":
    unittest.main()
