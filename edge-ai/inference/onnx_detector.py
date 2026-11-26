"""
MargDarshak - ONNX Runtime Inference Backend

Wraps exported `.onnx` object detection models behind `BaseDetector`, supporting
CPU, CUDA, and TensorRT execution providers with letterbox preprocessing and
NumPy NMS postprocessing.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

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


@dataclass(frozen=True)
class ONNXConfig:
    """Configuration for ONNX Runtime session and tensor postprocessing."""

    providers: Sequence[str] = ("CPUExecutionProvider",)
    output_format: str = "yolo_raw"  # 'yolo_raw' or 'nms_boxes'
    input_layout: str = "NCHW"  # 'NCHW' or 'NHWC'
    swap_rb: bool = True
    scale_factor: float = 1.0 / 255.0
    letterbox: bool = True
    allow_provider_fallback: bool = True


def _numpy_nms(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float) -> List[int]:
    """Pure NumPy Non-Maximum Suppression on [x1, y1, x2, y2] boxes."""
    if len(boxes) == 0:
        return []
    x1 = boxes[:, 0]
    y1 = boxes[:, 1]
    x2 = boxes[:, 2]
    y2 = boxes[:, 3]
    areas = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    order = scores.argsort()[::-1]
    keep: List[int] = []

    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])

        w = np.maximum(0.0, xx2 - xx1)
        h = np.maximum(0.0, yy2 - yy1)
        inter = w * h
        union = areas[i] + areas[order[1:]] - inter
        iou = np.where(union > 0.0, inter / union, 0.0)
        inds = np.where(iou <= iou_threshold)[0]
        order = order[inds + 1]

    return keep


class ONNXDetector(BaseDetector):
    """ONNX Runtime object detector implementing `BaseDetector`."""

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "onnx-detector",
        model_version: str = "0.1.0",
        config: Optional[DetectorConfig] = None,
        onnx_config: Optional[ONNXConfig] = None,
        class_names: Optional[Dict[int, str]] = None,
        session_factory: Optional[Callable[..., Any]] = None,
        normalize_boxes: bool = True,
    ) -> None:
        super().__init__(
            model_name=model_name,
            model_version=model_version,
            config=config,
        )
        self.model_path = Path(model_path)
        self.onnx_config = onnx_config or ONNXConfig()
        self.class_names: Dict[int, str] = dict(class_names) if class_names else {}
        self._session_factory = session_factory
        self.normalize_boxes = normalize_boxes
        self._session: Any = None
        self._input_name: str = "images"

    def load(self) -> None:
        if self._loaded and self._session is not None:
            return
        if not self.model_path.is_file():
            raise ModelLoadError(f"ONNX model file not found at '{self.model_path}'")

        factory = self._session_factory
        if factory is None:
            try:
                import onnxruntime as ort  # type: ignore[import-not-found]

                factory = ort.InferenceSession
            except ImportError as exc:
                raise DependencyUnavailableError(
                    "The 'onnxruntime' package is not installed."
                ) from exc

        try:
            self._session = factory(
                str(self.model_path),
                providers=list(self.onnx_config.providers),
            )
            inputs = self._session.get_inputs()
            if inputs:
                self._input_name = str(inputs[0].name)
            self._loaded = True
        except Exception as exc:
            self._session = None
            self._loaded = False
            raise ModelLoadError(f"Failed to load ONNX model: {exc}") from exc

    def unload(self) -> None:
        self._session = None
        super().unload()

    def _preprocess(
        self, image: np.ndarray
    ) -> Tuple[np.ndarray, float, float, float]:
        target = self.config.imgsz
        h, w = image.shape[:2]

        if self.onnx_config.letterbox:
            scale = min(target / float(w), target / float(h))
            nw, nh = int(round(w * scale)), int(round(h * scale))
            resized = cv2.resize(image, (nw, nh), interpolation=cv2.INTER_LINEAR)
            canvas = np.full((target, target, 3), 114, dtype=np.uint8)
            pad_x = (target - nw) // 2
            pad_y = (target - nh) // 2
            canvas[pad_y : pad_y + nh, pad_x : pad_x + nw] = resized
            proc = canvas
            return_scale_x = scale
            return_scale_y = scale
        else:
            proc = cv2.resize(image, (target, target), interpolation=cv2.INTER_LINEAR)
            pad_x, pad_y = 0, 0
            return_scale_x = target / float(w)
            return_scale_y = target / float(h)

        if self.onnx_config.swap_rb and proc.ndim == 3 and proc.shape[2] == 3:
            proc = cv2.cvtColor(proc, cv2.COLOR_BGR2RGB)

        tensor = proc.astype(np.float32) * float(self.onnx_config.scale_factor)
        if self.onnx_config.input_layout.upper() == "NCHW":
            tensor = np.transpose(tensor, (2, 0, 1))
        tensor = np.expand_dims(tensor, axis=0)
        return tensor, float(return_scale_x), float(pad_x), float(pad_y)

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        if self._session is None:
            raise ModelLoadError("ONNX session is not loaded")

        fh, fw = float(image.shape[0]), float(image.shape[1])
        tensor, scale, pad_x, pad_y = self._preprocess(image)

        try:
            outputs = self._session.run(None, {self._input_name: tensor})
        except Exception as exc:
            raise InferenceError(f"ONNX inference failed: {exc}") from exc

        if not outputs or outputs[0] is None:
            return []

        out = np.asarray(outputs[0], dtype=np.float64)
        if out.size == 0:
            return []

        detections: List[Detection] = []

        if self.onnx_config.output_format == "nms_boxes":
            rows = out.reshape(-1, 6)
            for row in rows:
                x1, y1, x2, y2, conf, cls_id_f = row
                if conf < self.config.conf_threshold:
                    continue
                x1 = (x1 - pad_x) / scale
                y1 = (y1 - pad_y) / scale
                x2 = (x2 - pad_x) / scale
                y2 = (y2 - pad_y) / scale
                bbox = BBox(float(x1), float(y1), float(x2), float(y2)).clip(
                    0.0, 0.0, fw, fh
                )
                if bbox.width <= 0.0 or bbox.height <= 0.0:
                    continue
                if self.normalize_boxes:
                    bbox = bbox.normalize(fw, fh)
                cls_id = int(cls_id_f)
                cls_name = self.class_names.get(cls_id, f"class_{cls_id}")
                detections.append(
                    Detection(
                        class_id=cls_id,
                        class_name=cls_name,
                        confidence=float(max(0.0, min(1.0, conf))),
                        bounding_box=bbox,
                        camera_id=camera_id,
                        timestamp=timestamp,
                    )
                )
        else:
            # yolo_raw: (1, 4+nc, anchors)
            pred = out[0] if out.ndim == 3 else out
            if pred.shape[0] < 5:
                return []
            boxes_cxcywh = pred[:4, :].T
            class_scores = pred[4:, :].T
            cls_ids = np.argmax(class_scores, axis=1)
            confs = class_scores[np.arange(len(cls_ids)), cls_ids]

            mask = confs >= self.config.conf_threshold
            boxes_cxcywh = boxes_cxcywh[mask]
            confs = confs[mask]
            cls_ids = cls_ids[mask]

            if len(confs) == 0:
                return []

            cx, cy, bw, bh = (
                boxes_cxcywh[:, 0],
                boxes_cxcywh[:, 1],
                boxes_cxcywh[:, 2],
                boxes_cxcywh[:, 3],
            )
            x1 = (cx - bw / 2.0 - pad_x) / scale
            y1 = (cy - bh / 2.0 - pad_y) / scale
            x2 = (cx + bw / 2.0 - pad_x) / scale
            y2 = (cy + bh / 2.0 - pad_y) / scale
            xyxy = np.stack([x1, y1, x2, y2], axis=1)

            keep = _numpy_nms(xyxy, confs, self.config.iou_threshold)
            for idx in keep:
                bx1, by1, bx2, by2 = xyxy[idx]
                bbox = BBox(float(bx1), float(by1), float(bx2), float(by2)).clip(
                    0.0, 0.0, fw, fh
                )
                if bbox.width <= 0.0 or bbox.height <= 0.0:
                    continue
                if self.normalize_boxes:
                    bbox = bbox.normalize(fw, fh)
                cid = int(cls_ids[idx])
                cname = self.class_names.get(cid, f"class_{cid}")
                detections.append(
                    Detection(
                        class_id=cid,
                        class_name=cname,
                        confidence=float(max(0.0, min(1.0, confs[idx]))),
                        bounding_box=bbox,
                        camera_id=camera_id,
                        timestamp=timestamp,
                    )
                )

        return detections
