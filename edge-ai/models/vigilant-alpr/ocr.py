"""
MargDarshak - Vigilant ALPR On-Demand Plate Detection & Character OCR

Processes `IncidentCrop` items produced by `IncidentTriggerController`,
running license plate localization and character OCR strictly on-demand,
and emitting `vehicle.plate.read` events conforming to API Contract v1.0.0.
"""

from __future__ import annotations

import logging
import re
import sys
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from common import cv2_compat as cv2

_ALPR_DIR = str(Path(__file__).resolve().parent)
if _ALPR_DIR not in sys.path:
    sys.path.insert(0, _ALPR_DIR)

_EVENT_GEN_DIR = str(Path(__file__).resolve().parents[2] / "event-generator")
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

from builder import EventBuilder, LocationInfo, PrivacyInfo, SourceInfo
from common.bbox import BBox
from common.types import Detection
from controller import IncidentCrop, IncidentTriggerController
from inference.base_detector import DetectorConfig
from inference.yolo_detector import YOLODetector

logger = logging.getLogger(__name__)

_ALPHANUM_RE = re.compile(r"[^A-Z0-9]")


def sanitize_plate_text(raw_text: str) -> str:
    """Normalize raw OCR text to uppercase alphanumeric characters."""
    if not raw_text:
        return ""
    return _ALPHANUM_RE.sub("", raw_text.upper())


def preprocess_plate_image(plate_image: np.ndarray) -> np.ndarray:
    """Convert BGR plate crop to contrast-enhanced grayscale for OCR."""
    if plate_image.size == 0:
        raise ValueError("plate_image cannot be empty")
    if plate_image.ndim == 3 and plate_image.shape[2] == 3:
        gray = cv2.cvtColor(plate_image, cv2.COLOR_BGR2GRAY)
    else:
        gray = plate_image.copy()
    return gray


@dataclass(frozen=True)
class OCRConfig:
    """Configuration thresholds for on-demand ALPR plate detection and OCR."""

    min_plate_confidence: float = 0.80
    min_ocr_confidence: float = 0.75
    min_plate_length: int = 4
    max_plate_length: int = 12
    model_name: str = "vigilant-alpr"
    model_version: str = "0.1.0"


@dataclass(frozen=True)
class PlateDetection:
    """Localized plate bounding box within an `IncidentCrop`."""

    bbox_crop_pixel: BBox
    confidence: float


@dataclass(frozen=True)
class OCRResult:
    """Raw character recognition output from an OCR backend."""

    text: str
    confidence: float


@dataclass(frozen=True)
class PlateRecognitionResult:
    """Combined plate localization + OCR output mapped to full-frame coordinates."""

    trigger_event_id: str
    camera_id: str
    plate_text: str
    plate_detection_confidence: float
    ocr_confidence: float
    full_frame_bbox_normalized: BBox
    review_status: str
    track_id: Optional[str] = None


class BasePlateDetector(ABC):
    """Abstract interface for localizing license plates inside a vehicle crop."""

    @abstractmethod
    def detect_plates(self, crop_image: np.ndarray) -> List[PlateDetection]:
        """Return detected license plates in crop pixel coordinates."""


class YOLOPlateDetector(BasePlateDetector):
    """YOLO-based plate localizer wrapping `YOLODetector`."""

    def __init__(
        self,
        model_path: str | Path,
        config: Optional[DetectorConfig] = None,
        model_factory: Optional[Any] = None,
    ) -> None:
        self._detector = YOLODetector(
            model_path=model_path,
            model_name="alpr-plate-yolo",
            config=config or DetectorConfig(conf_threshold=0.50),
            model_factory=model_factory,
            normalize_boxes=False,
        )

    def load(self) -> None:
        self._detector.load()

    def detect_plates(self, crop_image: np.ndarray) -> List[PlateDetection]:
        if not self._detector.is_loaded:
            self._detector.load()
        dets = self._detector.predict(crop_image, camera_id="CAM-ALPR")
        return [
            PlateDetection(bbox_crop_pixel=d.bounding_box, confidence=d.confidence)
            for d in dets
        ]


class BasePlateOCR(ABC):
    """Abstract interface for reading characters from a localized plate crop."""

    @abstractmethod
    def read_plate(self, plate_image: np.ndarray) -> Optional[OCRResult]:
        """Run OCR on a cropped license plate image."""


class EasyOCRBackend(BasePlateOCR):
    """Lazy-loaded EasyOCR wrapper for license plate text recognition."""

    def __init__(self, reader_factory: Optional[Any] = None, gpu: bool = False) -> None:
        self._reader_factory = reader_factory
        self._gpu = gpu
        self._reader: Any = None

    def _ensure_reader(self) -> Any:
        if self._reader is not None:
            return self._reader
        if self._reader_factory is not None:
            self._reader = self._reader_factory()
            return self._reader
        import easyocr  # type: ignore[import-not-found]

        self._reader = easyocr.Reader(["en"], gpu=self._gpu)
        return self._reader

    def read_plate(self, plate_image: np.ndarray) -> Optional[OCRResult]:
        processed = preprocess_plate_image(plate_image)
        reader = self._ensure_reader()
        results = reader.readtext(processed)
        if not results:
            return None
        texts: List[str] = []
        confs: List[float] = []
        for item in results:
            if len(item) >= 3:
                texts.append(str(item[1]))
                confs.append(float(item[2]))
        if not texts:
            return None
        combined_text = sanitize_plate_text("".join(texts))
        avg_conf = sum(confs) / len(confs) if confs else 0.0
        return OCRResult(text=combined_text, confidence=max(0.0, min(1.0, avg_conf)))


class VigilantALPRPipeline:
    """
    On-demand ALPR pipeline draining `IncidentTriggerController` crops and
    emitting `vehicle.plate.read` contract events.
    """

    def __init__(
        self,
        controller: IncidentTriggerController,
        plate_detector: BasePlateDetector,
        plate_ocr: BasePlateOCR,
        event_builder: EventBuilder,
        config: Optional[OCRConfig] = None,
    ) -> None:
        self.controller = controller
        self.plate_detector = plate_detector
        self.plate_ocr = plate_ocr
        self.event_builder = event_builder
        self.config = config or OCRConfig()
        self._processed_keys: Set[Tuple[str, int, Optional[str]]] = set()

    def process_pending(
        self,
        location: Optional[LocationInfo] = None,
    ) -> List[Dict[str, Any]]:
        """Process all pending incident crops and emit `vehicle.plate.read` events."""
        crops = self.controller.pop_pending_crops()
        emitted: List[Dict[str, Any]] = []

        for crop in crops:
            dedup_key = (crop.trigger_event_id, crop.frame_number, crop.track_id)
            if dedup_key in self._processed_keys:
                continue
            self._processed_keys.add(dedup_key)

            plates = self.plate_detector.detect_plates(crop.crop_image)
            for plate in plates:
                if plate.confidence < self.config.min_plate_confidence:
                    continue

                ch, cw = crop.crop_image.shape[:2]
                pb = plate.bbox_crop_pixel.clip(0.0, 0.0, float(cw), float(ch))
                x1, y1, x2, y2 = int(round(pb.x1)), int(round(pb.y1)), int(round(pb.x2)), int(round(pb.y2))
                if x2 <= x1 or y2 <= y1:
                    continue

                plate_img = crop.crop_image[y1:y2, x1:x2]
                if plate_img.size == 0:
                    continue

                ocr_res = self.plate_ocr.read_plate(plate_img)
                clean_text = sanitize_plate_text(ocr_res.text) if ocr_res else ""
                ocr_conf = float(ocr_res.confidence) if ocr_res else 0.0

                is_readable = (
                    ocr_res is not None
                    and ocr_conf >= self.config.min_ocr_confidence
                    and self.config.min_plate_length <= len(clean_text) <= self.config.max_plate_length
                )
                review_status = "unverified" if is_readable else "unreadable"
                final_plate_text = clean_text if is_readable else "UNREADABLE"

                # Map plate bbox from crop pixel coordinates to normalized full-frame coordinates
                full_x1 = crop.crop_bbox_pixel.x1 + pb.x1
                full_y1 = crop.crop_bbox_pixel.y1 + pb.y1
                full_x2 = crop.crop_bbox_pixel.x1 + pb.x2
                full_y2 = crop.crop_bbox_pixel.y1 + pb.y2
                norm_bbox = (
                    BBox(full_x1, full_y1, full_x2, full_y2)
                    .clip(0.0, 0.0, float(crop.full_frame_width), float(crop.full_frame_height))
                    .normalize(float(crop.full_frame_width), float(crop.full_frame_height))
                )

                det = Detection(
                    class_id=0,
                    class_name="license_plate",
                    confidence=plate.confidence,
                    bounding_box=norm_bbox,
                    camera_id=crop.camera_id,
                    timestamp=crop.timestamp,
                    track_id=crop.track_id,
                )

                source = SourceInfo(
                    camera_id=crop.camera_id,
                    module="alpr",
                    model_name=self.config.model_name,
                    model_version=self.config.model_version,
                )
                combined_conf = round(min(plate.confidence, ocr_conf if is_readable else plate.confidence), 4)

                event = self.event_builder.build_event(
                    event_type="vehicle.plate.read",
                    source=source,
                    detections=[det],
                    severity="high",
                    confidence=combined_conf,
                    location=location,
                    attributes={
                        "trigger_event_id": crop.trigger_event_id,
                        "plate_text": final_plate_text,
                        "plate_detection_confidence": round(plate.confidence, 4),
                        "ocr_confidence": round(ocr_conf, 4),
                        "review_status": review_status,
                    },
                    privacy=PrivacyInfo(
                        contains_license_plate=True,
                        contains_personal_data=True,
                    ),
                    event_time=crop.timestamp,
                )
                emitted.append(event)

        return emitted
