"""
Unit Tests for Road Defect Detector and EventRuleEngine Compatibility.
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

# Load edge-ai/models/road-defects/detector.py cleanly despite hyphenated dir name
_DETECTOR_PATH = (
    Path(__file__).resolve().parent.parent / "models" / "road-defects" / "detector.py"
)
_SPEC = importlib.util.spec_from_file_location("road_defect_detector", _DETECTOR_PATH)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)

ROAD_DEFECT_CLASS_MAP: Dict[int, str] = _MOD.ROAD_DEFECT_CLASS_MAP
RoadDefectDetector = _MOD.RoadDefectDetector

# Import EventRuleEngine and EventBuilder for end-to-end compatibility check
_EVENT_GEN_DIR = str(Path(__file__).resolve().parent.parent / "event-generator")
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

from builder import DeviceInfo, EventBuilder
from rules import EventRuleEngine
from validator import is_valid_event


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
        self.last_input_shape: tuple[int, ...] | None = None

    def predict(self, source: np.ndarray, **kwargs: Any) -> List[_DummyResult]:
        self.last_input_shape = source.shape
        return self._results


class TestRoadDefectDetector(unittest.TestCase):
    """Test suite for RoadDefectDetector."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.dummy_weights = Path(self._tmp_dir.name) / "road_defect_dummy.pt"
        self.dummy_weights.write_bytes(b"placeholder")
        self.model_names = {
            0: "longitudinal_crack",
            1: "transverse_crack",
            2: "alligator_crack",
            3: "pothole",
            99: "unrelated_object",
        }

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_road_defect_class_mappings(self) -> None:
        """Verify verified RDD2022 YOLOv8s class IDs and names."""
        self.assertEqual(
            ROAD_DEFECT_CLASS_MAP,
            {
                0: "longitudinal_crack",
                1: "transverse_crack",
                2: "alligator_crack",
                3: "pothole",
            },
        )

    def test_all_four_road_defect_categories_converted(self) -> None:
        """Convert longitudinal_crack, transverse_crack, alligator_crack, and pothole."""
        boxes = _DummyBoxes(
            xyxy=[
                [100.0, 500.0, 250.0, 650.0],  # 0: longitudinal_crack
                [300.0, 550.0, 500.0, 700.0],  # 1: transverse_crack
                [520.0, 600.0, 750.0, 780.0],  # 2: alligator_crack
                [760.0, 620.0, 960.0, 820.0],  # 3: pothole
            ],
            conf=[0.91, 0.84, 0.78, 0.87],
            cls=[0, 1, 2, 3],
        )
        mock_model = _MockYOLOModel(
            results=[_DummyResult(boxes, self.model_names)],
            names=self.model_names,
        )

        detector = RoadDefectDetector(
            model_path=self.dummy_weights,
            config=DetectorConfig(conf_threshold=0.70),
            model_factory=lambda _: mock_model,
        )
        detector.load()

        t0 = datetime(2026, 11, 25, 13, 0, 0, tzinfo=timezone.utc)
        frame = FrameData(
            image=np.zeros((1000, 1000, 3), dtype=np.uint8),
            camera_id="CAM-FRONT",
            frame_number=10,
            timestamp=t0,
        )

        detections = detector.predict(frame)
        self.assertEqual(len(detections), 4)
        self.assertEqual(
            [d.class_name for d in detections],
            ["longitudinal_crack", "transverse_crack", "alligator_crack", "pothole"],
        )
        self.assertEqual([d.class_id for d in detections], [0, 1, 2, 3])
        self.assertTrue(all(d.camera_id == "CAM-FRONT" for d in detections))
        self.assertTrue(all(d.timestamp == t0 for d in detections))

    def test_unsupported_class_and_confidence_filtering(self) -> None:
        """Exclude unsupported classes and detections below conf_threshold."""
        boxes = _DummyBoxes(
            xyxy=[
                [100.0, 500.0, 200.0, 600.0],  # 3: pothole, low conf 0.55 < 0.70
                [250.0, 500.0, 350.0, 600.0],  # 99: unsupported, high conf
                [400.0, 500.0, 550.0, 650.0],  # 3: pothole, valid conf 0.89
            ],
            conf=[0.55, 0.95, 0.89],
            cls=[3, 99, 3],
        )
        mock_model = _MockYOLOModel(
            results=[_DummyResult(boxes, self.model_names)],
            names=self.model_names,
        )

        detector = RoadDefectDetector(
            model_path=self.dummy_weights,
            config=DetectorConfig(conf_threshold=0.70),
            model_factory=lambda _: mock_model,
        )
        detector.load()

        frame = np.zeros((1000, 1000, 3), dtype=np.uint8)
        detections = detector.predict(frame, camera_id="CAM-FRONT")
        self.assertEqual(len(detections), 1)
        self.assertEqual(detections[0].class_name, "pothole")
        self.assertAlmostEqual(detections[0].confidence, 0.89, places=4)

    def test_optional_road_roi_cropping_preserves_full_frame_coords(self) -> None:
        """
        With road_roi_top_ratio=0.5 on a 1000x1000 frame:
        - Model receives a 500x1000 lower-half crop.
        - A box at y=[100, 200] inside the crop maps to y=[600, 700] in full frame -> [0.6, 0.7].
        """
        boxes = _DummyBoxes(
            xyxy=[[200.0, 100.0, 400.0, 200.0]],
            conf=[0.90],
            cls=[3],  # pothole
        )
        mock_model = _MockYOLOModel(
            results=[_DummyResult(boxes, self.model_names)],
            names=self.model_names,
        )

        detector = RoadDefectDetector(
            model_path=self.dummy_weights,
            road_roi_top_ratio=0.5,
            model_factory=lambda _: mock_model,
        )
        detector.load()

        frame = np.zeros((1000, 1000, 3), dtype=np.uint8)
        detections = detector.predict(frame, camera_id="CAM-FRONT")

        self.assertEqual(mock_model.last_input_shape, (500, 1000, 3))
        self.assertEqual(len(detections), 1)
        bbox = detections[0].bounding_box
        self.assertAlmostEqual(bbox.x1, 0.2)
        self.assertAlmostEqual(bbox.y1, 0.6)
        self.assertAlmostEqual(bbox.x2, 0.4)
        self.assertAlmostEqual(bbox.y2, 0.7)

    def test_empty_predictions_and_invalid_inputs(self) -> None:
        """Empty predictions return [] and invalid frames or ROI ratios raise errors."""
        with self.assertRaises(ValueError):
            RoadDefectDetector(model_path=self.dummy_weights, road_roi_top_ratio=1.0)
        with self.assertRaises(ValueError):
            RoadDefectDetector(model_path=self.dummy_weights, road_roi_top_ratio=-0.2)

        mock_model = _MockYOLOModel(results=[], names=self.model_names)
        detector = RoadDefectDetector(
            model_path=self.dummy_weights,
            model_factory=lambda _: mock_model,
        )
        detector.load()

        self.assertEqual(
            detector.predict(np.zeros((480, 640, 3), dtype=np.uint8), camera_id="CAM-FRONT"),
            [],
        )
        with self.assertRaises(ValueError):
            detector.predict(np.array([], dtype=np.uint8), camera_id="CAM-FRONT")
        with self.assertRaises(TypeError):
            detector.predict(None, camera_id="CAM-FRONT")  # type: ignore[arg-type]

    def test_compatibility_with_event_rule_engine(self) -> None:
        """RoadDefectDetector output feeds cleanly into EventRuleEngine with valid API events."""
        boxes = _DummyBoxes(
            xyxy=[
                [100.0, 600.0, 250.0, 750.0],  # 0: longitudinal_crack -> road.surface_damage.detected
                [300.0, 600.0, 450.0, 750.0],  # 3: pothole -> road.pothole.detected
            ],
            conf=[0.82, 0.88],
            cls=[0, 3],
        )
        mock_model = _MockYOLOModel(
            results=[_DummyResult(boxes, self.model_names)],
            names=self.model_names,
        )
        detector = RoadDefectDetector(
            model_path=self.dummy_weights,
            model_factory=lambda _: mock_model,
        )
        detector.load()

        detections: List[Detection] = detector.predict(
            np.zeros((1000, 1000, 3), dtype=np.uint8),
            camera_id="CAM-FRONT",
        )
        builder = EventBuilder(DeviceInfo(device_id="BUS-303-EDGE-01", bus_id="BUS-303"))
        rule_engine = EventRuleEngine(event_builder=builder)

        events = rule_engine.evaluate(detections)
        self.assertEqual(len(events), 2)
        self.assertEqual(
            [e["event_type"] for e in events],
            ["road.surface_damage.detected", "road.pothole.detected"],
        )
        for ev in events:
            self.assertTrue(is_valid_event(ev)[0])

    def test_edge_pipeline_road_damage_and_traffic_safety_without_segformer(self) -> None:
        """EdgePipeline runs RoadDefectDetector + TrafficSafetyDetector without SegFormer."""
        from inference.stream_manager import VideoStreamManager
        from main import ALPRConfig, EdgePipeline, OutboxConfig, PipelineConfig

        class _FakeCapture:
            def __init__(self) -> None:
                self._done = False
                self._opened = True

            def isOpened(self) -> bool:
                return self._opened

            def read(self):
                if self._done:
                    return False, None
                self._done = True
                return True, np.zeros((480, 640, 3), dtype=np.uint8)

            def release(self) -> None:
                self._opened = False

        boxes = _DummyBoxes(
            xyxy=[
                [100.0, 240.0, 220.0, 340.0],  # 2: alligator_crack -> road.surface_damage.detected
                [300.0, 300.0, 420.0, 400.0],  # 3: pothole -> road.pothole.detected
            ],
            conf=[0.85, 0.91],
            cls=[2, 3],
        )
        mock_model = _MockYOLOModel(
            results=[_DummyResult(boxes, self.model_names)],
            names=self.model_names,
        )
        road_detector = RoadDefectDetector(
            model_path=self.dummy_weights,
            model_factory=lambda _: mock_model,
        )
        streams = {
            "CAM-FRONT": VideoStreamManager(
                source=0,
                camera_id="CAM-FRONT",
                capture_factory=lambda _: _FakeCapture(),
            )
        }
        db_path = Path(self._tmp_dir.name) / "pipeline_outbox.db"
        pipeline = EdgePipeline(
            config=PipelineConfig(
                device_id="BUS-909-EDGE-01",
                bus_id="BUS-909",
                alpr=ALPRConfig(enabled=False),
                outbox=OutboxConfig(db_path=db_path),
            ),
            streams=streams,
            detectors={"road_defect": road_detector},
        )
        stats = pipeline.run()
        self.assertEqual(stats.frames_processed, 1)
        self.assertEqual(stats.events_enqueued, 2)
        self.assertFalse(hasattr(pipeline, "latest_road_masks"))


if __name__ == "__main__":
    unittest.main()
