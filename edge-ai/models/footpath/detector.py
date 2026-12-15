"""
MargDarshak - Footpath Detection & Segmentation Detector

Specializes `YOLODetector` for YOLO11-Seg footpath detection and semantic
polygon extraction across three canonical classes:
  - 0 -> "footpath"
  - 1 -> "footpath_damaged"
  - 2 -> "footpath_obstruction"

Design Notes:
  - Outputs standard MargDarshak `Detection` objects with normalized `BBox`
    coordinates (`normalized_frame`) for seamless compatibility with
    `ByteTracker` and `EventRuleEngine`.
  - When segmentation masks (`result.masks.xyn`) are returned by YOLO-Seg,
    normalized polygon vertices and `mask_area_ratio` are stored inside
    `Detection.attributes` without altering the core `Detection` contract.
  - Provides lightweight geometric encroachment helpers (`point_in_polygon`,
    `check_encroachment_on_footpath`) so vehicles/objects detected by
    `TrafficSafetyDetector` can be tested against footpath masks at zero
    additional inference cost.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np

from common.bbox import BBox
from common.types import Detection
from inference.base_detector import DetectorConfig, InferenceError
from inference.yolo_detector import YOLODetector, _to_numpy_1d, _to_numpy_2d

FOOTPATH_CLASS_MAP: Dict[int, str] = {
    0: "footpath",
    1: "footpath_damaged",
    2: "footpath_obstruction",
}


def _polygon_area(points: Sequence[Sequence[float]]) -> float:
    """Compute polygon area using the shoelace formula."""
    n = len(points)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x1, y1 = float(points[i][0]), float(points[i][1])
        x2, y2 = float(points[(i + 1) % n][0]), float(points[(i + 1) % n][1])
        acc += (x1 * y2) - (x2 * y1)
    return abs(acc) * 0.5


def point_in_polygon(
    point: Tuple[float, float],
    polygon: Sequence[Sequence[float]],
) -> bool:
    """
    Ray-casting point-in-polygon check in normalized [0.0, 1.0] coordinates.
    """
    n = len(polygon)
    if n < 3:
        return False
    px, py = float(point[0]), float(point[1])
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = float(polygon[i][0]), float(polygon[i][1])
        xj, yj = float(polygon[j][0]), float(polygon[j][1])
        intersects = ((yi > py) != (yj > py)) and (
            px < (xj - xi) * (py - yi) / ((yj - yi) + 1e-12) + xi
        )
        if intersects:
            inside = not inside
        j = i
    return inside


def check_encroachment_on_footpath(
    object_bbox: BBox,
    footpath_detections: Sequence[Detection],
) -> Optional[Detection]:
    """
    Check if a detected object (e.g., parked motorcycle/car from TrafficSafetyDetector)
    has its ground-contact point (bottom-center of `object_bbox`) inside any detected
    `footpath` polygon mask (or bounding box fallback when mask is absent).

    Returns:
        The matching footpath `Detection` if encroached, else `None`.
    """
    contact_pt = ((object_bbox.x1 + object_bbox.x2) / 2.0, object_bbox.y2)
    for fp in footpath_detections:
        if fp.class_name != "footpath":
            continue
        attrs = fp.attributes or {}
        poly = attrs.get("polygon")
        if poly and len(poly) >= 3:
            if point_in_polygon(contact_pt, poly):
                return fp
        else:
            b = fp.bounding_box
            if b.x1 <= contact_pt[0] <= b.x2 and b.y1 <= contact_pt[1] <= b.y2:
                return fp
    return None


def _extract_normalized_polygons(
    result: Any,
    img_w: float,
    img_h: float,
) -> Optional[List[List[List[float]]]]:
    """Extract normalized [[x, y], ...] polygons from Ultralytics `result.masks`."""
    masks = getattr(result, "masks", None)
    if masks is None:
        return None

    xyn = getattr(masks, "xyn", None)
    if xyn is not None:
        polys: List[List[List[float]]] = []
        for poly in xyn:
            arr = np.asarray(poly, dtype=np.float64)
            if arr.ndim == 2 and arr.shape[1] >= 2 and arr.shape[0] >= 3:
                clamped = np.clip(arr[:, :2], 0.0, 1.0)
                polys.append([[round(float(x), 5), round(float(y), 5)] for x, y in clamped])
            else:
                polys.append([])
        return polys

    xy = getattr(masks, "xy", None)
    if xy is not None and img_w > 0.0 and img_h > 0.0:
        polys = []
        for poly in xy:
            arr = np.asarray(poly, dtype=np.float64)
            if arr.ndim == 2 and arr.shape[1] >= 2 and arr.shape[0] >= 3:
                xs = np.clip(arr[:, 0] / img_w, 0.0, 1.0)
                ys = np.clip(arr[:, 1] / img_h, 0.0, 1.0)
                polys.append([[round(float(x), 5), round(float(y), 5)] for x, y in zip(xs, ys)])
            else:
                polys.append([])
        return polys

    return None


class FootpathDetector(YOLODetector):
    """
    YOLO-Seg footpath detection & segmentation adapter built on `YOLODetector`.
    """

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "footpath-yolo11s-seg",
        model_version: str = "0.1.0",
        config: Optional[DetectorConfig] = None,
        class_map: Optional[Dict[int, str]] = None,
        model_factory: Optional[Callable[[str], Any]] = None,
        normalize_boxes: bool = True,
        include_polygons: bool = True,
    ) -> None:
        resolved_config = config or DetectorConfig(
            conf_threshold=0.25,
            iou_threshold=0.45,
            imgsz=640,
        )
        super().__init__(
            model_path=model_path,
            model_name=model_name,
            model_version=model_version,
            config=resolved_config,
            model_factory=model_factory,
            normalize_boxes=normalize_boxes,
        )
        self.class_map: Dict[int, str] = (
            dict(class_map) if class_map is not None else dict(FOOTPATH_CLASS_MAP)
        )
        self.include_polygons = include_polygons

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        """Run YOLO-Seg inference and emit normalized `Detection` objects with optional polygon masks."""
        if self._model is None:
            raise InferenceError("FootpathDetector model is not loaded.")

        predict_kwargs: Dict[str, Any] = {
            "conf": self.config.conf_threshold,
            "iou": self.config.iou_threshold,
            "imgsz": self.config.imgsz,
            "verbose": False,
        }
        if self.config.device is not None:
            predict_kwargs["device"] = self.config.device

        try:
            results = self._model.predict(image, **predict_kwargs)
        except Exception as exc:
            raise InferenceError(f"Footpath YOLO-Seg inference failed: {exc}") from exc

        if not results:
            return []

        result = results[0]
        boxes = getattr(result, "boxes", None)
        if boxes is None or len(boxes) == 0:
            return []

        img_h, img_w = float(image.shape[0]), float(image.shape[1])
        xyxy_arr = _to_numpy_2d(boxes.xyxy)
        conf_arr = _to_numpy_1d(boxes.conf)
        cls_arr = _to_numpy_1d(boxes.cls)

        polygons = (
            _extract_normalized_polygons(result, img_w=img_w, img_h=img_h)
            if self.include_polygons
            else None
        )

        detections: List[Detection] = []
        for idx, (coords, conf, cls_val) in enumerate(zip(xyxy_arr, conf_arr, cls_arr)):
            cls_id = int(round(float(cls_val)))
            target_name = self.class_map.get(cls_id)
            if target_name is None:
                continue

            x_min, y_min, x_max, y_max = (
                float(coords[0]),
                float(coords[1]),
                float(coords[2]),
                float(coords[3]),
            )
            if self.normalize_boxes:
                x_min = max(0.0, min(1.0, x_min / img_w))
                y_min = max(0.0, min(1.0, y_min / img_h))
                x_max = max(0.0, min(1.0, x_max / img_w))
                y_max = max(0.0, min(1.0, y_max / img_h))

            if x_max <= x_min or y_max <= y_min:
                continue

            attributes: Optional[Dict[str, Any]] = None
            if polygons is not None and idx < len(polygons) and len(polygons[idx]) >= 3:
                poly_pts = polygons[idx]
                attributes = {
                    "polygon": poly_pts,
                    "mask_area_ratio": round(_polygon_area(poly_pts), 6),
                }

            detections.append(
                Detection(
                    class_id=cls_id,
                    class_name=target_name,
                    confidence=max(0.0, min(1.0, float(conf))),
                    bounding_box=BBox(x1=x_min, y1=y_min, x2=x_max, y2=y_max),
                    camera_id=camera_id,
                    timestamp=timestamp,
                    attributes=attributes,
                )
            )

        return detections
