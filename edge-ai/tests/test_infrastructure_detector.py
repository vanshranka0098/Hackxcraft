"""
Unit Tests for Infrastructure Monitoring Detector.
"""

import importlib.util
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

# Load edge-ai/models/infrastructure/detector.py cleanly
_DETECTOR_PATH = (
    Path(__file__).resolve().parent.parent / "models" / "infrastructure" / "detector.py"
)
_SPEC = importlib.util.spec_from_file_location("infrastructure_detector", _DETECTOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

INFRASTRUCTURE_CLASS_MAP: Dict[int, str] = _MOD.INFRASTRUCTURE_CLASS_MAP
InfrastructureDetector = _MOD.InfrastructureDetector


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


class TestInfrastructureDetector(unittest.TestCase):
    """Test suite for InfrastructureDetector."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.dummy_weights = Path(self._tmp_dir.name) / "infra_dummy.pt"
        self.dummy_weights.write_bytes(b"placeholder")
        self.model_names = {
            0: "damaged_signboard",
            1: "broken_divider",
            2: "damaged_guardrail",
            3: "damaged_sign_pole",
            88: "background_tree",
        }

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_infrastructure_class_mappings(self) -> None:
        """Verify canonical infrastructure class IDs and names."""
        self.assertEqual(
            INFRASTRUCTURE_CLASS_MAP,
            {
                0: "damaged_signboard",
                1: "broken_divider",
                2: "damaged_guardrail",
                3: "damaged_sign_pole",
            },
        )

    def test_all_four_infrastructure_classes_converted(self) -> None:
        """Convert signboard, divider, guardrail, and sign pole detections with metadata."""
        boxes = _DummyBoxes(
            xyxy=[
                [50.0, 100.0, 180.0, 250.0],  # 0: damaged_signboard
                [200.0, 600.0, 450.0, 750.0], # 1: broken_divider
                [500.0, 550.0, 750.0, 700.0], # 2: damaged_guardrail
                [800.0, 120.0, 860.0, 650.0], # 3: damaged_sign_pole
            ],
            conf=[0.91, 0.85, 0.79, 0.88],
            cls=[0, 1, 2, 3],
        )
        mock_model = _MockYOLOModel(
            results=[_DummyResult(boxes, self.model_names)],
            names=self.model_names,
        )

        detector = InfrastructureDetector(
            model_path=self.dummy_weights,
            config=DetectorConfig(conf_threshold=0.70),
            model_factory=lambda _: mock_model,
        )
        detector.load()

        t0 = datetime(2026, 11, 25, 14, 0, 0, tzinfo=timezone.utc)
        frame = FrameData(
            image=np.zeros((1000, 1000, 3), dtype=np.uint8),
            camera_id="CAM-SIDE-LEFT",
            frame_number=12,
            timestamp=t0,
        )

        detections = detector.predict(frame)
        self.assertEqual(len(detections), 4)
        self.assertEqual(
            [d.class_name for d in detections],
            [
                "damaged_signboard",
                "broken_divider",
                "damaged_guardrail",
                "damaged_sign_pole",
            ],
        )
        self.assertEqual([d.class_id for d in detections], [0, 1, 2, 3])
        self.assertTrue(all(d.camera_id == "CAM-SIDE-LEFT" for d in detections))
        self.assertTrue(all(d.timestamp == t0 for d in detections))
        self.assertAlmostEqual(detections[0].bounding_box.x1, 0.05)
        self.assertAlmostEqual(detections[0].bounding_box.y1, 0.10)

    def test_unsupported_class_and_confidence_filtering(self) -> None:
        """Exclude unsupported classes and detections below conf_threshold."""
        boxes = _DummyBoxes(
            xyxy=[
                [10.0, 10.0, 80.0, 80.0],     # 88: background_tree (unsupported)
                [100.0, 100.0, 200.0, 200.0], # 0: damaged_signboard, low conf 0.60 < 0.70
                [300.0, 300.0, 450.0, 450.0], # 1: broken_divider, valid conf 0.83
            ],
            conf=[0.95, 0.60, 0.83],
            cls=[88, 0, 1],
        )
        mock_model = _MockYOLOModel(
            results=[_DummyResult(boxes, self.model_names)],
            names=self.model_names,
        )

        detector = InfrastructureDetector(
            model_path=self.dummy_weights,
            config=DetectorConfig(conf_threshold=0.70),
            model_factory=lambda _: mock_model,
        )
        detector.load()

        detections = detector.predict(
            np.zeros((1000, 1000, 3), dtype=np.uint8),
            camera_id="CAM-SIDE",
        )
        self.assertEqual(len(detections), 1)
        self.assertEqual(detections[0].class_name, "broken_divider")
        self.assertAlmostEqual(detections[0].confidence, 0.83, places=4)

    def test_empty_predictions_and_invalid_frames(self) -> None:
        """Empty predictions return [] and invalid frames raise TypeError/ValueError."""
        mock_model = _MockYOLOModel(results=[], names=self.model_names)
        detector = InfrastructureDetector(
            model_path=self.dummy_weights,
            model_factory=lambda _: mock_model,
        )
        detector.load()

        self.assertEqual(
            detector.predict(np.zeros((480, 640, 3), dtype=np.uint8), camera_id="CAM-SIDE"),
            [],
        )
        with self.assertRaises(ValueError):
            detector.predict(np.array([], dtype=np.uint8), camera_id="CAM-SIDE")
        with self.assertRaises(TypeError):
            detector.predict(None, camera_id="CAM-SIDE")  # type: ignore[arg-type]

    def test_compatibility_with_detection_and_bytetracker(self) -> None:
        """InfrastructureDetector output passes cleanly into ByteTracker.update()."""
        boxes = _DummyBoxes(
            xyxy=[[100.0, 100.0, 250.0, 300.0]],
            conf=[0.89],
            cls=[0],  # damaged_signboard
        )
        mock_model = _MockYOLOModel(
            results=[_DummyResult(boxes, self.model_names)],
            names=self.model_names,
        )
        detector = InfrastructureDetector(
            model_path=self.dummy_weights,
            model_factory=lambda _: mock_model,
        )
        detector.load()
        tracker = ByteTracker(camera_id="CAM-SIDE")

        detections: List[Detection] = detector.predict(
            np.zeros((1000, 1000, 3), dtype=np.uint8),
            camera_id="CAM-SIDE",
        )
        tracked = tracker.update(detections)
        self.assertEqual(len(tracked), 1)
        self.assertIsNotNone(tracked[0].track_id)
        self.assertEqual(tracked[0].class_name, "damaged_signboard")


class TestInfrastructureSignboardDetector(unittest.TestCase):
    """Tests for 2-class InfrastructureSignboardDetector."""

    def test_signboard_normal_and_damaged_mapping(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            weights = Path(td) / "signboard.pt"
            weights.write_bytes(b"stub")
            boxes = _DummyBoxes(
                xyxy=[[10.0, 20.0, 110.0, 120.0], [200.0, 100.0, 260.0, 180.0]],
                conf=[0.91, 0.84],
                cls=[0, 1],
            )
            mock_model = _MockYOLOModel(
                results=[_DummyResult(boxes, {0: "normal_signboard", 1: "damaged_signboard"})],
                names={0: "normal_signboard", 1: "damaged_signboard"},
            )
            det = _MOD.InfrastructureSignboardDetector(
                model_path=weights,
                model_factory=lambda _: mock_model,
            )
            det.load()
            results = det.predict(np.zeros((480, 640, 3), dtype=np.uint8), camera_id="CAM-SIDE")
            self.assertEqual(len(results), 2)
            self.assertEqual(results[0].class_name, "normal_signboard")
            self.assertEqual(results[1].class_name, "damaged_signboard")

    def test_infrastructure_detector_auto_maps_signboard_weights(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            weights = Path(td) / "signboard_yolov8n_v2.pt"
            weights.write_bytes(b"stub")
            boxes = _DummyBoxes(
                xyxy=[[10.0, 20.0, 110.0, 120.0], [200.0, 100.0, 260.0, 180.0]],
                conf=[0.88, 0.79],
                cls=[0, 1],
            )
            mock_model = _MockYOLOModel(
                results=[_DummyResult(boxes, {0: "normal_signboard", 1: "damaged_signboard"})],
                names={0: "normal_signboard", 1: "damaged_signboard"},
            )
            det = InfrastructureDetector(
                model_path=weights,
                model_factory=lambda _: mock_model,
            )
            det.load()
            results = det.predict(np.zeros((480, 640, 3), dtype=np.uint8), camera_id="CAM-SIDE")
            self.assertEqual(len(results), 2)
            self.assertEqual(results[0].class_name, "normal_signboard")
            self.assertEqual(results[1].class_name, "damaged_signboard")


if __name__ == "__main__":
    unittest.main()
