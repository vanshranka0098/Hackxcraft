"""
MargDarshak - Waterlogging Detection Package

Provides:
- `WaterloggingDetector` (YOLO object detector isolating class `waterlogging`)
- `WaterloggingClassifierDetector` (frame-level EfficientNet-B0/MobileNetV3 classifier)
- `WATERLOGGING_CLASS_MAP`
"""

from classifier import WaterloggingClassifierDetector  # type: ignore[import-not-found]
from detector import (  # type: ignore[import-not-found]
    WATERLOGGING_CLASS_ID,
    WATERLOGGING_CLASS_MAP,
    WATERLOGGING_CLASS_NAME,
    WaterloggingDetector,
)

__all__ = [
    "WATERLOGGING_CLASS_ID",
    "WATERLOGGING_CLASS_MAP",
    "WATERLOGGING_CLASS_NAME",
    "WaterloggingClassifierDetector",
    "WaterloggingDetector",
]
