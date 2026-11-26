"""
MargDarshak - Infrastructure Monitoring Object Detector

Specializes `YOLODetector` for visible road infrastructure damage:
  - 0 -> "damaged_signboard"
  - 1 -> "broken_divider"
  - 2 -> "damaged_guardrail"
  - 3 -> "damaged_sign_pole"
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

INFRASTRUCTURE_CLASS_MAP: Dict[int, str] = {
    0: "damaged_signboard",
    1: "broken_divider",
    2: "damaged_guardrail",
    3: "damaged_sign_pole",
}


class InfrastructureDetector(YOLODetector):
    """
    Infrastructure damage detector built on `YOLODetector`.
    """

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "infrastructure-yolo",
        model_version: str = "0.1.0",
        config: Optional[DetectorConfig] = None,
        class_map: Optional[Dict[int, str]] = None,
        model_factory: Optional[Callable[[str], Any]] = None,
        normalize_boxes: bool = True,
    ) -> None:
        resolved_config = config or DetectorConfig(
            conf_threshold=0.70,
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
            else dict(INFRASTRUCTURE_CLASS_MAP)
        )

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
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
