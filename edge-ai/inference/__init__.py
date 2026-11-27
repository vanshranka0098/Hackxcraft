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
from inference.road_segmenter import (
    BaseRoadSegmenter,
    RoadSegmentationConfig,
    RoadSegmentationResult,
    SegFormerRoadSegmenter,
    resolve_torch_device,
)
from inference.stream_manager import FrameData, VideoStreamManager
from inference.yolo_detector import YOLODetector

__all__ = [
    "DEFAULT_CAMERA_ROUTES",
    "BaseDetector",
    "BaseRoadSegmenter",
    "DependencyUnavailableError",
    "DetectorConfig",
    "FrameData",
    "FrameRouter",
    "InferenceError",
    "ModelLoadError",
    "ONNXConfig",
    "ONNXDetector",
    "RoadSegmentationConfig",
    "RoadSegmentationResult",
    "SegFormerRoadSegmenter",
    "VideoStreamManager",
    "YOLODetector",
    "resolve_torch_device",
    "validate_frame_array",
]
