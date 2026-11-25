"""
MargDarshak - Traffic & Safety Object Detector

Specializes `YOLODetector` for vehicle and pedestrian detection using COCO
class IDs mapped to canonical MargDarshak class names:
  - 0 (COCO person)     -> "pedestrian"
  - 2 (COCO car)        -> "car"
  - 3 (COCO motorcycle) -> "motorcycle"
  - 5 (COCO bus)        -> "bus"
  - 7 (COCO truck)      -> "truck"

Unsupported COCO classes are automatically excluded. Returned `Detection`
objects are directly compatible with `ByteTracker.update()` and
`MultiCameraTracker.update()`.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from common.types import Detection
from inference.base_detector import DetectorConfig
from inference.yolo_detector import YOLODetector

TRAFFIC_SAFETY_CLASS_MAP: Dict[int, str] = {
    0: "pedestrian",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}


class TrafficSafetyDetector(YOLODetector):
    """
    Traffic & Safety detector built on `YOLODetector`.

    Filters predictions to supported traffic/pedestrian classes and maps
    model class IDs to MargDarshak domain class names.
    """

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "traffic-safety-yolo",
        model_version: str = "0.1.0",
        config: Optional[DetectorConfig] = None,
        class_map: Optional[Dict[int, str]] = None,
        model_factory: Optional[Callable[[str], Any]] = None,
        normalize_boxes: bool = True,
    ) -> None:
        resolved_config = config or DetectorConfig(
            conf_threshold=0.65,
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
            else dict(TRAFFIC_SAFETY_CLASS_MAP)
        )

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        """
        Delegate inference to `YOLODetector._predict_raw`, then filter to
        supported traffic/safety classes and normalize class names.
        """
        raw_detections = super()._predict_raw(
            image=image,
            camera_id=camera_id,
            timestamp=timestamp,
        )

        mapped: List[Detection] = []
        for det in raw_detections:
            target_name = self.class_map.get(det.class_id)
            if target_name is None:
                continue
            mapped.append(replace(det, class_name=target_name))

        return mapped
