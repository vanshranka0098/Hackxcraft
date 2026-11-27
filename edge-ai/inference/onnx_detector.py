"""
MargDarshak - ONNX Runtime Inference Backend

Implements `ONNXDetector`, a `BaseDetector`-compatible object detector backed by
ONNX Runtime (`onnxruntime`, lazily imported as an optional dependency).

Supported Output Formats:
  1. `"yolo_raw"` (Standard Ultralytics YOLOv8/YOLO11 ONNX export with `nms=None`):
     Shape `(1, 4 + num_classes, num_anchors)` or `(1, num_anchors, 4 + num_classes)`,
     containing `[cx, cy, w, h, class_0_score, ..., class_N_score]` in model input
     pixel coordinates. Applies confidence filtering and class-aware NMS.
  2. `"nms_boxes"` (End-to-end / NMS-embedded ONNX export with `nms=True` or `False`
     on NMS-free heads):
     Shape `(1, N, 6)` or `(N, 6)` containing `[x1, y1, x2, y2, conf, class_id]`.

Execution Providers:
  - Defaults to `("CPUExecutionProvider",)`.
  - Supports `"CUDAExecutionProvider"` and `"TensorRTExecutionProvider"` only when
    available in `onnxruntime.get_available_providers()` and explicitly requested.
  - Never silently falls back to CPU when GPU acceleration is requested unless
    `allow_provider_fallback=True`.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence, Tuple

import numpy as np

from common import cv2_compat as cv2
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

SUPPORTED_PROVIDERS = (
    "CPUExecutionProvider",
    "CUDAExecutionProvider",
    "TensorRTExecutionProvider",
)


@dataclass(frozen=True)
class ONNXConfig:
    """
    ONNX Runtime preprocessing, postprocessing, and provider configuration.
    """

    input_layout: Literal["NCHW", "NHWC"] = "NCHW"
    color_format: Literal["RGB", "BGR"] = "RGB"
    normalize_pixels: bool = True
    letterbox: bool = True
    output_format: Literal["auto", "yolo_raw", "nms_boxes"] = "auto"
    providers: Tuple[str, ...] = ("CPUExecutionProvider",)
    allow_provider_fallback: bool = False

    def __post_init__(self) -> None:
        if self.input_layout not in ("NCHW", "NHWC"):
            raise ValueError(f"Unsupported input_layout: {self.input_layout}")
        if self.color_format not in ("RGB", "BGR"):
            raise ValueError(f"Unsupported color_format: {self.color_format}")
        if self.output_format not in ("auto", "yolo_raw", "nms_boxes"):
            raise ValueError(f"Unsupported output_format: {self.output_format}")
        if not self.providers:
            raise ValueError("At least one execution provider must be specified")


def _nms_boxes(
    boxes_xyxy: np.ndarray,
    scores: np.ndarray,
    iou_threshold: float,
) -> List[int]:
    """
    Pure-NumPy Non-Maximum Suppression (NMS) returning indices of kept boxes.
    """
    if len(boxes_xyxy) == 0:
        return []

    x1 = boxes_xyxy[:, 0]
    y1 = boxes_xyxy[:, 1]
    x2 = boxes_xyxy[:, 2]
    y2 = boxes_xyxy[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)

    order = scores.argsort()[::-1]
    keep: List[int] = []

    while order.size > 0:
        idx = int(order[0])
        keep.append(idx)
        if order.size == 1:
            break

        rest = order[1:]
        xx1 = np.maximum(x1[idx], x1[rest])
        yy1 = np.maximum(y1[idx], y1[rest])
        xx2 = np.minimum(x2[idx], x2[rest])
        yy2 = np.minimum(y2[idx], y2[rest])

        inter_w = np.maximum(0.0, xx2 - xx1)
        inter_h = np.maximum(0.0, yy2 - yy1)
        inter = inter_w * inter_h

        union = areas[idx] + areas[rest] - inter
        iou = np.where(union > 0.0, inter / union, 0.0)

        remaining_mask = np.where(iou <= iou_threshold)[0]
        order = rest[remaining_mask]

    return keep


class ONNXDetector(BaseDetector):
    """
    Edge AI object detector powered by ONNX Runtime.
    """

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "onnx-yolo",
        model_version: str = "0.1.0",
        config: Optional[DetectorConfig] = None,
        onnx_config: Optional[ONNXConfig] = None,
        class_names: Optional[Dict[int, str]] = None,
        normalize_boxes: bool = True,
        session_factory: Optional[Callable[[str, Sequence[str]], Any]] = None,
        available_providers_fn: Optional[Callable[[], Sequence[str]]] = None,
    ) -> None:
        super().__init__(
            model_name=model_name,
            model_version=model_version,
            config=config,
        )
        self.model_path = Path(model_path)
        self.onnx_config = onnx_config or ONNXConfig()
        self.class_names: Dict[int, str] = dict(class_names) if class_names else {}
        self.normalize_boxes = normalize_boxes
        self._session_factory = session_factory
        self._available_providers_fn = available_providers_fn

        self._session: Any = None
        self._input_name: str = "images"
        self._input_hw: Tuple[int, int] = (self.config.imgsz, self.config.imgsz)
        self._active_providers: Tuple[str, ...] = ()

    @property
    def active_providers(self) -> Tuple[str, ...]:
        """Return the execution providers actually active on the loaded session."""
        return self._active_providers

    def _resolve_providers(self, available: Sequence[str]) -> List[str]:
        available_set = set(available)
        selected: List[str] = []

        for prov in self.onnx_config.providers:
            if prov in available_set:
                selected.append(prov)
            elif self.onnx_config.allow_provider_fallback:
                logger.warning(
                    "Requested ONNX provider '%s' is unavailable (available: %s); falling back.",
                    prov,
                    list(available),
                )
            else:
                raise DependencyUnavailableError(
                    f"Requested ONNX execution provider '{prov}' is not available. "
                    f"Available providers: {list(available)}"
                )

        if not selected:
            if "CPUExecutionProvider" in available_set:
                selected.append("CPUExecutionProvider")
            else:
                raise DependencyUnavailableError(
                    f"No requested ONNX execution providers are available (available: {list(available)})."
                )
        return selected

    def _inspect_input_metadata(self) -> None:
        inputs = self._session.get_inputs()
        if not inputs:
            raise ModelLoadError("ONNX model has no input tensors")

        meta = inputs[0]
        self._input_name = str(meta.name)
        shape = getattr(meta, "shape", None)

        if isinstance(shape, (list, tuple)) and len(shape) == 4:
            if self.onnx_config.input_layout == "NCHW":
                h_dim, w_dim = shape[2], shape[3]
            else:
                h_dim, w_dim = shape[1], shape[2]

            target_h = int(h_dim) if isinstance(h_dim, int) and h_dim > 0 else self.config.imgsz
            target_w = int(w_dim) if isinstance(w_dim, int) and w_dim > 0 else self.config.imgsz
            self._input_hw = (target_h, target_w)
        else:
            self._input_hw = (self.config.imgsz, self.config.imgsz)

    def load(self) -> None:
        """
        Load local `.onnx` model file and initialize ONNX Runtime InferenceSession.
        Never downloads weights automatically.
        """
        if self._loaded and self._session is not None:
            return

        if not self.model_path.is_file():
            raise ModelLoadError(
                f"Local ONNX model file not found at '{self.model_path}'. "
                "Automatic weight downloading is disabled."
            )

        ort_module: Any = None
        if self._session_factory is None or self._available_providers_fn is None:
            try:
                import onnxruntime as ort  # type: ignore[import-not-found]

                ort_module = ort
            except ImportError as exc:
                raise DependencyUnavailableError(
                    "The 'onnxruntime' package is not installed. "
                    "Install 'onnxruntime' (CPU) or 'onnxruntime-gpu' (CUDA) to run ONNX models."
                ) from exc

        avail_fn = self._available_providers_fn or ort_module.get_available_providers
        available_providers = list(avail_fn())
        chosen_providers = self._resolve_providers(available_providers)

        factory = self._session_factory or (
            lambda path, provs: ort_module.InferenceSession(path, providers=provs)
        )

        try:
            self._session = factory(str(self.model_path), chosen_providers)
            self._inspect_input_metadata()
            session_providers = (
                self._session.get_providers()
                if hasattr(self._session, "get_providers")
                else chosen_providers
            )
            self._active_providers = tuple(session_providers)
            self._loaded = True
            logger.info(
                "Loaded ONNX model '%s' from %s with providers %s",
                self.model_name,
                self.model_path,
                self._active_providers,
            )
        except Exception as exc:
            self._session = None
            self._active_providers = ()
            self._loaded = False
            if isinstance(exc, (ModelLoadError, DependencyUnavailableError)):
                raise
            raise ModelLoadError(
                f"Failed to load ONNX model from '{self.model_path}': {exc}"
            ) from exc

    def unload(self) -> None:
        """Release ONNX InferenceSession."""
        self._session = None
        self._active_providers = ()
        super().unload()

    def preprocess(
        self, image: np.ndarray
    ) -> Tuple[np.ndarray, Tuple[float, float, float, float]]:
        """
        Convert a validated BGR image into an ONNX input tensor.

        Returns:
            (tensor, (scale_x, scale_y, pad_x, pad_y))
        """
        if image.ndim == 2:
            bgr = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        elif image.shape[2] == 4:
            bgr = cv2.cvtColor(image, cv2.COLOR_BGRA2BGR)
        elif image.shape[2] == 1:
            bgr = cv2.cvtColor(image, cv2.COLOR_GRAY2BGR)
        else:
            bgr = image

        orig_h, orig_w = float(bgr.shape[0]), float(bgr.shape[1])
        target_h, target_w = self._input_hw

        if self.onnx_config.letterbox:
            scale = min(target_w / orig_w, target_h / orig_h)
            new_w = max(1, int(round(orig_w * scale)))
            new_h = max(1, int(round(orig_h * scale)))
            pad_x = (target_w - new_w) / 2.0
            pad_y = (target_h - new_h) / 2.0

            resized = cv2.resize(bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
            canvas = np.full((target_h, target_w, 3), 114, dtype=np.uint8)
            top = int(round(pad_y - 0.1))
            left = int(round(pad_x - 0.1))
            canvas[top : top + new_h, left : left + new_w] = resized
            scale_x, scale_y = scale, scale
            actual_pad_x, actual_pad_y = float(left), float(top)
        else:
            canvas = cv2.resize(bgr, (target_w, target_h), interpolation=cv2.INTER_LINEAR)
            scale_x = target_w / orig_w
            scale_y = target_h / orig_h
            actual_pad_x, actual_pad_y = 0.0, 0.0

        if self.onnx_config.color_format == "RGB":
            canvas = cv2.cvtColor(canvas, cv2.COLOR_BGR2RGB)

        arr = canvas.astype(np.float32)
        if self.onnx_config.normalize_pixels:
            arr /= 255.0

        if self.onnx_config.input_layout == "NCHW":
            arr = np.transpose(arr, (2, 0, 1))  # HWC -> CHW

        tensor = np.expand_dims(arr, axis=0)  # Add batch dim
        return np.ascontiguousarray(tensor), (scale_x, scale_y, actual_pad_x, actual_pad_y)

    def _parse_nms_boxes(self, output: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Parse `[N, 6]` or `[1, N, 6]` pre-NMS `[x1, y1, x2, y2, conf, cls]` output."""
        if output.ndim == 3:
            if output.shape[0] != 1:
                raise InferenceError(f"Unsupported batch size in ONNX output: {output.shape}")
            rows = output[0]
        elif output.ndim == 2:
            rows = output
        else:
            raise InferenceError(f"Unsupported nms_boxes output shape: {output.shape}")

        if rows.shape[1] != 6:
            raise InferenceError(
                f"Expected 6 columns [x1, y1, x2, y2, conf, cls], got shape {output.shape}"
            )
        if len(rows) == 0:
            return np.empty((0, 4)), np.empty((0,)), np.empty((0,), dtype=np.int64)

        boxes = rows[:, :4].astype(np.float64)
        confs = rows[:, 4].astype(np.float64)
        clss = rows[:, 5].astype(np.int64)
        mask = confs >= self.config.conf_threshold
        return boxes[mask], confs[mask], clss[mask]

    def _parse_yolo_raw(self, output: np.ndarray) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
        """
        Parse raw YOLO output `(1, 4+nc, anchors)` or `(1, anchors, 4+nc)`
        and apply confidence filtering + class-aware NMS.
        """
        if output.ndim != 3 or output.shape[0] != 1:
            raise InferenceError(f"Unsupported yolo_raw output shape: {output.shape}")

        preds = output[0]
        # Standard Ultralytics export is (4+nc, anchors). Transpose when channels are on axis 0.
        if (preds.shape[1] < 5 and preds.shape[0] >= 5) or (
            preds.shape[0] < preds.shape[1] and preds.shape[0] >= 5
        ):
            preds = preds.T  # -> (anchors, 4 + nc)

        if preds.shape[1] < 5:
            raise InferenceError(f"Expected >= 5 channels [cx,cy,w,h,cls...], got {preds.shape}")

        if len(preds) == 0:
            return np.empty((0, 4)), np.empty((0,)), np.empty((0,), dtype=np.int64)

        class_scores = preds[:, 4:]
        clss = np.argmax(class_scores, axis=1).astype(np.int64)
        confs = class_scores[np.arange(len(preds)), clss].astype(np.float64)

        mask = confs >= self.config.conf_threshold
        if not np.any(mask):
            return np.empty((0, 4)), np.empty((0,)), np.empty((0,), dtype=np.int64)

        filtered_preds = preds[mask]
        filtered_confs = confs[mask]
        filtered_clss = clss[mask]

        # Convert [cx, cy, w, h] -> [x1, y1, x2, y2]
        cx = filtered_preds[:, 0]
        cy = filtered_preds[:, 1]
        w = filtered_preds[:, 2]
        h = filtered_preds[:, 3]
        boxes_xyxy = np.stack(
            [cx - w / 2.0, cy - h / 2.0, cx + w / 2.0, cy + h / 2.0], axis=1
        ).astype(np.float64)

        # Class-aware NMS via coordinate offset trick
        max_coord = float(np.max(boxes_xyxy)) if boxes_xyxy.size > 0 else 1.0
        offsets = filtered_clss.astype(np.float64)[:, None] * (max_coord + 1.0)
        keep = _nms_boxes(boxes_xyxy + offsets, filtered_confs, self.config.iou_threshold)

        return boxes_xyxy[keep], filtered_confs[keep], filtered_clss[keep]

    def postprocess(
        self,
        outputs: Sequence[np.ndarray],
        orig_width: float,
        orig_height: float,
        transform: Tuple[float, float, float, float],
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        """
        Convert raw ONNX Runtime outputs into clipped/normalized MargDarshak `Detection`s.
        """
        if not outputs:
            return []

        raw = np.asarray(outputs[0])
        if raw.size == 0:
            return []

        fmt = self.onnx_config.output_format
        if fmt == "auto":
            if (raw.ndim == 2 and raw.shape[1] == 6) or (raw.ndim == 3 and raw.shape[2] == 6):
                fmt = "nms_boxes"
            elif raw.ndim == 3 and (raw.shape[1] >= 5 or raw.shape[2] >= 5):
                fmt = "yolo_raw"
            else:
                raise InferenceError(
                    f"Unsupported or ambiguous ONNX output shape {raw.shape}"
                )

        if fmt == "nms_boxes":
            boxes_xyxy, confs, clss = self._parse_nms_boxes(raw)
        else:
            boxes_xyxy, confs, clss = self._parse_yolo_raw(raw)

        if len(boxes_xyxy) == 0:
            return []

        scale_x, scale_y, pad_x, pad_y = transform
        detections: List[Detection] = []

        for idx in range(len(boxes_xyxy)):
            x1 = (boxes_xyxy[idx, 0] - pad_x) / scale_x
            y1 = (boxes_xyxy[idx, 1] - pad_y) / scale_y
            x2 = (boxes_xyxy[idx, 2] - pad_x) / scale_x
            y2 = (boxes_xyxy[idx, 3] - pad_y) / scale_y

            bbox = BBox(x1=float(x1), y1=float(y1), x2=float(x2), y2=float(y2)).clip(
                0.0, 0.0, orig_width, orig_height
            )
            if bbox.width <= 0.0 or bbox.height <= 0.0:
                continue

            if self.normalize_boxes:
                bbox = bbox.normalize(frame_width=orig_width, frame_height=orig_height)

            cls_id = int(clss[idx])
            cls_name = self.class_names.get(cls_id, f"class_{cls_id}")
            conf = max(0.0, min(1.0, float(confs[idx])))

            detections.append(
                Detection(
                    class_id=cls_id,
                    class_name=cls_name,
                    confidence=conf,
                    bounding_box=bbox,
                    camera_id=camera_id,
                    timestamp=timestamp,
                )
            )

        return detections

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        if self._session is None:
            raise ModelLoadError("ONNX session is not initialized")

        tensor, transform = self.preprocess(image)
        try:
            outputs = self._session.run(None, {self._input_name: tensor})
        except Exception as exc:
            raise InferenceError(
                f"ONNX inference failed on camera '{camera_id}': {exc}"
            ) from exc

        return self.postprocess(
            outputs=outputs,
            orig_width=float(image.shape[1]),
            orig_height=float(image.shape[0]),
            transform=transform,
            camera_id=camera_id,
            timestamp=timestamp,
        )
