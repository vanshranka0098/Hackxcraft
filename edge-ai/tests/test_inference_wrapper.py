"""
Unit Tests for BaseDetector and YOLODetector Inference Wrapper.
"""

import builtins
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import patch

import numpy as np

from common.bbox import BBox
from common.types import Detection
from inference.base_detector import (
    BaseDetector,
    DependencyUnavailableError,
    DetectorConfig,
    ModelLoadError,
)
from inference.stream_manager import FrameData
from inference.yolo_detector import YOLODetector


class _DummyBoxes:
    """Mock of Ultralytics Results.boxes object."""

    def __init__(self, xyxy: List[List[float]], conf: List[float], cls: List[int]) -> None:
        self.xyxy = np.asarray(xyxy, dtype=np.float32)
        self.conf = np.asarray(conf, dtype=np.float32)
        self.cls = np.asarray(cls, dtype=np.float32)

    def __len__(self) -> int:
        return len(self.conf)


class _DummyResult:
    """Mock of Ultralytics Results object."""

    def __init__(self, boxes: _DummyBoxes | None, names: Dict[int, str]) -> None:
        self.boxes = boxes
        self.names = names


class _MockYOLOModel:
    """In-memory mock of ultralytics.YOLO model."""

    def __init__(self, results: List[_DummyResult], names: Dict[int, str]) -> None:
        self._results = results
        self.names = names
        self.last_call_kwargs: Dict[str, Any] = {}

    def predict(self, source: np.ndarray, **kwargs: Any) -> List[_DummyResult]:
        self.last_call_kwargs = dict(kwargs)
        return self._results


class _MinimalDummyDetector(BaseDetector):
    """Concrete BaseDetector for testing base interface filtering and lifecycle."""

    def __init__(self, detections: List[Detection], config: DetectorConfig | None = None) -> None:
        super().__init__(model_name="dummy-det", model_version="1.0.0", config=config)
        self._detections = detections

    def load(self) -> None:
        self._loaded = True

    def _predict_raw(
        self, image: np.ndarray, camera_id: str, timestamp: datetime
    ) -> List[Detection]:
        return list(self._detections)


class TestBaseDetectorAndYOLOWrapper(unittest.TestCase):
    """Test suite for BaseDetector and YOLODetector."""

    def test_base_detector_cannot_be_instantiated_directly(self) -> None:
        """BaseDetector is abstract and must be subclassed."""
        with self.assertRaises(TypeError):
            BaseDetector(model_name="abstract")  # type: ignore[abstract]

    def test_detector_config_validation(self) -> None:
        """Invalid thresholds or imgsz raise ValueError."""
        with self.assertRaises(ValueError):
            DetectorConfig(conf_threshold=1.5)
        with self.assertRaises(ValueError):
            DetectorConfig(iou_threshold=-0.1)
        with self.assertRaises(ValueError):
            DetectorConfig(imgsz=0)

    def test_predict_before_load_raises_model_load_error(self) -> None:
        """Calling predict() before load() raises ModelLoadError."""
        det = _MinimalDummyDetector(detections=[])
        frame = np.zeros((100, 100, 3), dtype=np.uint8)
        with self.assertRaises(ModelLoadError):
            det.predict(frame, camera_id="CAM-FRONT")

    def test_base_detector_confidence_and_class_filtering(self) -> None:
        """BaseDetector filters raw detections by conf_threshold and allowed_classes."""
        t0 = datetime(2026, 11, 25, 10, 0, 0, tzinfo=timezone.utc)
        raw = [
            Detection(0, "pothole", 0.85, BBox(0.1, 0.1, 0.2, 0.2), "CAM-FRONT", t0),
            Detection(0, "pothole", 0.40, BBox(0.3, 0.3, 0.4, 0.4), "CAM-FRONT", t0),
            Detection(1, "car", 0.90, BBox(0.5, 0.5, 0.7, 0.7), "CAM-FRONT", t0),
        ]
        cfg = DetectorConfig(conf_threshold=0.60, allowed_classes=["pothole"])
        with _MinimalDummyDetector(detections=raw, config=cfg) as detector:
            self.assertTrue(detector.is_loaded)
            filtered = detector.predict(
                np.zeros((100, 100, 3), dtype=np.uint8),
                camera_id="CAM-FRONT",
            )
            self.assertEqual(len(filtered), 1)
            self.assertEqual(filtered[0].class_name, "pothole")
            self.assertEqual(filtered[0].confidence, 0.85)
        self.assertFalse(detector.is_loaded)

    def test_yolo_missing_model_path_raises_without_download(self) -> None:
        """Missing local model file raises ModelLoadError and never triggers download."""
        detector = YOLODetector(model_path="nonexistent_weights_dir/best.pt")
        self.assertFalse(detector.is_loaded)
        with self.assertRaises(ModelLoadError):
            detector.load()

    def test_yolo_missing_ultralytics_dependency_raises_clear_error(self) -> None:
        """When ultralytics is not installed, load() raises DependencyUnavailableError."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            fake_weights = Path(tmp_dir) / "dummy.pt"
            fake_weights.write_bytes(b"not-real-weights")

            detector = YOLODetector(model_path=fake_weights)
            real_import = builtins.__import__

            def mock_import(name: str, *args: Any, **kwargs: Any) -> Any:
                if name == "ultralytics":
                    raise ImportError("No module named 'ultralytics'")
                return real_import(name, *args, **kwargs)

            with patch("builtins.__import__", side_effect=mock_import):
                with self.assertRaises(DependencyUnavailableError):
                    detector.load()

    def test_yolo_successful_inference_and_detection_conversion(self) -> None:
        """Mocked YOLO backend converts xyxy pixel predictions to normalized Detections."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            fake_weights = Path(tmp_dir) / "dummy.pt"
            fake_weights.write_bytes(b"placeholder")

            names = {0: "pothole", 1: "car"}
            # Second box extends slightly past 1000px to verify clipping
            boxes = _DummyBoxes(
                xyxy=[[100.0, 200.0, 300.0, 400.0], [800.0, 800.0, 1050.0, 1020.0]],
                conf=[0.92, 0.45],
                cls=[0, 1],
            )
            mock_model = _MockYOLOModel(results=[_DummyResult(boxes, names)], names=names)

            cfg = DetectorConfig(conf_threshold=0.5, iou_threshold=0.45, imgsz=640)
            detector = YOLODetector(
                model_path=fake_weights,
                model_name="road-defect-yolo",
                model_version="0.1.0",
                config=cfg,
                model_factory=lambda _: mock_model,
                normalize_boxes=True,
            )
            detector.load()
            self.assertTrue(detector.is_loaded)

            t0 = datetime(2026, 11, 25, 11, 0, 0, tzinfo=timezone.utc)
            frame_data = FrameData(
                image=np.zeros((1000, 1000, 3), dtype=np.uint8),
                camera_id="CAM-FRONT",
                frame_number=0,
                timestamp=t0,
            )

            detections = detector.predict(frame_data)
            # Only the 0.92 detection passes conf_threshold=0.5
            self.assertEqual(len(detections), 1)
            det = detections[0]
            self.assertEqual(det.class_id, 0)
            self.assertEqual(det.class_name, "pothole")
            self.assertAlmostEqual(det.confidence, 0.92, places=4)
            self.assertEqual(det.camera_id, "CAM-FRONT")
            self.assertEqual(det.timestamp, t0)
            self.assertAlmostEqual(det.bounding_box.x1, 0.1)
            self.assertAlmostEqual(det.bounding_box.y1, 0.2)
            self.assertAlmostEqual(det.bounding_box.x2, 0.3)
            self.assertAlmostEqual(det.bounding_box.y2, 0.4)

            # Verify YOLO kwargs forwarded correctly
            self.assertEqual(mock_model.last_call_kwargs["conf"], 0.5)
            self.assertEqual(mock_model.last_call_kwargs["iou"], 0.45)
            self.assertEqual(mock_model.last_call_kwargs["imgsz"], 640)
            self.assertFalse(mock_model.last_call_kwargs["verbose"])

    def test_yolo_empty_predictions_handled_safely(self) -> None:
        """Empty Results list or empty boxes returns [] without error."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            fake_weights = Path(tmp_dir) / "dummy.pt"
            fake_weights.write_bytes(b"placeholder")

            # Case 1: results = []
            mock_empty_results = _MockYOLOModel(results=[], names={})
            det1 = YOLODetector(
                model_path=fake_weights,
                model_factory=lambda _: mock_empty_results,
            )
            det1.load()
            frame = np.zeros((480, 640, 3), dtype=np.uint8)
            self.assertEqual(det1.predict(frame, camera_id="CAM-FRONT"), [])

            # Case 2: boxes = None
            mock_no_boxes = _MockYOLOModel(
                results=[_DummyResult(boxes=None, names={})], names={}
            )
            det2 = YOLODetector(
                model_path=fake_weights,
                model_factory=lambda _: mock_no_boxes,
            )
            det2.load()
            self.assertEqual(det2.predict(frame, camera_id="CAM-FRONT"), [])

    def test_invalid_frame_inputs_raise_clear_errors(self) -> None:
        """Invalid frame types, empty arrays, bad dimensions, or missing camera_id raise."""
        det = _MinimalDummyDetector(detections=[])
        det.load()

        with self.assertRaises(TypeError):
            det.predict(None, camera_id="CAM-FRONT")  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            det.predict(np.array([], dtype=np.uint8), camera_id="CAM-FRONT")

        with self.assertRaises(ValueError):
            det.predict(np.zeros((10, 10, 10, 3), dtype=np.uint8), camera_id="CAM-FRONT")

        with self.assertRaises(ValueError):
            det.predict(np.zeros((100, 100, 5), dtype=np.uint8), camera_id="CAM-FRONT")

        with self.assertRaises(ValueError):
            det.predict(np.zeros((100, 100, 3), dtype=np.uint8), camera_id=None)


if __name__ == "__main__":
    unittest.main()
