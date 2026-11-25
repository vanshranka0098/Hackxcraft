"""
MargDarshak - YOLO Object Detector Adapter

Wraps Ultralytics YOLO models (PyTorch .pt or exported .onnx) behind the
common `BaseDetector` interface, converting predictions into typed
MargDarshak `Detection` objects.

Never downloads weights automatically and supports dependency injection
for hardware-free, offline unit testing.
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from common.bbox import BBox
from common.types import Detection
from inference.base_detector import (
    BaseDetector,
    DependencyUnavailableError,
    DetectorConfig,
    InferenceError,
    ModelLoadError,
)

logger = logging.getLogger(__name__)


def _to_numpy_1d(value: Any) -> np.ndarray:
    """Convert a tensor, list, or ndarray to a 1D NumPy float array."""
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    if hasattr(value, "numpy"):
        value = value.numpy()
    return np.asarray(value, dtype=np.float64).reshape(-1)


def _to_numpy_2d(value: Any) -> np.ndarray:
    """Convert a tensor, list, or ndarray to a 2D (N, 4) NumPy float array."""
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    if hasattr(value, "numpy"):
        value = value.numpy()
    arr = np.asarray(value, dtype=np.float64)
    if arr.size == 0:
        return np.empty((0, 4), dtype=np.float64)
    return arr.reshape(-1, 4)


class YOLODetector(BaseDetector):
    """
    Ultralytics YOLO inference adapter implementing `BaseDetector`.
    """

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "yolo-detector",
        model_version: str = "0.1.0",
        config: Optional[DetectorConfig] = None,
        model_factory: Optional[Callable[[str], Any]] = None,
        normalize_boxes: bool = True,
    ) -> None:
        """
        Initialize the YOLO detector wrapper without loading weights yet.

        Args:
            model_path: Local filesystem path to a trained/exported model file.
            model_name: Logical model name for provenance metadata.
            model_version: Model version string for provenance metadata.
            config: Shared DetectorConfig (conf, iou, imgsz, allowed_classes, device).
            model_factory: Optional callable `(path: str) -> model` for testing/DI.
            normalize_boxes: If True, converts pixel coordinates to [0.0, 1.0].
        """
        super().__init__(
            model_name=model_name,
            model_version=model_version,
            config=config,
        )
        self.model_path = Path(model_path)
        self._model_factory = model_factory
        self.normalize_boxes = normalize_boxes
        self._model: Any = None

    def load(self) -> None:
        """
        Load a local YOLO model file.

        Strictly checks that `model_path` exists on disk first so Ultralytics
        never attempts an automatic network weight download.
        """
        if self._loaded and self._model is not None:
            return

        if not self.model_path.is_file():
            raise ModelLoadError(
                f"Local YOLO model file not found at '{self.model_path}'. "
                "Automatic weight downloading is disabled."
            )

        factory = self._model_factory
        if factory is None:
            try:
                from ultralytics import YOLO  # type: ignore[import-not-found]

                factory = YOLO
            except ImportError as exc:
                raise DependencyUnavailableError(
                    "The 'ultralytics' package is not installed in this environment. "
                    "Install it when ready to run real YOLO inference."
                ) from exc

        try:
            self._model = factory(str(self.model_path))
            self._loaded = True
            logger.info(
                "Loaded YOLO model '%s' (v%s) from %s",
                self.model_name,
                self.model_version,
                self.model_path,
            )
        except Exception as exc:
            self._model = None
            self._loaded = False
            raise ModelLoadError(
                f"Failed to load YOLO model from '{self.model_path}': {exc}"
            ) from exc

    def unload(self) -> None:
        """Release model reference."""
        self._model = None
        super().unload()

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        """
        Run YOLO prediction and map Results into MargDarshak `Detection` objects.
        """
        if self._model is None:
            raise ModelLoadError("YOLO model is not initialized")

        try:
            predict_fn = getattr(self._model, "predict", self._model)
            results = predict_fn(
                image,
                conf=self.config.conf_threshold,
                iou=self.config.iou_threshold,
                imgsz=self.config.imgsz,
                device=self.config.device,
                verbose=False,
            )
        except Exception as exc:
            raise InferenceError(
                f"YOLO inference failed on camera '{camera_id}': {exc}"
            ) from exc

        if not results:
            return []

        result = results[0]
        boxes = getattr(result, "boxes", None)
        if boxes is None or len(boxes) == 0:
            return []

        xyxy = _to_numpy_2d(boxes.xyxy)
        confs = _to_numpy_1d(boxes.conf)
        clss = _to_numpy_1d(boxes.cls)

        names: Dict[int, str] = (
            getattr(result, "names", None)
            or getattr(self._model, "names", None)
            or {}
        )

        frame_height = float(image.shape[0])
        frame_width = float(image.shape[1])
        detections: List[Detection] = []

        for idx in range(len(confs)):
            x1, y1, x2, y2 = xyxy[idx]
            conf = float(confs[idx])
            cls_id = int(clss[idx])
            cls_name = str(names.get(cls_id, f"class_{cls_id}"))

            # Clip to valid image pixel boundaries
            bbox = BBox(
                x1=float(x1),
                y1=float(y1),
                x2=float(x2),
                y2=float(y2),
            ).clip(0.0, 0.0, frame_width, frame_height)

            # Skip degenerate zero-area boxes after clipping
            if bbox.width <= 0.0 or bbox.height <= 0.0:
                continue

            if self.normalize_boxes:
                bbox = bbox.normalize(
                    frame_width=frame_width,
                    frame_height=frame_height,
                )

            detections.append(
                Detection(
                    class_id=cls_id,
                    class_name=cls_name,
                    confidence=max(0.0, min(1.0, conf)),
                    bounding_box=bbox,
                    camera_id=camera_id,
                    timestamp=timestamp,
                )
            )

        return detections
