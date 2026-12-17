"""
MargDarshak - Base Inference Engine Interface

Defines the abstract contract (`BaseDetector`) and shared configuration/errors
for all Edge AI object detection wrappers (Road Defect, Traffic & Safety,
Infrastructure, and ALPR plate localization).
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence, Union

import numpy as np

from common.types import Detection
from inference.stream_manager import FrameData

logger = logging.getLogger(__name__)


class InferenceError(Exception):
    """Base exception for Edge AI inference errors."""


class ModelLoadError(InferenceError):
    """Raised when a model cannot be loaded or inference is called before loading."""


class DependencyUnavailableError(InferenceError):
    """Raised when an optional ML runtime dependency (e.g. ultralytics) is missing."""


@dataclass(frozen=True)
class DetectorConfig:
    """
    Shared inference configuration for object detectors.

    Attributes:
        conf_threshold: Minimum confidence score in [0.0, 1.0] to retain a detection.
        iou_threshold: Non-Maximum Suppression (NMS) IoU threshold in [0.0, 1.0].
        imgsz: Square inference input size in pixels (must be > 0).
        allowed_classes: Optional sequence of class names to keep. If None, keeps all.
        device: Execution device identifier (e.g. 'cpu', 'cuda:0').
    """

    conf_threshold: float = 0.25
    iou_threshold: float = 0.45
    imgsz: int = 640
    allowed_classes: Optional[Sequence[str]] = None
    class_conf_thresholds: Optional[Dict[str, float]] = None
    device: str = "cpu"

    def __post_init__(self) -> None:
        if not (0.0 <= self.conf_threshold <= 1.0):
            raise ValueError(
                f"conf_threshold must be in [0.0, 1.0], got {self.conf_threshold}"
            )
        if not (0.0 <= self.iou_threshold <= 1.0):
            raise ValueError(
                f"iou_threshold must be in [0.0, 1.0], got {self.iou_threshold}"
            )
        if self.imgsz <= 0:
            raise ValueError(f"imgsz must be > 0, got {self.imgsz}")
        if self.allowed_classes is not None:
            object.__setattr__(self, "allowed_classes", tuple(self.allowed_classes))
        if self.class_conf_thresholds is not None:
            validated: Dict[str, float] = {}
            for cname, cthresh in self.class_conf_thresholds.items():
                if not (0.0 <= float(cthresh) <= 1.0):
                    raise ValueError(
                        f"class_conf_thresholds['{cname}'] must be in [0.0, 1.0], got {cthresh}"
                    )
                validated[str(cname)] = float(cthresh)
            object.__setattr__(self, "class_conf_thresholds", validated)


def validate_frame_array(frame: Any) -> np.ndarray:
    """
    Validate that `frame` is a non-empty 2D or 3D NumPy image array.
    """
    if not isinstance(frame, np.ndarray):
        raise TypeError(
            f"Frame input must be a numpy.ndarray or FrameData, got {type(frame).__name__}"
        )
    if frame.size == 0:
        raise ValueError("Frame image array cannot be empty")
    if frame.ndim not in (2, 3):
        raise ValueError(
            f"Frame image must be 2D (H, W) or 3D (H, W, C), got shape {frame.shape}"
        )
    if frame.shape[0] <= 0 or frame.shape[1] <= 0:
        raise ValueError(f"Frame dimensions must be positive, got shape {frame.shape}")
    if frame.ndim == 3 and frame.shape[2] not in (1, 3, 4):
        raise ValueError(
            f"3D frame must have 1, 3, or 4 channels, got {frame.shape[2]}"
        )
    return frame


class BaseDetector(ABC):
    """
    Abstract base class for all MargDarshak Edge AI object detectors.
    """

    def __init__(
        self,
        model_name: str,
        model_version: str = "0.1.0",
        config: Optional[DetectorConfig] = None,
    ) -> None:
        if not model_name or not model_name.strip():
            raise ValueError("model_name cannot be empty")
        if not model_version or not model_version.strip():
            raise ValueError("model_version cannot be empty")

        self.model_name = model_name
        self.model_version = model_version
        self.config = config or DetectorConfig()
        self._loaded: bool = False

    @property
    def is_loaded(self) -> bool:
        """Return True if the underlying model is loaded and ready for inference."""
        return self._loaded

    @abstractmethod
    def load(self) -> None:
        """
        Load model weights and initialize the inference runtime.
        Raises ModelLoadError or DependencyUnavailableError on failure.
        """

    @abstractmethod
    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        """
        Execute model inference on a validated BGR image array.
        """

    def unload(self) -> None:
        """Release model resources."""
        self._loaded = False

    def predict(
        self,
        frame: Union[np.ndarray, FrameData],
        camera_id: Optional[str] = None,
        timestamp: Optional[datetime] = None,
    ) -> List[Detection]:
        """
        Run object detection on a frame and return filtered MargDarshak `Detection`s.

        Args:
            frame: Either a `FrameData` instance or a raw `np.ndarray` image.
            camera_id: Required when `frame` is a raw `np.ndarray`.
            timestamp: Optional UTC timestamp (defaults to FrameData.timestamp or now).

        Returns:
            List of `Detection` objects passing confidence and class filters.
        """
        if not self.is_loaded:
            raise ModelLoadError(
                f"Detector '{self.model_name}' is not loaded. Call load() first."
            )

        if isinstance(frame, FrameData):
            image = validate_frame_array(frame.image)
            resolved_camera_id = camera_id or frame.camera_id
            resolved_timestamp = timestamp or frame.timestamp
        else:
            image = validate_frame_array(frame)
            if not camera_id or not camera_id.strip():
                raise ValueError(
                    "camera_id must be provided when passing a raw numpy array"
                )
            resolved_camera_id = camera_id
            resolved_timestamp = timestamp or datetime.now(timezone.utc)

        if resolved_timestamp.tzinfo is None:
            resolved_timestamp = resolved_timestamp.replace(tzinfo=timezone.utc)

        raw_detections = self._predict_raw(
            image=image,
            camera_id=resolved_camera_id,
            timestamp=resolved_timestamp,
        )

        # Apply consistent confidence and class filtering across all backends
        allowed = (
            set(self.config.allowed_classes)
            if self.config.allowed_classes is not None
            else None
        )
        filtered: List[Detection] = []
        for det in raw_detections:
            min_conf = (
                self.config.class_conf_thresholds.get(
                    det.class_name, self.config.conf_threshold
                )
                if self.config.class_conf_thresholds
                else self.config.conf_threshold
            )
            if det.confidence < min_conf:
                continue
            if allowed is not None and det.class_name not in allowed:
                continue
            filtered.append(det)

        return filtered

    def __enter__(self) -> BaseDetector:
        self.load()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.unload()
