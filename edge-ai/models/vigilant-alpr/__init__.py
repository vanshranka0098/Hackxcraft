"""
MargDarshak - Vigilant ALPR (On-Demand) Module
"""

import sys
from pathlib import Path

_DIR = str(Path(__file__).resolve().parent)
if _DIR not in sys.path:
    sys.path.insert(0, _DIR)

from controller import (
    BufferConfig,
    FrameRingBuffer,
    IncidentCrop,
    IncidentTriggerController,
)
from ocr import (
    BasePlateDetector,
    BasePlateOCR,
    EasyOCRBackend,
    OCRConfig,
    OCRResult,
    PlateDetection,
    PlateRecognitionResult,
    VigilantALPRPipeline,
    YOLOPlateDetector,
    preprocess_plate_image,
    sanitize_plate_text,
)

__all__ = [
    "BasePlateDetector",
    "BasePlateOCR",
    "BufferConfig",
    "EasyOCRBackend",
    "FrameRingBuffer",
    "IncidentCrop",
    "IncidentTriggerController",
    "OCRConfig",
    "OCRResult",
    "PlateDetection",
    "PlateRecognitionResult",
    "VigilantALPRPipeline",
    "YOLOPlateDetector",
    "preprocess_plate_image",
    "sanitize_plate_text",
]
