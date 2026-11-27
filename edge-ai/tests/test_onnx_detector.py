"""
Unit Tests for ONNX Runtime Inference Backend (`ONNXDetector`).
"""

import builtins
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Sequence
from unittest.mock import patch

import numpy as np

from inference.base_detector import (
    DependencyUnavailableError,
    DetectorConfig,
    InferenceError,
    ModelLoadError,
)
from inference.onnx_detector import ONNXConfig, ONNXDetector


class _MockInputMeta:
    def __init__(self, name: str, shape: List[Any]) -> None:
        self.name = name
        self.shape = shape


class _MockONNXSession:
    """In-memory mock of `onnxruntime.InferenceSession`."""

    def __init__(
        self,
        outputs: List[np.ndarray],
        input_shape: List[Any] | None = None,
        providers: Sequence[str] = ("CPUExecutionProvider",),
    ) -> None:
        self._outputs = outputs
        self._input_shape = input_shape or [1, 3, 640, 640]
        self._providers = list(providers)
        self.last_feed: Dict[str, np.ndarray] = {}

    def get_inputs(self) -> List[_MockInputMeta]:
        return [_MockInputMeta("images", self._input_shape)]

    def get_providers(self) -> List[str]:
        return list(self._providers)

    def run(self, output_names: Any, input_feed: Dict[str, np.ndarray]) -> List[np.ndarray]:
        self.last_feed = input_feed
        return self._outputs


class TestONNXDetector(unittest.TestCase):
    """Test suite for ONNXDetector preprocessing, postprocessing, providers, and lifecycle."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.dummy_onnx = Path(self._tmp_dir.name) / "dummy_model.onnx"
        self.dummy_onnx.write_bytes(b"mock-onnx-bytes")
        self.t0 = datetime(2026, 11, 25, 16, 10, 0, tzinfo=timezone.utc)

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_missing_model_file_raises_model_load_error(self) -> None:
        """Missing local .onnx file raises ModelLoadError without auto-download."""
        det = ONNXDetector(model_path="nonexistent_model.onnx")
        with self.assertRaises(ModelLoadError):
            det.load()

    def test_missing_onnxruntime_dependency_raises(self) -> None:
        """Missing `onnxruntime` package raises DependencyUnavailableError."""
        det = ONNXDetector(model_path=self.dummy_onnx)
        real_import = builtins.__import__

        def mock_import(name: str, *args: Any, **kwargs: Any) -> Any:
            if name == "onnxruntime":
                raise ImportError("No module named 'onnxruntime'")
            return real_import(name, *args, **kwargs)

        with patch("builtins.__import__", side_effect=mock_import):
            with self.assertRaises(DependencyUnavailableError):
                det.load()

    def test_load_unload_lifecycle_and_cpu_provider(self) -> None:
        """Verify load(), active_providers, context manager, and unload()."""
        session = _MockONNXSession(outputs=[], providers=["CPUExecutionProvider"])
        det = ONNXDetector(
            model_path=self.dummy_onnx,
            session_factory=lambda path, provs: session,
            available_providers_fn=lambda: ["CPUExecutionProvider"],
        )

        self.assertFalse(det.is_loaded)
        with det:
            self.assertTrue(det.is_loaded)
            self.assertEqual(det.active_providers, ("CPUExecutionProvider",))

        self.assertFalse(det.is_loaded)
        with self.assertRaises(ModelLoadError):
            det.predict(np.zeros((100, 100, 3), dtype=np.uint8), camera_id="CAM-FRONT")

    def test_unavailable_requested_provider_and_optional_fallback(self) -> None:
        """
        Requesting CUDAExecutionProvider when only CPU is available must fail loudly
        by default, and only fall back to CPU when allow_provider_fallback=True.
        """
        session = _MockONNXSession(outputs=[], providers=["CPUExecutionProvider"])

        det_strict = ONNXDetector(
            model_path=self.dummy_onnx,
            onnx_config=ONNXConfig(providers=("CUDAExecutionProvider",), allow_provider_fallback=False),
            session_factory=lambda path, provs: session,
            available_providers_fn=lambda: ["CPUExecutionProvider"],
        )
        with self.assertRaises(DependencyUnavailableError):
            det_strict.load()

        det_fallback = ONNXDetector(
            model_path=self.dummy_onnx,
            onnx_config=ONNXConfig(
                providers=("CUDAExecutionProvider", "CPUExecutionProvider"),
                allow_provider_fallback=True,
            ),
            session_factory=lambda path, provs: session,
            available_providers_fn=lambda: ["CPUExecutionProvider"],
        )
        det_fallback.load()
        self.assertEqual(det_fallback.active_providers, ("CPUExecutionProvider",))

    def test_preprocessing_bgr_rgb_nchw_nhwc_and_normalization(self) -> None:
        """Verify NCHW/NHWC tensor layouts, BGR->RGB swap, and [0, 1] normalization."""
        # BGR image: Blue=10, Green=20, Red=200
        bgr_img = np.zeros((32, 32, 3), dtype=np.uint8)
        bgr_img[:, :] = [10, 20, 200]

        # Case 1: NCHW + RGB + normalized
        sess_nchw = _MockONNXSession(outputs=[], input_shape=[1, 3, 32, 32])
        det_nchw = ONNXDetector(
            model_path=self.dummy_onnx,
            config=DetectorConfig(imgsz=32),
            onnx_config=ONNXConfig(input_layout="NCHW", color_format="RGB", normalize_pixels=True, letterbox=False),
            session_factory=lambda p, pr: sess_nchw,
            available_providers_fn=lambda: ["CPUExecutionProvider"],
        )
        det_nchw.load()
        det_nchw.predict(bgr_img, camera_id="CAM-FRONT")
        tensor = sess_nchw.last_feed["images"]
        self.assertEqual(tensor.shape, (1, 3, 32, 32))
        self.assertEqual(tensor.dtype, np.float32)
        # Channel 0 is Red (200/255), Channel 2 is Blue (10/255)
        self.assertAlmostEqual(float(tensor[0, 0, 0, 0]), 200.0 / 255.0, places=4)
        self.assertAlmostEqual(float(tensor[0, 2, 0, 0]), 10.0 / 255.0, places=4)

        # Case 2: NHWC + BGR + unnormalized
        sess_nhwc = _MockONNXSession(outputs=[], input_shape=[1, 32, 32, 3])
        det_nhwc = ONNXDetector(
            model_path=self.dummy_onnx,
            config=DetectorConfig(imgsz=32),
            onnx_config=ONNXConfig(input_layout="NHWC", color_format="BGR", normalize_pixels=False, letterbox=False),
            session_factory=lambda p, pr: sess_nhwc,
            available_providers_fn=lambda: ["CPUExecutionProvider"],
        )
        det_nhwc.load()
        det_nhwc.predict(bgr_img, camera_id="CAM-FRONT")
        tensor_nhwc = sess_nhwc.last_feed["images"]
        self.assertEqual(tensor_nhwc.shape, (1, 32, 32, 3))
        self.assertAlmostEqual(float(tensor_nhwc[0, 0, 0, 0]), 10.0, places=4)

    def test_yolo_raw_output_nms_filtering_and_clipping(self) -> None:
        """
        Verify yolo_raw (1, 4+nc, anchors) parsing, NMS suppression,
        confidence/class filtering, and boundary clipping.
        """
        # 2 classes (0: pothole, 1: car), 4 anchors -> shape (1, 6, 4)
        # Anchor 0: pothole at center (320, 320), size (200, 200), conf=0.92
        # Anchor 1: overlapping pothole at (325, 325), size (200, 200), conf=0.80 -> suppressed by NMS
        # Anchor 2: car at (500, 500), size (100, 100), conf=0.88 -> filtered by allowed_classes=['pothole']
        # Anchor 3: pothole at (100, 100), size (50, 50), conf=0.30 -> filtered by conf_threshold=0.50
        raw_out = np.array(
            [
                [
                    [320.0, 325.0, 500.0, 100.0],  # cx
                    [320.0, 325.0, 500.0, 100.0],  # cy
                    [200.0, 200.0, 100.0, 50.0],   # w
                    [200.0, 200.0, 100.0, 50.0],   # h
                    [0.92, 0.80, 0.05, 0.30],      # class 0 (pothole)
                    [0.02, 0.05, 0.88, 0.10],      # class 1 (car)
                ]
            ],
            dtype=np.float32,
        )
        sess = _MockONNXSession(outputs=[raw_out], input_shape=[1, 3, 640, 640])
        det = ONNXDetector(
            model_path=self.dummy_onnx,
            config=DetectorConfig(
                conf_threshold=0.50,
                iou_threshold=0.45,
                imgsz=640,
                allowed_classes=["pothole"],
            ),
            onnx_config=ONNXConfig(letterbox=False, output_format="yolo_raw"),
            class_names={0: "pothole", 1: "car"},
            session_factory=lambda p, pr: sess,
            available_providers_fn=lambda: ["CPUExecutionProvider"],
        )
        det.load()

        results = det.predict(
            np.zeros((640, 640, 3), dtype=np.uint8),
            camera_id="CAM-FRONT",
            timestamp=self.t0,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].class_name, "pothole")
        self.assertAlmostEqual(results[0].confidence, 0.92, places=4)
        self.assertAlmostEqual(results[0].bounding_box.x1, 220.0 / 640.0, places=4)
        self.assertAlmostEqual(results[0].bounding_box.y1, 220.0 / 640.0, places=4)
        self.assertAlmostEqual(results[0].bounding_box.x2, 420.0 / 640.0, places=4)
        self.assertAlmostEqual(results[0].bounding_box.y2, 420.0 / 640.0, places=4)

    def test_nms_boxes_output_and_letterbox_unscaling(self) -> None:
        """
        Verify nms_boxes (1, N, 6) output and letterbox coordinate inversion
        on a non-square 480x640 (H x W) image resized to 640x640 (pad_y=80).
        """
        # In 640x640 letterboxed canvas: x=[64, 320], y=[80, 560] -> maps to x=[0.1, 0.5], y=[0.0, 1.0]
        nms_out = np.array(
            [[[64.0, 80.0, 320.0, 560.0, 0.89, 2.0]]],
            dtype=np.float32,
        )
        sess = _MockONNXSession(outputs=[nms_out], input_shape=[1, 3, 640, 640])
        det = ONNXDetector(
            model_path=self.dummy_onnx,
            config=DetectorConfig(conf_threshold=0.50, imgsz=640),
            onnx_config=ONNXConfig(letterbox=True, output_format="auto"),
            class_names={2: "car"},
            session_factory=lambda p, pr: sess,
            available_providers_fn=lambda: ["CPUExecutionProvider"],
        )
        det.load()

        results = det.predict(
            np.zeros((480, 640, 3), dtype=np.uint8),
            camera_id="CAM-FRONT",
            timestamp=self.t0,
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].class_name, "car")
        self.assertAlmostEqual(results[0].bounding_box.x1, 0.1, places=4)
        self.assertAlmostEqual(results[0].bounding_box.y1, 0.0, places=4)
        self.assertAlmostEqual(results[0].bounding_box.x2, 0.5, places=4)
        self.assertAlmostEqual(results[0].bounding_box.y2, 1.0, places=4)

    def test_empty_and_malformed_outputs_and_invalid_frames(self) -> None:
        """Empty outputs return [], malformed shapes raise InferenceError, invalid frames raise."""
        sess_empty = _MockONNXSession(outputs=[np.empty((1, 0, 6), dtype=np.float32)])
        det = ONNXDetector(
            model_path=self.dummy_onnx,
            session_factory=lambda p, pr: sess_empty,
            available_providers_fn=lambda: ["CPUExecutionProvider"],
        )
        det.load()
        valid_frame = np.zeros((100, 100, 3), dtype=np.uint8)
        self.assertEqual(det.predict(valid_frame, camera_id="CAM-FRONT"), [])

        with self.assertRaises(TypeError):
            det.predict(None, camera_id="CAM-FRONT")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            det.predict(np.array([], dtype=np.uint8), camera_id="CAM-FRONT")

        # Malformed 1D output
        sess_bad = _MockONNXSession(outputs=[np.zeros((10,), dtype=np.float32)])
        det_bad = ONNXDetector(
            model_path=self.dummy_onnx,
            session_factory=lambda p, pr: sess_bad,
            available_providers_fn=lambda: ["CPUExecutionProvider"],
        )
        det_bad.load()
        with self.assertRaises(InferenceError):
            det_bad.predict(valid_frame, camera_id="CAM-FRONT")


if __name__ == "__main__":
    unittest.main()
