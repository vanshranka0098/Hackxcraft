"""
Unit Tests for Road Semantic Segmentation (`SegFormerRoadSegmenter`)
and EdgePipeline Sequential Road Mask Integration.
"""

import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict

import numpy as np

try:
    import torch  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional runtime dependency
    torch = None  # type: ignore[assignment]

from common.bbox import BBox
from common.types import Detection
from inference.base_detector import BaseDetector, DetectorConfig, ModelLoadError
from inference.road_segmenter import (
    RoadSegmentationConfig,
    SegFormerRoadSegmenter,
    resolve_torch_device,
)
from inference.stream_manager import FrameData, VideoStreamManager
from main import (
    ALPRConfig,
    EdgePipeline,
    OutboxConfig,
    PipelineConfig,
    RoadSegmentationModuleConfig,
)


class _MockSegFormerProcessor:
    def __call__(self, images: np.ndarray, return_tensors: str = "pt") -> Dict[str, Any]:
        # Return dummy pixel_values tensor
        return {"pixel_values": torch.zeros((1, 3, 64, 64), dtype=torch.float32)}


class _MockSegFormerModel:
    def __init__(self, id2label: Dict[Any, str], road_id_to_predict: int = 0) -> None:
        self.config = SimpleNamespace(id2label=id2label)
        self._road_id = road_id_to_predict

    def to(self, device: str) -> "_MockSegFormerModel":
        return self

    def eval(self) -> None:
        pass

    def __call__(self, **kwargs: Any) -> Any:
        # Output logits (1, 3, 16, 16) where bottom half has class `self._road_id`
        logits = torch.zeros((1, 3, 16, 16), dtype=torch.float32)
        logits[0, 1, :8, :] = 5.0   # top half -> class 1 (e.g., sky/sidewalk)
        logits[0, self._road_id, 8:, :] = 5.0  # bottom half -> road
        return SimpleNamespace(logits=logits)


class _FakeCapture:
    def __init__(self, frames: list[np.ndarray]) -> None:
        self._frames = list(frames)
        self._opened = True

    def isOpened(self) -> bool:
        return self._opened

    def read(self) -> tuple[bool, np.ndarray | None]:
        if not self._frames:
            return False, None
        return True, self._frames.pop(0)

    def release(self) -> None:
        self._opened = False


class _FakeTrafficDetector(BaseDetector):
    def __init__(self) -> None:
        super().__init__("traffic-fake", config=DetectorConfig(conf_threshold=0.5))

    def load(self) -> None:
        self._loaded = True

    def _predict_raw(
        self, image: np.ndarray, camera_id: str, timestamp: datetime
    ) -> list[Detection]:
        return [
            Detection(0, "pedestrian", 0.90, BBox(0.1, 0.2, 0.2, 0.5), camera_id, timestamp),
            Detection(2, "car", 0.88, BBox(0.4, 0.3, 0.6, 0.7), camera_id, timestamp),
        ]


class TestRoadSegmenter(unittest.TestCase):
    """Test suite for SegFormerRoadSegmenter and EdgePipeline integration."""

    def setUp(self) -> None:
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.model_dir = Path(self._tmp_dir.name) / "segformer_dummy"
        self.model_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(self._tmp_dir.name) / "seg_outbox.db"

    def tearDown(self) -> None:
        self._tmp_dir.cleanup()

    def test_missing_model_dir_raises_without_download(self) -> None:
        seg = SegFormerRoadSegmenter(model_path="nonexistent_segformer_dir")
        with self.assertRaises(ModelLoadError):
            seg.load()

    @unittest.skipUnless(torch is not None, "torch is not installed in this environment")
    def test_dynamic_id2label_resolution_and_missing_label(self) -> None:
        """Resolve 'road' dynamically even when its ID is non-zero (e.g. '2')."""
        id2label_custom = {"0": "sky", "1": "building", "2": "road"}
        seg = SegFormerRoadSegmenter(
            model_path=self.model_dir,
            processor_factory=lambda _: _MockSegFormerProcessor(),
            model_factory=lambda _: _MockSegFormerModel(id2label_custom, road_id_to_predict=2),
        )
        seg.load()
        self.assertEqual(seg.road_class_id, 2)

        frame = FrameData(
            image=np.zeros((120, 160, 3), dtype=np.uint8),
            camera_id="CAM-FRONT",
            frame_number=0,
            timestamp=datetime.now(timezone.utc),
        )
        res = seg.segment(frame)
        self.assertEqual(res.mask.shape, (120, 160))
        self.assertEqual(res.mask.dtype, np.uint8)
        self.assertEqual(res.road_class_id, 2)
        self.assertGreater(res.road_pixel_ratio, 0.4)
        self.assertLess(res.road_pixel_ratio, 0.6)

        # Missing target label raises ModelLoadError
        bad_seg = SegFormerRoadSegmenter(
            model_path=self.model_dir,
            processor_factory=lambda _: _MockSegFormerProcessor(),
            model_factory=lambda _: _MockSegFormerModel({"0": "sky", "1": "wall"}),
        )
        with self.assertRaises(ModelLoadError):
            bad_seg.load()

    @unittest.skipUnless(torch is not None, "torch is not installed in this environment")
    def test_resolve_torch_device_falls_back_to_cpu_safely(self) -> None:
        from unittest.mock import patch

        self.assertEqual(resolve_torch_device("cpu"), "cpu")
        with patch("torch.cuda.is_available", return_value=False):
            self.assertEqual(resolve_torch_device("auto"), "cpu")
            self.assertEqual(resolve_torch_device("cuda:0"), "cpu")
        if torch.cuda.is_available():
            self.assertEqual(resolve_torch_device("auto"), "cuda")
            self.assertEqual(resolve_torch_device("cuda:0"), "cuda:0")


if __name__ == "__main__":
    unittest.main()
