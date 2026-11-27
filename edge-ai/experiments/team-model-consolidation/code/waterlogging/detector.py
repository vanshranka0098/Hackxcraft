"""
MargDarshak - Waterlogging Detector

Independent detector wrapper isolating ONLY the `waterlogging` class from a
multi-class road-hazard YOLO checkpoint (e.g. `yashshree7054/road-hazard-yolov8`
where class 0 = pothole, 1 = crack, 2 = waterlogging).

All non-waterlogging classes (including potholes and cracks) are strictly
filtered out so they are never emitted by this detector.

Licensing & Performance Notes:
    - Candidate repo (`yashshree7054/road-hazard-yolov8`) declares `AGPL-3.0`
      and its CMIRD training dataset declares `CC BY-NC-SA 4.0` (NonCommercial,
      ShareAlike). Those weights are NOT bundled or auto-downloaded and are
      unsuitable for commercial/production deployment without license clearance.
    - Candidate reported test metrics on CMIRD (254 held-out images):
      `waterlogging mAP@0.5 = 0.353` (overall v2 `P=0.346`, `R=0.184`).
      Waterlogging predictions may include wet patches and shallow puddles.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np

from common.types import Detection
from inference.base_detector import DetectorConfig, ModelLoadError
from inference.road_segmenter import resolve_torch_device
from inference.yolo_detector import YOLODetector

WATERLOGGING_CLASS_ID = 2
WATERLOGGING_CLASS_NAME = "waterlogging"
WATERLOGGING_CLASS_MAP: Dict[int, str] = {
    WATERLOGGING_CLASS_ID: WATERLOGGING_CLASS_NAME,
}


class WaterloggingDetector(YOLODetector):
    """
    Dedicated waterlogging detector built on `YOLODetector`.

    Isolates and emits ONLY `waterlogging` detections. Pothole, crack, and all
    other classes are discarded before returning `Detection` objects.
    """

    def __init__(
        self,
        model_path: str | Path,
        model_name: str = "waterlogging-yolov8n",
        model_version: str = "0.1.0",
        config: Optional[DetectorConfig] = None,
        class_map: Optional[Dict[int, str]] = None,
        road_roi_top_ratio: Optional[float] = None,
        model_factory: Optional[Callable[[str], Any]] = None,
        normalize_boxes: bool = True,
    ) -> None:
        if road_roi_top_ratio is not None and not (0.0 <= road_roi_top_ratio < 1.0):
            raise ValueError(
                f"road_roi_top_ratio must be in [0.0, 1.0), got {road_roi_top_ratio}"
            )

        base_config = config or DetectorConfig(
            conf_threshold=0.45,
            iou_threshold=0.45,
            imgsz=960,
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
        self._explicit_class_map = class_map is not None
        raw_map = dict(class_map) if class_map is not None else dict(WATERLOGGING_CLASS_MAP)
        # Strictly retain only waterlogging mappings even if a caller passes extras.
        self.class_map: Dict[int, str] = {
            int(cid): WATERLOGGING_CLASS_NAME
            for cid, cname in raw_map.items()
            if str(cname).strip().lower() == WATERLOGGING_CLASS_NAME
        }
        if self._explicit_class_map and not self.class_map:
            raise ValueError(
                "Explicit class_map must map at least one class ID to 'waterlogging'."
            )
        self.road_roi_top_ratio = road_roi_top_ratio

    def load(self) -> None:
        """Load the YOLO checkpoint and verify/isolate the waterlogging class ID."""
        super().load()
        if self._explicit_class_map or self._model is None:
            return
        names = getattr(self._model, "names", None)
        if isinstance(names, dict) and len(names) > 0:
            resolved = {
                int(cid): WATERLOGGING_CLASS_NAME
                for cid, cname in names.items()
                if str(cname).strip().lower() == WATERLOGGING_CLASS_NAME
            }
        elif isinstance(names, (list, tuple)) and len(names) > 0:
            resolved = {
                idx: WATERLOGGING_CLASS_NAME
                for idx, cname in enumerate(names)
                if str(cname).strip().lower() == WATERLOGGING_CLASS_NAME
            }
        else:
            self._model = None
            self._loaded = False
            raise ModelLoadError(
                f"Checkpoint '{self.model_path}' does not expose class names "
                "('model.names' unavailable); pass an explicit 'class_map' to "
                "isolate waterlogging safely."
            )

        if not resolved:
            self._model = None
            self._loaded = False
            raise ModelLoadError(
                f"Checkpoint '{self.model_path}' does not define a 'waterlogging' "
                f"class (available names: {names})."
            )
        self.class_map = resolved

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        """
        Run YOLO inference (optionally on lower-frame road ROI) and emit ONLY
        `waterlogging` detections in full-frame coordinates.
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

        isolated: List[Detection] = []
        for det in raw_detections:
            if det.class_id not in self.class_map:
                continue

            bbox = det.bounding_box
            if y_offset > 0:
                if self.normalize_boxes:
                    full_box = (
                        bbox.denormalize(frame_width=roi_width, frame_height=roi_height)
                        .to_original_frame(roi_offset_x=0.0, roi_offset_y=float(y_offset))
                        .normalize(frame_width=frame_width, frame_height=frame_height)
                    )
                else:
                    full_box = bbox.to_original_frame(
                        roi_offset_x=0.0, roi_offset_y=float(y_offset)
                    )
            else:
                full_box = bbox

            isolated.append(
                replace(
                    det,
                    class_name=WATERLOGGING_CLASS_NAME,
                    bounding_box=full_box,
                )
            )

        return isolated
