"""
MargDarshak - Edge AI Inference & Stream Package
"""

from inference.base_detector import (
    BaseDetector,
    DependencyUnavailableError,
    DetectorConfig,
    InferenceError,
    ModelLoadError,
    validate_frame_array,
)
from inference.frame_router import DEFAULT_CAMERA_ROUTES, FrameRouter
from inference.onnx_detector import ONNXConfig, ONNXDetector
from inference.stream_manager import FrameData, VideoStreamManager
from inference.yolo_detector import YOLODetector

__all__ = [
    "DEFAULT_CAMERA_ROUTES",
    "BaseDetector",
    "DependencyUnavailableError",
    "DetectorConfig",
    "FrameData",
    "FrameRouter",
    "InferenceError",
    "ModelLoadError",
    "ONNXConfig",
    "ONNXDetector",
    "VideoStreamManager",
    "YOLODetector",
    "validate_frame_array",
]
