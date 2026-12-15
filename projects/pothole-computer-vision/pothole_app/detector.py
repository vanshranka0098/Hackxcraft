"""Ultralytics YOLO pothole detector and frame annotator."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any


class DetectorError(RuntimeError):
    """Raised when the detector cannot be initialized or run."""


class PotholeDetector:
    def __init__(self, model_path: Path | str, confidence: float = 0.45):
        self.model_path = Path(model_path)
        self.confidence = confidence
        self.imgsz = max(320, int(os.getenv("POTHOLE_IMGSZ", "960")))
        self.augment = False
        requested_device = os.getenv("POTHOLE_DEVICE", "auto").strip().lower()
        if requested_device == "auto":
            self.device: int | str = 0
        elif requested_device.isdigit():
            self.device = int(requested_device)
        else:
            self.device = requested_device
        if not self.model_path.is_file():
            raise DetectorError(
                f"Model not found: {self.model_path}. Set POTHOLE_MODEL_PATH or place the model beside app.py."
            )
        try:
            import torch
            from ultralytics import YOLO
        except ImportError as exc:
            raise DetectorError("Install dependencies with: pip install -r requirements.txt") from exc
        if self.device == 0 and not torch.cuda.is_available():
            self.device = "cpu"
        try:
            self.model = YOLO(str(self.model_path))
        except Exception as exc:
            raise DetectorError(f"Could not load model: {exc}") from exc

    def detect(self, frame: Any) -> list[dict[str, Any]]:
        try:
            result = self.model.predict(
                frame,
                conf=self.confidence,
                imgsz=self.imgsz,
                device=self.device,
                half=self.device == 0,
                augment=self.augment,
                verbose=False,
            )[0]
        except Exception as exc:
            raise DetectorError(f"Model inference failed: {exc}") from exc

        detections: list[dict[str, Any]] = []
        boxes = getattr(result, "boxes", None)
        if boxes is None or len(boxes) == 0:
            return detections
        names = getattr(result, "names", {}) or {}
        for coordinates, confidence, class_id in zip(
            boxes.xyxy.tolist(), boxes.conf.tolist(), boxes.cls.tolist()
        ):
            class_value = int(class_id)
            if isinstance(names, dict):
                class_name = names.get(class_value, "pothole")
            elif isinstance(names, (list, tuple)) and class_value < len(names):
                class_name = names[class_value]
            else:
                class_name = "pothole"
            detections.append(
                {
                    "class_id": class_value,
                    "class_name": str(class_name),
                    "confidence": round(float(confidence), 4),
                    "box": [round(float(value), 2) for value in coordinates],
                }
            )
        return detections

    @staticmethod
    def annotate(frame: Any, detections: list[dict[str, Any]]) -> Any:
        try:
            import cv2
        except ImportError as exc:
            raise DetectorError("OpenCV is required to annotate frames") from exc
        annotated = frame.copy()
        height, width = annotated.shape[:2]
        for detection in detections:
            left, top, right, bottom = [int(value) for value in detection["box"]]
            left, top = max(0, left), max(0, top)
            right, bottom = min(width - 1, right), min(height - 1, bottom)
            color = (30, 60, 230)
            cv2.rectangle(annotated, (left, top), (right, bottom), color, 2)
            label = f"{detection['class_name']} {detection['confidence']:.0%}"
            (text_width, text_height), baseline = cv2.getTextSize(
                label, cv2.FONT_HERSHEY_SIMPLEX, 0.55, 2
            )
            text_top = max(text_height + baseline + 2, top)
            cv2.rectangle(
                annotated,
                (left, text_top - text_height - baseline - 2),
                (left + text_width + 8, text_top + 2),
                color,
                -1,
            )
            cv2.putText(
                annotated,
                label,
                (left + 4, text_top - baseline),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
                cv2.LINE_AA,
            )
        return annotated
