"""
MargDarshak - Vigilant ALPR Plate Detection & Character OCR

Implements on-demand license plate localization and alphanumeric OCR for
`IncidentCrop` objects produced by `IncidentTriggerController` (Task 4.1).

Design & Privacy Guarantees:
  - Never runs continuously on camera streams; processes only triggered crops.
  - Never uses generic COCO classes as a substitute for a plate detector.
  - Never automatically downloads weights or claims OCR output is verified.
  - Marks newly recognized plates with `review_status: "unverified"` and
    low-confidence/empty reads as `"unreadable"`.
  - Avoids logging recognized plate text.
"""

from __future__ import annotations

import logging
import re
import sys
from abc import ABC, abstractmethod
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Deque, Dict, List, Literal, Optional, Set, Tuple

import numpy as np

from common import cv2_compat as cv2
from common.bbox import BBox
from common.types import Detection
from inference.base_detector import (
    DependencyUnavailableError,
    DetectorConfig,
    validate_frame_array,
)
from inference.yolo_detector import YOLODetector

_ALPR_DIR = str(Path(__file__).resolve().parent)
if _ALPR_DIR not in sys.path:
    sys.path.insert(0, _ALPR_DIR)

_EVENT_GEN_DIR = str(Path(__file__).resolve().parent.parent.parent / "event-generator")
if _EVENT_GEN_DIR not in sys.path:
    sys.path.insert(0, _EVENT_GEN_DIR)

from builder import EventBuilder, LocationInfo, PrivacyInfo, SourceInfo
from controller import IncidentCrop, IncidentTriggerController

logger = logging.getLogger(__name__)

_ALPHANUM_RE = re.compile(r"[^A-Z0-9]")


@dataclass(frozen=True)
class PlateDetection:
    """
    Localized license plate region within an `IncidentCrop`.

    Attributes:
        bounding_box: Normalized [0.0, 1.0] BBox relative to `crop.crop_image`.
        confidence: Plate detector confidence in [0.0, 1.0].
    """

    bounding_box: BBox
    confidence: float

    def __post_init__(self) -> None:
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"Plate confidence must be in [0, 1], got {self.confidence}")
        if self.bounding_box.width <= 0.0 or self.bounding_box.height <= 0.0:
            raise ValueError("Plate bounding_box must have positive width and height")


@dataclass(frozen=True)
class OCRConfig:
    """Configuration for plate preprocessing and OCR confidence gating."""

    min_ocr_confidence: float = 0.75
    min_plate_length: int = 4
    max_plate_length: int = 12
    preprocess: bool = True
    target_height: int = 64

    def __post_init__(self) -> None:
        if not (0.0 <= self.min_ocr_confidence <= 1.0):
            raise ValueError("min_ocr_confidence must be in [0.0, 1.0]")
        if self.min_plate_length < 1 or self.max_plate_length < self.min_plate_length:
            raise ValueError("Invalid min_plate_length / max_plate_length bounds")
        if self.target_height < 16:
            raise ValueError("target_height must be >= 16")


@dataclass(frozen=True)
class OCRResult:
    """Structured output of a plate OCR engine."""

    text: Optional[str]
    confidence: float
    readable: bool

    def __post_init__(self) -> None:
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(f"OCR confidence must be in [0, 1], got {self.confidence}")


@dataclass(frozen=True)
class PlateRecognitionResult:
    """
    End-to-end result for an on-demand ALPR crop evaluation.
    """

    related_event_id: str
    camera_id: str
    timestamp: datetime
    track_id: Optional[str]
    plate_detected: bool
    plate_bbox: Optional[BBox]
    plate_text: Optional[str]
    plate_detection_confidence: float
    ocr_confidence: float
    review_status: Literal["unverified", "unreadable"]
    event: Optional[Dict[str, Any]] = None


def sanitize_plate_text(raw_text: str) -> str:
    """Normalize OCR output to uppercase ASCII alphanumeric characters only."""
    return _ALPHANUM_RE.sub("", raw_text.upper())


def preprocess_plate_image(
    plate_image: np.ndarray,
    target_height: int = 64,
) -> np.ndarray:
    """
    Apply lightweight OpenCV preprocessing to a cropped plate image:
      1. Convert BGR to grayscale (if 3/4 channels).
      2. Resize proportionally to `target_height` for consistent OCR scale.
      3. Apply gentle Gaussian denoise + CLAHE local contrast enhancement.
    """
    validate_frame_array(plate_image)

    if plate_image.ndim == 3:
        if plate_image.shape[2] == 4:
            gray = cv2.cvtColor(plate_image, cv2.COLOR_BGRA2GRAY)
        elif plate_image.shape[2] == 3:
            gray = cv2.cvtColor(plate_image, cv2.COLOR_BGR2GRAY)
        else:
            gray = plate_image[:, :, 0]
    else:
        gray = plate_image

    if gray.dtype != np.uint8:
        gray = np.clip(gray, 0, 255).astype(np.uint8)

    h, w = gray.shape[:2]
    scale = target_height / float(h)
    target_width = max(16, int(round(w * scale)))
    interp = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA
    resized = cv2.resize(gray, (target_width, target_height), interpolation=interp)

    denoised = cv2.GaussianBlur(resized, (3, 3), 0)
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(4, 4))
    return clahe.apply(denoised)


class BasePlateDetector(ABC):
    """Abstract interface for dedicated license-plate localization models."""

    @abstractmethod
    def detect_plate(self, crop: IncidentCrop) -> Optional[PlateDetection]:
        """
        Locate the primary license plate inside `crop.crop_image`.
        Returns None if no plate is detected with sufficient confidence.
        """


class YOLOPlateDetector(BasePlateDetector):
    """
    Dedicated license-plate detector backed by `YOLODetector`.

    Requires a trained plate-detection model file; does not substitute generic
    COCO object classes.
    """

    def __init__(
        self,
        model_path: str | Path,
        plate_class_id: int = 0,
        conf_threshold: float = 0.80,
        iou_threshold: float = 0.45,
        imgsz: int = 320,
        model_factory: Optional[Callable[[str], Any]] = None,
    ) -> None:
        self.plate_class_id = plate_class_id
        self._detector = YOLODetector(
            model_path=model_path,
            model_name="vigilant-alpr-plate",
            model_version="0.1.0",
            config=DetectorConfig(
                conf_threshold=conf_threshold,
                iou_threshold=iou_threshold,
                imgsz=imgsz,
            ),
            model_factory=model_factory,
            normalize_boxes=True,
        )

    def load(self) -> None:
        self._detector.load()

    @property
    def is_loaded(self) -> bool:
        return self._detector.is_loaded

    def detect_plate(self, crop: IncidentCrop) -> Optional[PlateDetection]:
        if not isinstance(crop, IncidentCrop):
            raise TypeError(f"Expected IncidentCrop, got {type(crop).__name__}")

        validate_frame_array(crop.crop_image)
        if not self._detector.is_loaded:
            self._detector.load()

        detections = self._detector.predict(
            crop.crop_image,
            camera_id=crop.camera_id,
            timestamp=crop.timestamp,
        )
        plate_candidates = [
            det for det in detections if det.class_id == self.plate_class_id
        ]
        if not plate_candidates:
            return None

        best = max(plate_candidates, key=lambda d: d.confidence)
        return PlateDetection(
            bounding_box=best.bounding_box.clip(0.0, 0.0, 1.0, 1.0),
            confidence=best.confidence,
        )


class BasePlateOCR(ABC):
    """Abstract interface for license-plate character recognition."""

    def __init__(self, config: Optional[OCRConfig] = None) -> None:
        self.config = config or OCRConfig()

    @abstractmethod
    def _recognize_raw(self, image: np.ndarray) -> Tuple[str, float]:
        """Return raw `(text, confidence)` from the underlying OCR backend."""

    def recognize(self, plate_image: np.ndarray) -> OCRResult:
        """
        Validate, optionally preprocess, and recognize alphanumeric characters
        from a cropped plate image. Never raises on unreadable/low-confidence plates.
        """
        try:
            validate_frame_array(plate_image)
        except (TypeError, ValueError) as exc:
            logger.warning("Invalid plate image passed to OCR: %s", exc)
            return OCRResult(text=None, confidence=0.0, readable=False)

        processed = (
            preprocess_plate_image(plate_image, target_height=self.config.target_height)
            if self.config.preprocess
            else plate_image
        )

        try:
            raw_text, raw_conf = self._recognize_raw(processed)
        except DependencyUnavailableError:
            raise
        except Exception as exc:
            logger.warning("OCR backend error: %s", exc)
            return OCRResult(text=None, confidence=0.0, readable=False)

        confidence = max(0.0, min(1.0, float(raw_conf)))
        cleaned = sanitize_plate_text(raw_text or "")

        if (
            not cleaned
            or len(cleaned) < self.config.min_plate_length
            or len(cleaned) > self.config.max_plate_length
            or confidence < self.config.min_ocr_confidence
        ):
            return OCRResult(text=None, confidence=confidence, readable=False)

        return OCRResult(text=cleaned, confidence=confidence, readable=True)


class EasyOCRBackend(BasePlateOCR):
    """
    Optional EasyOCR-backed license plate recognizer.
    Imports `easyocr` lazily so tests and non-OCR environments stay lightweight.
    """

    def __init__(
        self,
        config: Optional[OCRConfig] = None,
        languages: Tuple[str, ...] = ("en",),
        gpu: bool = False,
        reader_factory: Optional[Callable[..., Any]] = None,
    ) -> None:
        super().__init__(config=config)
        self.languages = list(languages)
        self.gpu = gpu
        self._reader_factory = reader_factory
        self._reader: Any = None

    def load(self) -> None:
        if self._reader is not None:
            return

        if self._reader_factory is not None:
            self._reader = self._reader_factory()
            return

        try:
            import easyocr  # type: ignore[import-not-found]
        except ImportError as exc:
            raise DependencyUnavailableError(
                "The 'easyocr' package is not installed. Install it or inject a mock OCR backend."
            ) from exc

        self._reader = easyocr.Reader(self.languages, gpu=self.gpu, verbose=False)

    def _recognize_raw(self, image: np.ndarray) -> Tuple[str, float]:
        if self._reader is None:
            self.load()

        results = self._reader.readtext(
            image,
            allowlist="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789",
            detail=1,
        )
        if not results:
            return "", 0.0

        # Combine multi-token reads using minimum confidence as conservative bound
        texts: List[str] = []
        confs: List[float] = []
        for item in results:
            if len(item) >= 3:
                texts.append(str(item[1]))
                confs.append(float(item[2]))

        if not texts:
            return "", 0.0
        return "".join(texts), min(confs)


class VigilantALPRPipeline:
    """
    On-demand ALPR coordinator linking `IncidentTriggerController` crops to
    plate detection, character OCR, duplicate suppression, and `vehicle.plate.read`
    contract event generation.
    """

    def __init__(
        self,
        plate_detector: BasePlateDetector,
        ocr_engine: BasePlateOCR,
        event_builder: EventBuilder,
        model_name: str = "vigilant-alpr",
        model_version: str = "0.1.0",
        max_seen_crops: int = 500,
    ) -> None:
        self.plate_detector = plate_detector
        self.ocr_engine = ocr_engine
        self.event_builder = event_builder
        self.model_name = model_name
        self.model_version = model_version
        self._seen_keys: Set[Tuple[str, str, Optional[str], str]] = set()
        self._seen_order: Deque[Tuple[str, str, Optional[str], str]] = deque(
            maxlen=max_seen_crops
        )

    def _crop_key(self, crop: IncidentCrop) -> Tuple[str, str, Optional[str], str]:
        return (
            crop.related_event_id,
            crop.camera_id,
            crop.track_id,
            crop.class_name,
        )

    def _is_duplicate(self, crop: IncidentCrop) -> bool:
        return self._crop_key(crop) in self._seen_keys

    def _mark_processed(self, crop: IncidentCrop) -> None:
        key = self._crop_key(crop)
        if len(self._seen_order) == self._seen_order.maxlen:
            evicted = self._seen_order.popleft()
            self._seen_keys.discard(evicted)
        self._seen_order.append(key)
        self._seen_keys.add(key)

    @staticmethod
    def _map_plate_to_full_frame(crop: IncidentCrop, plate_box: BBox) -> BBox:
        """Map a normalized plate box inside `crop` back to full-frame [0, 1] coords."""
        parent = crop.bounding_box
        return BBox(
            x1=parent.x1 + plate_box.x1 * parent.width,
            y1=parent.y1 + plate_box.y1 * parent.height,
            x2=parent.x1 + plate_box.x2 * parent.width,
            y2=parent.y1 + plate_box.y2 * parent.height,
        ).clip(0.0, 0.0, 1.0, 1.0)

    def process_crop(
        self,
        crop: IncidentCrop,
        location: Optional[LocationInfo] = None,
    ) -> Optional[PlateRecognitionResult]:
        """
        Process a single `IncidentCrop` on demand.
        Returns None if the crop was already processed (duplicate suppression).
        """
        if not isinstance(crop, IncidentCrop):
            raise TypeError(f"Expected IncidentCrop, got {type(crop).__name__}")

        if self._is_duplicate(crop):
            logger.debug(
                "Skipping duplicate ALPR crop for event %s on %s",
                crop.related_event_id,
                crop.camera_id,
            )
            return None

        self._mark_processed(crop)

        plate_det = self.plate_detector.detect_plate(crop)
        if plate_det is None:
            return PlateRecognitionResult(
                related_event_id=crop.related_event_id,
                camera_id=crop.camera_id,
                timestamp=crop.timestamp,
                track_id=crop.track_id,
                plate_detected=False,
                plate_bbox=None,
                plate_text=None,
                plate_detection_confidence=0.0,
                ocr_confidence=0.0,
                review_status="unreadable",
                event=None,
            )

        crop_h, crop_w = crop.crop_image.shape[:2]
        pixel_plate_box = plate_det.bounding_box.denormalize(
            frame_width=float(crop_w),
            frame_height=float(crop_h),
        )
        px1 = max(0, int(np.floor(pixel_plate_box.x1)))
        py1 = max(0, int(np.floor(pixel_plate_box.y1)))
        px2 = min(crop_w, int(np.ceil(pixel_plate_box.x2)))
        py2 = min(crop_h, int(np.ceil(pixel_plate_box.y2)))

        if px2 <= px1 or py2 <= py1:
            return PlateRecognitionResult(
                related_event_id=crop.related_event_id,
                camera_id=crop.camera_id,
                timestamp=crop.timestamp,
                track_id=crop.track_id,
                plate_detected=False,
                plate_bbox=None,
                plate_text=None,
                plate_detection_confidence=plate_det.confidence,
                ocr_confidence=0.0,
                review_status="unreadable",
                event=None,
            )

        plate_crop_img = crop.crop_image[py1:py2, px1:px2]
        ocr_res = self.ocr_engine.recognize(plate_crop_img)
        full_plate_bbox = self._map_plate_to_full_frame(crop, plate_det.bounding_box)

        if not ocr_res.readable or ocr_res.text is None:
            return PlateRecognitionResult(
                related_event_id=crop.related_event_id,
                camera_id=crop.camera_id,
                timestamp=crop.timestamp,
                track_id=crop.track_id,
                plate_detected=True,
                plate_bbox=full_plate_bbox,
                plate_text=None,
                plate_detection_confidence=plate_det.confidence,
                ocr_confidence=ocr_res.confidence,
                review_status="unreadable",
                event=None,
            )

        det_obj = Detection(
            class_id=0,
            class_name="license_plate",
            confidence=plate_det.confidence,
            bounding_box=full_plate_bbox,
            camera_id=crop.camera_id,
            timestamp=crop.timestamp,
            track_id=crop.track_id,
        )

        event = self.event_builder.build_event(
            event_type="vehicle.plate.read",
            source=SourceInfo(
                camera_id=crop.camera_id,
                module="alpr",
                model_name=self.model_name,
                model_version=self.model_version,
            ),
            detections=[det_obj],
            severity="high",
            confidence=round(min(plate_det.confidence, ocr_res.confidence), 4),
            location=location,
            attributes={
                "plate_text": ocr_res.text,
                "plate_detection_confidence": round(plate_det.confidence, 4),
                "ocr_confidence": round(ocr_res.confidence, 4),
                "review_status": "unverified",
                "related_event_id": crop.related_event_id,
            },
            privacy=PrivacyInfo(
                contains_license_plate=True,
                contains_personal_data=True,
            ),
            event_time=crop.timestamp,
        )

        return PlateRecognitionResult(
            related_event_id=crop.related_event_id,
            camera_id=crop.camera_id,
            timestamp=crop.timestamp,
            track_id=crop.track_id,
            plate_detected=True,
            plate_bbox=full_plate_bbox,
            plate_text=ocr_res.text,
            plate_detection_confidence=plate_det.confidence,
            ocr_confidence=ocr_res.confidence,
            review_status="unverified",
            event=event,
        )

    def process_pending_triggers(
        self,
        controller: IncidentTriggerController,
        location: Optional[LocationInfo] = None,
    ) -> List[PlateRecognitionResult]:
        """
        Drain pending crops from `IncidentTriggerController` and run ALPR on demand.
        """
        crops = controller.pop_pending_crops()
        results: List[PlateRecognitionResult] = []
        for crop in crops:
            res = self.process_crop(crop, location=location)
            if res is not None:
                results.append(res)
        return results
