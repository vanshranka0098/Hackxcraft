"""
MargDarshak - Road Defect Detector

Specializes `YOLODetector` for road-damage detection using the pretrained
`dronefreak/rdd2022-yolov8s` model (RDD2022 classes):
  - 0 -> "longitudinal_crack"
  - 1 -> "transverse_crack"
  - 2 -> "alligator_crack"
  - 3 -> "pothole"

Supports dependency injection for testing without weights, automatic CUDA/CPU
device resolution, and optional lower-frame road ROI cropping that maps
bounding boxes back to full-frame coordinates.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from common.types import Detection
from inference.base_detector import DetectorConfig
from inference.road_segmenter import resolve_torch_device
from inference.yolo_detector import YOLODetector

ROAD_DEFECT_CLASS_MAP: Dict[int, str] = {
    0: "longitudinal_crack",
    1: "transverse_crack",
    2: "alligator_crack",
    3: "pothole",
}
RDD2022_CLASS_MAP: Dict[int, str] = ROAD_DEFECT_CLASS_MAP


class RoadDefectDetector(YOLODetector):
    """
    Road Defect detector built on `YOLODetector`.

    Filters predictions to supported road-defect classes, maps class IDs to
    MargDarshak event-rule class names, and optionally crops a configurable
    lower-frame road ROI while preserving full-frame bounding-box coordinates.
    """

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "rdd2022-yolov8s",
        model_version: str = "1.0.0",
        config: Optional[DetectorConfig] = None,
        class_map: Optional[Dict[int, str]] = None,
        road_roi_top_ratio: Optional[float] = None,
        model_factory: Optional[Callable[[str], Any]] = None,
        normalize_boxes: bool = True,
    ) -> None:
        """
        Initialize the Road Defect detector wrapper.

        Args:
            model_path: Local path to a pretrained road-damage YOLO model.
            model_name: Logical model name for provenance metadata.
            model_version: Model version string.
            config: Shared DetectorConfig (defaults to conf_threshold=0.25, device='auto').
            class_map: Optional custom `{class_id: class_name}` mapping.
            road_roi_top_ratio: Optional vertical crop start in `[0.0, 1.0)`
                (e.g. `0.5` keeps the lower half of the frame). None disables cropping.
            model_factory: Optional callable `(path: str) -> model` for testing/DI.
            normalize_boxes: If True, returns normalized `[0.0, 1.0]` coordinates.
        """
        if road_roi_top_ratio is not None and not (0.0 <= road_roi_top_ratio < 1.0):
            raise ValueError(
                f"road_roi_top_ratio must be in [0.0, 1.0), got {road_roi_top_ratio}"
            )

        base_config = config or DetectorConfig(
            conf_threshold=0.25,
            iou_threshold=0.45,
            imgsz=640,
            device="auto",
        )
        resolved_device = resolve_torch_device(base_config.device)
        resolved_config = (
            replace(base_config, device=resolved_device)
            if resolved_device != base_config.device
            else base_config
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
            else dict(ROAD_DEFECT_CLASS_MAP)
        )
        self.road_roi_top_ratio = road_roi_top_ratio

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        """
        Run YOLO inference (optionally on lower-frame road ROI), filter to
        supported road-defect classes, and preserve full-frame coordinates.
        """
        frame_height = float(image.shape[0])
        frame_width = float(image.shape[1])

        y_offset = 0
        target_image = image
        if self.road_roi_top_ratio is not None and self.road_roi_top_ratio > 0.0:
            y_offset = int(frame_height * self.road_roi_top_ratio)
            if y_offset < int(frame_height):
                target_image = image[y_offset:, :]
            else:
                y_offset = 0

        raw_detections = super()._predict_raw(
            image=target_image,
            camera_id=camera_id,
            timestamp=timestamp,
        )

        roi_height = float(target_image.shape[0])
        roi_width = float(target_image.shape[1])

        mapped: List[Detection] = []
        for det in raw_detections:
            target_name = self.class_map.get(det.class_id)
            if target_name is None:
                continue

            bbox = det.bounding_box
            if y_offset > 0:
                if self.normalize_boxes:
                    bbox = (
                        bbox.denormalize(frame_width=roi_width, frame_height=roi_height)
                        .to_original_frame(roi_offset_x=0.0, roi_offset_y=float(y_offset))
                        .normalize(frame_width=frame_width, frame_height=frame_height)
                    )
                else:
                    bbox = bbox.to_original_frame(
                        roi_offset_x=0.0, roi_offset_y=float(y_offset)
                    )

            mapped.append(replace(det, class_name=target_name, bounding_box=bbox))

        return mapped
