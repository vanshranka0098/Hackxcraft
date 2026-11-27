"""
MargDarshak - Road Semantic Segmentation Module

Implements road-area semantic segmentation using a locally stored pretrained
SegFormer model (e.g., `nvidia/segformer-b0-finetuned-cityscapes-768-768`),
dynamically resolving the `road` class ID from `model.config.id2label`.

Kept strictly separate from object detection (`BaseDetector`) and does not
generate road-damage events.
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple, Union

import numpy as np

from common import cv2_compat as cv2
from inference.base_detector import (
    DependencyUnavailableError,
    InferenceError,
    ModelLoadError,
    validate_frame_array,
)
from inference.stream_manager import FrameData

logger = logging.getLogger(__name__)


def resolve_torch_device(requested: str = "auto") -> str:
    """
    Resolve execution device safely (`cuda` when available and requested/auto,
    otherwise `cpu`). Never claims CUDA if unavailable.
    """
    try:
        import torch
    except ImportError:
        return "cpu"

    req = requested.strip().lower()
    if req == "auto":
        return "cuda" if torch.cuda.is_available() else "cpu"
    if req.startswith("cuda"):
        if torch.cuda.is_available():
            return requested
        logger.warning("CUDA requested (%s) but unavailable; falling back to cpu.", requested)
        return "cpu"
    return requested


@dataclass(frozen=True)
class RoadSegmentationConfig:
    """
    Configuration for road semantic segmentation.

    Attributes:
        target_label: Class label name to extract from `model.config.id2label`.
        device: Execution device ('auto', 'cpu', 'cuda', 'cuda:0').
        local_files_only: Enforce local-only loading without network downloads.
    """

    target_label: str = "road"
    device: str = "auto"
    local_files_only: bool = True

    def __post_init__(self) -> None:
        if not self.target_label or not self.target_label.strip():
            raise ValueError("target_label cannot be empty")


@dataclass(frozen=True)
class RoadSegmentationResult:
    """
    Output of road semantic segmentation for a single frame.

    Attributes:
        mask: 2D uint8 binary mask of shape `(height, width)` with `1` for road
            pixels and `0` for non-road pixels.
        camera_id: Source camera identifier.
        timestamp: UTC timestamp of the source frame.
        road_class_id: Resolved integer class ID for `road` from `id2label`.
        device_used: Actual execution device used ('cpu' or 'cuda').
        frame_number: Optional frame index from `FrameData`.
    """

    mask: np.ndarray
    camera_id: str
    timestamp: datetime
    road_class_id: int
    device_used: str
    frame_number: Optional[int] = None

    @property
    def road_pixel_ratio(self) -> float:
        """Fraction of frame pixels classified as road in [0.0, 1.0]."""
        if self.mask.size == 0:
            return 0.0
        return float(np.count_nonzero(self.mask)) / float(self.mask.size)


class BaseRoadSegmenter(ABC):
    """Abstract base interface for Edge AI road-area segmentation."""

    def __init__(
        self,
        model_name: str = "segformer-road",
        model_version: str = "0.1.0",
        config: Optional[RoadSegmentationConfig] = None,
    ) -> None:
        self.model_name = model_name
        self.model_version = model_version
        self.config = config or RoadSegmentationConfig()
        self._loaded: bool = False

    @property
    def is_loaded(self) -> bool:
        return self._loaded

    @abstractmethod
    def load(self) -> None:
        """Load local segmentation model and processor."""

    @abstractmethod
    def _segment_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
        frame_number: Optional[int],
    ) -> RoadSegmentationResult:
        """Run segmentation on a validated BGR image array."""

    def unload(self) -> None:
        self._loaded = False

    def segment(
        self,
        frame: Union[np.ndarray, FrameData],
        camera_id: Optional[str] = None,
        timestamp: Optional[datetime] = None,
    ) -> RoadSegmentationResult:
        """
        Segment the road area in a frame and return a `RoadSegmentationResult`
        matching the original frame's `(height, width)` dimensions.
        """
        if not self.is_loaded:
            raise ModelLoadError(
                f"Road segmenter '{self.model_name}' is not loaded. Call load() first."
            )

        if isinstance(frame, FrameData):
            image = validate_frame_array(frame.image)
            resolved_cam = camera_id or frame.camera_id
            resolved_ts = timestamp or frame.timestamp
            frame_num: Optional[int] = frame.frame_number
        else:
            image = validate_frame_array(frame)
            if not camera_id or not camera_id.strip():
                raise ValueError("camera_id is required when passing a raw numpy array")
            resolved_cam = camera_id
            resolved_ts = timestamp or datetime.now(timezone.utc)
            frame_num = None

        if resolved_ts.tzinfo is None:
            resolved_ts = resolved_ts.replace(tzinfo=timezone.utc)

        return self._segment_raw(
            image=image,
            camera_id=resolved_cam,
            timestamp=resolved_ts,
            frame_number=frame_num,
        )

    def __enter__(self) -> BaseRoadSegmenter:
        self.load()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.unload()


class SegFormerRoadSegmenter(BaseRoadSegmenter):
    """
    HuggingFace SegFormer semantic segmentation wrapper for road-area masking.
    """

    def __init__(
        self,
        model_path: Union[str, Path],
        model_name: str = "segformer-b0-cityscapes-768-768",
        model_version: str = "0.1.0",
        config: Optional[RoadSegmentationConfig] = None,
        processor_factory: Optional[Callable[[str], Any]] = None,
        model_factory: Optional[Callable[[str], Any]] = None,
    ) -> None:
        super().__init__(
            model_name=model_name,
            model_version=model_version,
            config=config,
        )
        self.model_path = Path(model_path)
        self._processor_factory = processor_factory
        self._model_factory = model_factory
        self._processor: Any = None
        self._model: Any = None
        self._road_class_id: Optional[int] = None
        self._active_device: str = "cpu"

    @property
    def road_class_id(self) -> Optional[int]:
        return self._road_class_id

    @property
    def active_device(self) -> str:
        return self._active_device

    @staticmethod
    def resolve_road_class_id(id2label: Dict[Any, str], target_label: str) -> int:
        """
        Look up `target_label` dynamically inside `model.config.id2label`.
        Raises ModelLoadError if not found.
        """
        target = target_label.strip().lower()
        for key, label in id2label.items():
            if str(label).strip().lower() == target:
                return int(key)
        raise ModelLoadError(
            f"Target label '{target_label}' not found in model id2label: {id2label}"
        )

    def load(self) -> None:
        if self._loaded and self._model is not None and self._processor is not None:
            return

        if not self.model_path.is_dir():
            raise ModelLoadError(
                f"Local SegFormer model directory not found at '{self.model_path}'. "
                "Automatic network downloads are disabled."
            )

        proc_factory = self._processor_factory
        mod_factory = self._model_factory

        if proc_factory is None or mod_factory is None:
            try:
                from transformers import (  # type: ignore[import-not-found]
                    SegformerForSemanticSegmentation,
                    SegformerImageProcessor,
                )
            except ImportError as exc:
                raise DependencyUnavailableError(
                    "The 'transformers' package is required for SegFormerRoadSegmenter."
                ) from exc

            if proc_factory is None:
                proc_factory = lambda p: SegformerImageProcessor.from_pretrained(
                    p, local_files_only=self.config.local_files_only
                )
            if mod_factory is None:
                mod_factory = lambda p: SegformerForSemanticSegmentation.from_pretrained(
                    p, local_files_only=self.config.local_files_only
                )

        try:
            self._processor = proc_factory(str(self.model_path))
            self._model = mod_factory(str(self.model_path))

            id2label = getattr(getattr(self._model, "config", None), "id2label", None)
            if not isinstance(id2label, dict) or not id2label:
                raise ModelLoadError("Loaded SegFormer model has no valid config.id2label")

            self._road_class_id = self.resolve_road_class_id(
                id2label, self.config.target_label
            )

            self._active_device = resolve_torch_device(self.config.device)
            if hasattr(self._model, "to"):
                self._model = self._model.to(self._active_device)
            if hasattr(self._model, "eval"):
                self._model.eval()

            self._loaded = True
            logger.info(
                "Loaded SegFormer road segmenter '%s' (road_class_id=%d, device=%s)",
                self.model_name,
                self._road_class_id,
                self._active_device,
            )
        except Exception as exc:
            self._processor = None
            self._model = None
            self._road_class_id = None
            self._loaded = False
            if isinstance(exc, (ModelLoadError, DependencyUnavailableError)):
                raise
            raise ModelLoadError(
                f"Failed to load SegFormer model from '{self.model_path}': {exc}"
            ) from exc

    def unload(self) -> None:
        self._model = None
        self._processor = None
        self._road_class_id = None
        super().unload()

    def _segment_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
        frame_number: Optional[int],
    ) -> RoadSegmentationResult:
        if self._model is None or self._processor is None or self._road_class_id is None:
            raise ModelLoadError("SegFormer model is not initialized")

        import torch
        import torch.nn.functional as F

        orig_h, orig_w = int(image.shape[0]), int(image.shape[1])

        if image.ndim == 2:
            rgb = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
        elif image.shape[2] == 4:
            rgb = cv2.cvtColor(image, cv2.COLOR_BGRA2RGB)
        elif image.shape[2] == 1:
            rgb = cv2.cvtColor(image, cv2.COLOR_GRAY2RGB)
        else:
            rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

        try:
            inputs = self._processor(images=rgb, return_tensors="pt")
            inputs = {
                k: v.to(self._active_device) if hasattr(v, "to") else v
                for k, v in inputs.items()
            }
            with torch.no_grad():
                outputs = self._model(**inputs)
                logits = outputs.logits  # (1, num_classes, h_out, w_out)
                upsampled = F.interpolate(
                    logits,
                    size=(orig_h, orig_w),
                    mode="bilinear",
                    align_corners=False,
                )
                pred_map = upsampled.argmax(dim=1)[0].detach().cpu().numpy()
        except Exception as exc:
            raise InferenceError(
                f"SegFormer road segmentation failed on camera '{camera_id}': {exc}"
            ) from exc

        road_mask = (pred_map == self._road_class_id).astype(np.uint8)
        return RoadSegmentationResult(
            mask=road_mask,
            camera_id=camera_id,
            timestamp=timestamp,
            road_class_id=self._road_class_id,
            device_used=self._active_device,
            frame_number=frame_number,
        )
