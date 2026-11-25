"""
Unit Tests for Vigilant ALPR Plate Detection, OCR, and On-Demand Pipeline.
"""

import builtins
import importlib.util
import sys
import tempfile
import unittest
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
from unittest.mock import patch

import numpy as np

from common.bbox import BBox
from common.types import Detection
from inference.base_detector import DependencyUnavailableError
from inference.stream_manager import FrameData

_EVENT_GEN_DIR = str(Path(__file__).resolve().parent.parent / "event-generator")
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

from builder import DeviceInfo, EventBuilder, LocationInfo, SourceInfo
from validator import is_valid_event

_ALPR_DIR = str(Path(__file__).resolve().parent.parent / "models" / "vigilant-alpr")
if _ALPR_DIR not in sys.path:
    sys.path.insert(0, _ALPR_DIR)

from controller import (
    BufferConfig,
    FrameRingBuffer,
    IncidentCrop,
    IncidentTriggerController,
)
from ocr import (
    BasePlateDetector,
    BasePlateOCR,
    EasyOCRBackend,
    OCRConfig,
    PlateDetection,
    VigilantALPRPipeline,
    YOLOPlateDetector,
    preprocess_plate_image,
    sanitize_plate_text,
)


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


class _MockYOLOPlateModel:
    def __init__(self, results: List[_DummyResult], names: Dict[int, str]) -> None:
        self._results = results
        self.names = names

    def predict(self, source: np.ndarray, **kwargs: Any) -> List[_DummyResult]:
        return self._results


class _MockPlateDetector(BasePlateDetector):
    def __init__(self, plate_det: Optional[PlateDetection]) -> None:
        self._plate_det = plate_det
        self.call_count = 0

    def detect_plate(self, crop: IncidentCrop) -> Optional[PlateDetection]:
        self.call_count += 1
        return self._plate_det


class _MockOCR(BasePlateOCR):
    def __init__(self, text: str, confidence: float, config: Optional[OCRConfig] = None) -> None:
        super().__init__(config=config)
        self._text = text
        self._confidence = confidence
        self.call_count = 0

    def _recognize_raw(self, image: np.ndarray) -> Tuple[str, float]:
        self.call_count += 1
        return self._text, self._confidence


class TestVigilantALPROCR(unittest.TestCase):
    """Test suite for Task 4.2: Plate Detection, OCR, and On-Demand Pipeline."""

    def setUp(self) -> None:
        self.t0 = datetime(2026, 11, 25, 16, 0, 0, tzinfo=timezone.utc)
        self.builder = EventBuilder(
            device=DeviceInfo(device_id="BUS-505-EDGE-01", bus_id="BUS-505")
        )

    def _make_crop(self, event_id: Optional[str] = None) -> IncidentCrop:
        return IncidentCrop(
            crop_image=np.full((100, 200, 3), 180, dtype=np.uint8),
            related_event_id=event_id or str(uuid.uuid4()),
            camera_id="CAM-FRONT",
            timestamp=self.t0,
            bounding_box=BBox(0.2, 0.3, 0.6, 0.7),
            pixel_bbox=BBox(200.0, 300.0, 600.0, 700.0),
            class_name="car",
            track_id="track-front-00042",
        )

    def test_yolo_plate_detector_success_and_no_plate(self) -> None:
        """YOLOPlateDetector detects plate region inside IncidentCrop and handles empty results."""
        with tempfile.TemporaryDirectory() as tmp_dir:
            dummy_weights = Path(tmp_dir) / "plate_detector_dummy.pt"
            dummy_weights.write_bytes(b"placeholder")

            names = {0: "license_plate"}
            boxes = _DummyBoxes(
                xyxy=[[40.0, 50.0, 140.0, 80.0]],
                conf=[0.91],
                cls=[0],
            )
            mock_model = _MockYOLOPlateModel([_DummyResult(boxes, names)], names)

            detector = YOLOPlateDetector(
                model_path=dummy_weights,
                conf_threshold=0.80,
                model_factory=lambda _: mock_model,
            )
            crop = self._make_crop()
            plate = detector.detect_plate(crop)
            self.assertIsNotNone(plate)
            assert plate is not None
            self.assertAlmostEqual(plate.confidence, 0.91, places=4)
            self.assertAlmostEqual(plate.bounding_box.x1, 0.2)
            self.assertAlmostEqual(plate.bounding_box.y1, 0.5)
            self.assertAlmostEqual(plate.bounding_box.x2, 0.7)
            self.assertAlmostEqual(plate.bounding_box.y2, 0.8)

            # Empty predictions -> None
            empty_model = _MockYOLOPlateModel([], names)
            detector_empty = YOLOPlateDetector(
                model_path=dummy_weights,
                model_factory=lambda _: empty_model,
            )
            self.assertIsNone(detector_empty.detect_plate(crop))

    def test_preprocess_and_sanitize_plate_text(self) -> None:
        """Verify OpenCV plate preprocessing output shape/dtype and text sanitization."""
        raw_img = np.full((30, 120, 3), 128, dtype=np.uint8)
        processed = preprocess_plate_image(raw_img, target_height=64)
        self.assertEqual(processed.ndim, 2)
        self.assertEqual(processed.shape[0], 64)
        self.assertEqual(processed.dtype, np.uint8)

        self.assertEqual(sanitize_plate_text("xx-00 yy 0000"), "XX00YY0000")

    def test_ocr_success_and_event_generation(self) -> None:
        """Valid crop + plate detection + OCR emits a contract-valid vehicle.plate.read event."""
        crop = self._make_crop()
        plate_det = PlateDetection(bounding_box=BBox(0.25, 0.5, 0.75, 0.8), confidence=0.93)
        mock_detector = _MockPlateDetector(plate_det)
        mock_ocr = _MockOCR(text="XX-00-YY-0000", confidence=0.88)

        pipeline = VigilantALPRPipeline(
            plate_detector=mock_detector,
            ocr_engine=mock_ocr,
            event_builder=self.builder,
        )

        loc = LocationInfo(latitude=21.1702, longitude=72.8311)
        result = pipeline.process_crop(crop, location=loc)
        self.assertIsNotNone(result)
        assert result is not None

        self.assertTrue(result.plate_detected)
        self.assertEqual(result.plate_text, "XX00YY0000")
        self.assertEqual(result.review_status, "unverified")
        self.assertAlmostEqual(result.plate_detection_confidence, 0.93, places=4)
        self.assertAlmostEqual(result.ocr_confidence, 0.88, places=4)
        self.assertEqual(result.related_event_id, crop.related_event_id)
        self.assertEqual(result.track_id, "track-front-00042")

        # Full-frame mapped bbox: parent [0.2, 0.3, 0.6, 0.7] (w=0.4, h=0.4)
        # x1 = 0.2 + 0.25*0.4 = 0.30, y1 = 0.3 + 0.5*0.4 = 0.50
        assert result.plate_bbox is not None
        self.assertAlmostEqual(result.plate_bbox.x1, 0.30)
        self.assertAlmostEqual(result.plate_bbox.y1, 0.50)

        # Contract validation check
        assert result.event is not None
        valid, err = is_valid_event(result.event)
        self.assertTrue(valid, msg=f"Invalid ALPR event: {err}")
        self.assertEqual(result.event["event_type"], "vehicle.plate.read")
        self.assertEqual(result.event["attributes"]["review_status"], "unverified")
        self.assertEqual(result.event["attributes"]["plate_text"], "XX00YY0000")
        self.assertEqual(result.event["attributes"]["related_event_id"], crop.related_event_id)
        self.assertTrue(result.event["privacy"]["contains_license_plate"])
        self.assertTrue(result.event["privacy"]["contains_personal_data"])

    def test_no_plate_detected_marks_unreadable_and_skips_event(self) -> None:
        """If no plate is detected, OCR is not called and no event is generated."""
        crop = self._make_crop()
        mock_detector = _MockPlateDetector(None)
        mock_ocr = _MockOCR(text="XX00YY0000", confidence=0.95)

        pipeline = VigilantALPRPipeline(mock_detector, mock_ocr, self.builder)
        result = pipeline.process_crop(crop)
        assert result is not None
        self.assertFalse(result.plate_detected)
        self.assertIsNone(result.plate_text)
        self.assertEqual(result.review_status, "unreadable")
        self.assertIsNone(result.event)
        self.assertEqual(mock_ocr.call_count, 0)

    def test_low_confidence_or_unreadable_ocr_marks_unreadable(self) -> None:
        """Low OCR confidence or too-short text returns review_status='unreadable' and no event."""
        crop = self._make_crop()
        plate_det = PlateDetection(bounding_box=BBox(0.2, 0.4, 0.8, 0.7), confidence=0.90)

        # Case 1: Low OCR confidence (0.50 < 0.75)
        pipeline_low = VigilantALPRPipeline(
            _MockPlateDetector(plate_det),
            _MockOCR(text="XX00YY0000", confidence=0.50, config=OCRConfig(min_ocr_confidence=0.75)),
            self.builder,
        )
        res_low = pipeline_low.process_crop(crop)
        assert res_low is not None
        self.assertTrue(res_low.plate_detected)
        self.assertIsNone(res_low.plate_text)
        self.assertEqual(res_low.review_status, "unreadable")
        self.assertIsNone(res_low.event)

        # Case 2: Unreadable / empty text
        pipeline_empty = VigilantALPRPipeline(
            _MockPlateDetector(plate_det),
            _MockOCR(text="???", confidence=0.92),
            self.builder,
        )
        res_empty = pipeline_empty.process_crop(self._make_crop())
        assert res_empty is not None
        self.assertIsNone(res_empty.plate_text)
        self.assertEqual(res_empty.review_status, "unreadable")
        self.assertIsNone(res_empty.event)

    def test_invalid_inputs_and_invalid_bboxes_rejected(self) -> None:
        """Invalid images return unreadable OCRResult; invalid PlateDetection raises ValueError."""
        mock_ocr = _MockOCR("XX00YY0000", 0.9)
        self.assertFalse(mock_ocr.recognize(np.array([], dtype=np.uint8)).readable)
        self.assertFalse(mock_ocr.recognize(None).readable)  # type: ignore[arg-type]

        with self.assertRaises(ValueError):
            PlateDetection(bounding_box=BBox(0.1, 0.1, 0.1, 0.5), confidence=0.9)
        with self.assertRaises(ValueError):
            PlateDetection(bounding_box=BBox(0.1, 0.1, 0.5, 0.5), confidence=1.2)

    def test_duplicate_crop_suppressed(self) -> None:
        """Processing the exact same IncidentCrop twice skips the duplicate."""
        crop = self._make_crop()
        plate_det = PlateDetection(bounding_box=BBox(0.2, 0.4, 0.8, 0.7), confidence=0.90)
        mock_det = _MockPlateDetector(plate_det)
        mock_ocr = _MockOCR("XX00YY0000", 0.90)

        pipeline = VigilantALPRPipeline(mock_det, mock_ocr, self.builder)
        first = pipeline.process_crop(crop)
        second = pipeline.process_crop(crop)

        self.assertIsNotNone(first)
        self.assertIsNone(second)
        self.assertEqual(mock_det.call_count, 1)
        self.assertEqual(mock_ocr.call_count, 1)

    def test_on_demand_trigger_controller_integration(self) -> None:
        """Pipeline stays idle until IncidentTriggerController receives incident.candidate."""
        buf = FrameRingBuffer()
        controller = IncidentTriggerController(frame_buffer=buf)

        mock_det = _MockPlateDetector(
            PlateDetection(bounding_box=BBox(0.2, 0.4, 0.8, 0.7), confidence=0.92)
        )
        mock_ocr = _MockOCR("XX00YY0000", 0.89)
        pipeline = VigilantALPRPipeline(mock_det, mock_ocr, self.builder)

        # Push normal frame, no trigger -> ALPR remains completely idle
        frame = FrameData(
            image=np.full((100, 200, 3), 150, dtype=np.uint8),
            camera_id="CAM-FRONT",
            frame_number=1,
            timestamp=self.t0,
        )
        buf.push(frame)
        self.assertEqual(pipeline.process_pending_triggers(controller), [])
        self.assertEqual(mock_det.call_count, 0)

        # Now send an authorized incident.candidate event
        det = Detection(2, "car", 0.90, BBox(0.2, 0.3, 0.6, 0.8), "CAM-FRONT", self.t0, track_id="track-front-00007")
        trigger_event = self.builder.build_event(
            event_type="incident.candidate",
            source=SourceInfo("CAM-FRONT", "traffic_safety", "traffic-yolo", "0.1.0"),
            detections=[det],
            severity="high",
            attributes={"incident_kind": "possible_collision", "trigger_rule": "v1", "review_status": "pending"},
            event_time=self.t0,
        )
        controller.handle_trigger(trigger_event)

        results = pipeline.process_pending_triggers(controller)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].plate_text, "XX00YY0000")
        self.assertEqual(controller.pending_crop_count, 0)

    def test_easyocr_backend_with_mock_reader_and_missing_dependency(self) -> None:
        """EasyOCRBackend works with injected reader_factory and raises cleanly if missing."""
        class _FakeEasyOCRReader:
            def readtext(self, image: np.ndarray, **kwargs: Any) -> List[Any]:
                return [([[0, 0], [10, 0], [10, 10], [0, 10]], "XX00YY0000", 0.91)]

        backend = EasyOCRBackend(reader_factory=lambda: _FakeEasyOCRReader())
        res = backend.recognize(np.full((40, 120, 3), 200, dtype=np.uint8))
        self.assertTrue(res.readable)
        self.assertEqual(res.text, "XX00YY0000")
        self.assertAlmostEqual(res.confidence, 0.91)

        # Missing easyocr dependency check
        backend_missing = EasyOCRBackend()
        real_import = builtins.__import__

        def mock_import(name: str, *args: Any, **kwargs: Any) -> Any:
            if name == "easyocr":
                raise ImportError("No module named 'easyocr'")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=mock_import):
            with self.assertRaises(DependencyUnavailableError):
                backend_missing.recognize(np.full((40, 120, 3), 200, dtype=np.uint8))


if __name__ == "__main__":
    unittest.main()
