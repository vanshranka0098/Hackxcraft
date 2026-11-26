"""
MargDarshak - Road Defect Object Detector

Specializes `YOLODetector` for road surface defect detection:
  - Canonical 4-class mapping (`ROAD_DEFECT_CLASS_MAP`):
      0 -> "pothole"
      1 -> "surface_damage"
      2 -> "faded_zebra_crossing"
      3 -> "waterlogging"
  - Pretrained RDD2022 4-class mapping (`RDD2022_CLASS_MAP`):
      0 -> "longitudinal_crack"
      1 -> "transverse_crack"
      2 -> "alligator_crack"
      3 -> "pothole"

Supports optional lower-frame ROI cropping (`road_roi_top_ratio` in [0.0, 1.0))
and automatically maps ROI-local detections back to full-frame coordinates.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from common.bbox import BBox
from common.types import Detection
from inference.base_detector import DetectorConfig
from inference.yolo_detector import YOLODetector

ROAD_DEFECT_CLASS_MAP: Dict[int, str] = {
    0: "pothole",
    1: "surface_damage",
    2: "faded_zebra_crossing",
    3: "waterlogging",
}

RDD2022_CLASS_MAP: Dict[int, str] = {
    0: "longitudinal_crack",
    1: "transverse_crack",
    2: "alligator_crack",
    3: "pothole",
}


class RoadDefectDetector(YOLODetector):
    """
    Road Defect detector built on `YOLODetector` with optional lower-frame ROI cropping.
    """

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "road-defect-yolo",
        model_version: str = "0.1.0",
        config: Optional[DetectorConfig] = None,
        class_map: Optional[Dict[int, str]] = None,
        road_roi_top_ratio: float = 0.0,
        model_factory: Optional[Callable[[str], Any]] = None,
        normalize_boxes: bool = True,
    ) -> None:
        if not (0.0 <= road_roi_top_ratio < 1.0):
            raise ValueError(
                f"road_roi_top_ratio must be in [0.0, 1.0), got {road_roi_top_ratio}"
            )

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
            dict(class_map)
            if class_map is not None
            else (
                dict(RDD2022_CLASS_MAP)
                if "rdd2022" in str(model_path).lower()
                else dict(ROAD_DEFECT_CLASS_MAP)
            )
        )
        self.road_roi_top_ratio = float(road_roi_top_ratio)

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        full_height = int(image.shape[0])
        full_width = int(image.shape[1])

        roi_y_offset = int(round(full_height * self.road_roi_top_ratio))
        if roi_y_offset >= full_height:
            roi_y_offset = 0

        roi_image = image[roi_y_offset:, :] if roi_y_offset > 0 else image
        roi_height = float(roi_image.shape[0])
        roi_width = float(roi_image.shape[1])

        raw_detections = super()._predict_raw(
            image=roi_image,
            camera_id=camera_id,
            timestamp=timestamp,
        )

        mapped: List[Detection] = []
        for det in raw_detections:
            target_name = self.class_map.get(det.class_id)
            if target_name is None:
                continue

            bbox = det.bounding_box
            if roi_y_offset > 0:
                if self.normalize_boxes:
                    # Denormalize from ROI space, shift by roi_y_offset, re-normalize to full frame
                    px_x1 = bbox.x1 * roi_width
                    px_y1 = bbox.y1 * roi_height + roi_y_offset
                    px_x2 = bbox.x2 * roi_width
                    px_y2 = bbox.y2 * roi_height + roi_y_offset
                    bbox = (
                        BBox(px_x1, px_y1, px_x2, px_y2)
                        .clip(0.0, 0.0, float(full_width), float(full_height))
                        .normalize(float(full_width), float(full_height))
                    )
                else:
                    bbox = BBox(
                        bbox.x1,
                        bbox.y1 + roi_y_offset,
                        bbox.x2,
                        bbox.y2 + roi_y_offset,
                    ).clip(0.0, 0.0, float(full_width), float(full_height))

            mapped.append(
                replace(
                    det,
                    class_name=target_name,
                    bounding_box=bbox,
                )
            )

        return mapped
