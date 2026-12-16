"""
MargDarshak - Infrastructure Monitoring Detector

Specializes `YOLODetector` for detecting visible damaged roadside infrastructure
across four configurable categories:
  - 0 -> "damaged_signboard"
  - 1 -> "broken_divider"
  - 2 -> "damaged_guardrail"
  - 3 -> "damaged_sign_pole"

Note on Model Weights:
    Generic COCO-pretrained weights do NOT detect damaged signboards, broken
    dividers, guardrails, or sign poles. Dedicated infrastructure-damage
    datasets and fine-tuned weights are required for real-world deployment.

Missing-Infrastructure Limitation & Future Inventory Integration Point:
    A visual object detector can only observe *present* damaged assets; it
    cannot reliably assert that a signboard or divider is *missing* without
    knowing what was expected at that GPS coordinate. Any future
    `possible_missing` workflow must compare camera observations against an
    external mapped infrastructure inventory containing:
      - asset_id
      - asset_type
      - expected_location (WGS 84 latitude/longitude)
      - expected_status
      - last_inspection_info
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

    Filters predictions to supported infrastructure-damage classes and maps
    model class IDs to MargDarshak class names while preserving `Detection`
    compatibility with `ByteTracker` and `EventRuleEngine`.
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
        is_signboard = "signboard" in str(model_path).lower()
        resolved_config = config or DetectorConfig(
            conf_threshold=0.20 if is_signboard else 0.70,
            iou_threshold=0.45,
            imgsz=800 if is_signboard else 640,
        )
        super().__init__(
            model_path=model_path,
            model_name=model_name,
            model_version=model_version,
            config=resolved_config,
            model_factory=model_factory,
            normalize_boxes=normalize_boxes,
        )
        self._explicit_class_map = class_map is not None
        self.class_map: Dict[int, str] = (
            dict(class_map)
            if class_map is not None
            else (
                dict(INFRASTRUCTURE_SIGNBOARD_CLASS_MAP)
                if is_signboard
                else dict(INFRASTRUCTURE_CLASS_MAP)
            )
        )

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        """
        Delegate inference to `YOLODetector._predict_raw`, then filter to
        supported infrastructure classes and map class names.
        """
        raw_detections = super()._predict_raw(
            image=image,
            camera_id=camera_id,
            timestamp=timestamp,
        )

        mapped: List[Detection] = []
        active_map = self.class_map
        if (
            not self._explicit_class_map
            and any(d.class_name == "normal_signboard" for d in raw_detections)
        ):
            active_map = INFRASTRUCTURE_SIGNBOARD_CLASS_MAP
        for det in raw_detections:
            target_name = active_map.get(det.class_id)
            if target_name is None:
                continue
            mapped.append(replace(det, class_name=target_name))

        return mapped


INFRASTRUCTURE_SIGNBOARD_CLASS_MAP: Dict[int, str] = {
    0: "normal_signboard",
    1: "damaged_signboard",
}


class InfrastructureSignboardDetector(InfrastructureDetector):
    """YOLOv8 signboard condition detector (`normal_signboard` vs `damaged_signboard`)."""

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "infrastructure-signboard-yolo",
        model_version: str = "2.0.0",
        config: Optional[DetectorConfig] = None,
        class_map: Optional[Dict[int, str]] = None,
        model_factory: Optional[Callable[[str], Any]] = None,
        normalize_boxes: bool = True,
    ) -> None:
        resolved_config = config or DetectorConfig(
            conf_threshold=0.20,
            iou_threshold=0.45,
            imgsz=800,
        )
        super().__init__(
            model_path=model_path,
            model_name=model_name,
            model_version=model_version,
            config=resolved_config,
            class_map=class_map or dict(INFRASTRUCTURE_SIGNBOARD_CLASS_MAP),
            model_factory=model_factory,
            normalize_boxes=normalize_boxes,
        )
