"""
MargDarshak - End-to-End Edge AI Pipeline Orchestrator & CLI Runner (`edge-ai/main.py`)

Unifies:
1. Camera Stream Ingestion (`VideoStreamManager`: USB/DroidCam/Iriun camera index,
   DroidCam HTTP/ADB MJPEG, RTSP streams, local video files, or synthetic demo road).
2. Frame Routing (`FrameRouter`: maps `CAM-FRONT`, `CAM-REAR`, `CAM-SIDE` to modules).
3. Multi-Module AI Inference (`TrafficSafetyDetector`, `RoadDefectDetector`,
   `InfrastructureDetector`, `WaterloggingDetector`, `WaterloggingClassifierDetector`,
   `ONNXDetector`, and `HeuristicLiveDetector` fallback for hardware-free testing).
4. Optional Parallel Inference (`ParallelEdgeRunner` with bounded backpressure).
5. Multi-Camera Object Tracking (`MultiCameraTracker` / `ByteTracker`).
6. GPS Sensor Fusion (`GPSManager`, `MockFileGPSReader`, `SerialGPSReader`).
7. Event Rule & Cooldown Engine (`EventRuleEngine` + `EventBuilder` + `EventValidator`).
8. On-Demand Vigilant ALPR (`FrameRingBuffer` + `IncidentTriggerController` + `VigilantALPRPipeline`).
9. Durable Offline Queue & Edge-to-Cloud Sync (`SQLiteOutbox` + `SyncWorker` / `OutboxSyncWorker`).
10. Observability & Diagnostic HUD (`EdgeHealthMonitor` + zero-dependency `EdgeAdminServer`).
"""

from __future__ import annotations

import argparse
import importlib.util
import logging
import os
import platform
import sys
import threading
import time
from dataclasses import asdict, dataclass, field
from dataclasses import replace as _dc_replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Optional, Sequence, Tuple, Union

import numpy as np

_EDGE_AI_ROOT = Path(__file__).resolve().parent
for _sub in (
    _EDGE_AI_ROOT,
    _EDGE_AI_ROOT / "admin",
    _EDGE_AI_ROOT / "common",
    _EDGE_AI_ROOT / "inference",
    _EDGE_AI_ROOT / "tracking",
    _EDGE_AI_ROOT / "gps",
    _EDGE_AI_ROOT / "event-generator",
    _EDGE_AI_ROOT / "storage",
    _EDGE_AI_ROOT / "models" / "traffic-safety",
    _EDGE_AI_ROOT / "models" / "road-defects",
    _EDGE_AI_ROOT / "models" / "infrastructure",
    _EDGE_AI_ROOT / "models" / "footpath",
    _EDGE_AI_ROOT / "models" / "vigilant-alpr",
):
    _sub_str = str(_sub)
    if _sub_str not in sys.path:
        sys.path.insert(0, _sub_str)

from admin_server import (
    EdgeAdminServer,
    EdgeAdminState,
    get_model_style,
    resolve_detection_module,
)
from builder import DeviceInfo, EventBuilder, LocationInfo
from common import cv2_compat as cv2
from common.bbox import BBox
from common.types import Detection
from gps.reader import BaseGPSReader, GPSManager, MockFileGPSReader, SerialGPSReader
from inference.base_detector import BaseDetector, DetectorConfig
from inference.droidcam import normalize_droidcam_source
from inference.frame_router import FrameRouter
from inference.onnx_detector import ONNXConfig, ONNXDetector
from inference.yolo_detector import YOLODetector
from inference.road_segmenter import resolve_torch_device
from inference.stream_manager import FrameData, VideoSource, VideoStreamManager
from monitoring import EdgeHealthMonitor, MonitoringConfig
from nmea_parser import GPSReading
from outbox import SQLiteOutbox
from rules import DEFAULT_CLASS_RULES, ClassRuleConfig, EventRuleEngine, RuleEngineConfig
from sync_worker import HttpSenderFn, OutboxSyncWorker, SyncConfig, SyncWorker
from tracking.tracker import MultiCameraTracker, TrackerConfig


def _tag_detection_source(
    detection: Detection, module: str, model_name: Optional[str] = None
) -> Detection:
    """Attach source module provenance so each AI model keeps its own box color."""
    attrs = dict(detection.attributes or {})
    attrs["module"] = module
    if model_name:
        attrs["model_name"] = model_name
    return _dc_replace(detection, attributes=attrs)


def _load_hyphenated_module(module_name: str, file_path: Path) -> Any:
    """Load a Python module from a hyphenated directory (e.g. `road-defects`)."""
    if module_name in sys.modules:
        return sys.modules[module_name]
    spec = importlib.util.spec_from_file_location(module_name, file_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module '{module_name}' from {file_path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = mod
    spec.loader.exec_module(mod)
    return mod


_traffic_mod = _load_hyphenated_module(
    "margdarshak_traffic_detector",
    _EDGE_AI_ROOT / "models" / "traffic-safety" / "detector.py",
)
_road_mod = _load_hyphenated_module(
    "margdarshak_road_detector",
    _EDGE_AI_ROOT / "models" / "road-defects" / "detector.py",
)
_infra_mod = _load_hyphenated_module(
    "margdarshak_infra_detector",
    _EDGE_AI_ROOT / "models" / "infrastructure" / "detector.py",
)
_waterlogging_mod = _load_hyphenated_module(
    "margdarshak_waterlogging_detector",
    _EDGE_AI_ROOT / "models" / "waterlogging" / "detector.py",
)
_waterlogging_cls_mod = _load_hyphenated_module(
    "margdarshak_waterlogging_classifier",
    _EDGE_AI_ROOT / "models" / "waterlogging" / "classifier.py",
)
_footpath_mod = _load_hyphenated_module(
    "margdarshak_footpath_detector",
    _EDGE_AI_ROOT / "models" / "footpath" / "detector.py",
)

from controller import BufferConfig, FrameRingBuffer, IncidentTriggerController
from ocr import (
    BasePlateDetector,
    BasePlateOCR,
    EasyOCRBackend,
    OCRConfig,
    PlateDetection,
    VigilantALPRPipeline,
    YOLOPlateDetector,
)

TrafficSafetyDetector = _traffic_mod.TrafficSafetyDetector
TRAFFIC_SAFETY_CLASS_MAP = _traffic_mod.TRAFFIC_SAFETY_CLASS_MAP
RoadDefectDetector = _road_mod.RoadDefectDetector
ROAD_DEFECT_CLASS_MAP = _road_mod.ROAD_DEFECT_CLASS_MAP
InfrastructureDetector = _infra_mod.InfrastructureDetector
INFRASTRUCTURE_CLASS_MAP = _infra_mod.INFRASTRUCTURE_CLASS_MAP
InfrastructureSignboardDetector = _infra_mod.InfrastructureSignboardDetector
INFRASTRUCTURE_SIGNBOARD_CLASS_MAP = _infra_mod.INFRASTRUCTURE_SIGNBOARD_CLASS_MAP
WaterloggingDetector = _waterlogging_mod.WaterloggingDetector
WATERLOGGING_CLASS_MAP = _waterlogging_mod.WATERLOGGING_CLASS_MAP
WaterloggingClassifierDetector = _waterlogging_cls_mod.WaterloggingClassifierDetector
FootpathDetector = _footpath_mod.FootpathDetector
FOOTPATH_CLASS_MAP = _footpath_mod.FOOTPATH_CLASS_MAP

ZEBRA_CROSSING_CLASS_MAP: Dict[int, str] = {
    0: "clear_zebra_crossing",
    1: "faded_zebra_crossing",
}


class ZebraCrossingDetector(YOLODetector):
    """
    YOLOv8 zebra-crossing detector that disambiguates faded vs clear crosswalks
    without increasing ordinary-road false positives.

    - Standalone `faded_zebra_crossing` boxes require `standalone_faded_conf` (0.62)
      to suppress false positives on plain asphalt.
    - A detected `clear_zebra_crossing` box is reclassified to `faded_zebra_crossing`
      when either:
        (a) an overlapping `faded_zebra_crossing` candidate (IoU >= 0.30, conf >= 0.35)
            is predicted on the same crosswalk, or
        (b) the paint luminance inside the box is visibly faded
            (95th-percentile gray < 160 and bright-white pixel ratio > 185 is < 1%).
    """

    def __init__(
        self,
        model_path: Union[str, Path],
        model_name: str = "zebra-crossing-yolo",
        model_version: str = "0.1.0",
        config: Optional[DetectorConfig] = None,
        standalone_faded_conf: float = 0.62,
        overlap_faded_conf: float = 0.35,
        faded_p95_max: float = 160.0,
        faded_bright_ratio_max: float = 0.01,
    ) -> None:
        super().__init__(
            model_path=model_path,
            model_name=model_name,
            model_version=model_version,
            config=config,
        )
        self.standalone_faded_conf = standalone_faded_conf
        self.overlap_faded_conf = overlap_faded_conf
        self.faded_p95_max = faded_p95_max
        self.faded_bright_ratio_max = faded_bright_ratio_max

    def _is_visually_faded(self, image: np.ndarray, bbox: BBox) -> bool:
        h, w = image.shape[:2]
        if bbox.x2 <= 1.0001 and bbox.y2 <= 1.0001:
            x1, y1 = int(bbox.x1 * w), int(bbox.y1 * h)
            x2, y2 = int(bbox.x2 * w), int(bbox.y2 * h)
        else:
            x1, y1, x2, y2 = int(bbox.x1), int(bbox.y1), int(bbox.x2), int(bbox.y2)
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w, x2), min(h, y2)
        if x2 <= x1 or y2 <= y1:
            return False
        crop = image[y1:y2, x1:x2]
        if crop.size == 0:
            return False
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
        p95 = float(np.percentile(gray, 95))
        bright_ratio = float(np.mean(gray > 185))
        return p95 < self.faded_p95_max and bright_ratio < self.faded_bright_ratio_max

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        raw = super()._predict_raw(image=image, camera_id=camera_id, timestamp=timestamp)
        if not raw:
            return raw

        clear_dets = [d for d in raw if d.class_name == "clear_zebra_crossing"]
        faded_dets = [d for d in raw if d.class_name == "faded_zebra_crossing"]
        other_dets = [
            d for d in raw
            if d.class_name not in ("clear_zebra_crossing", "faded_zebra_crossing")
        ]

        used_faded: set[int] = set()
        resolved: List[Detection] = list(other_dets)

        for cdet in clear_dets:
            best_f_idx = -1
            best_f_conf = 0.0
            for idx, fdet in enumerate(faded_dets):
                if fdet.confidence < self.overlap_faded_conf:
                    continue
                if cdet.bounding_box.iou(fdet.bounding_box) >= 0.30 and fdet.confidence > best_f_conf:
                    best_f_conf = fdet.confidence
                    best_f_idx = idx

            if best_f_idx >= 0:
                used_faded.add(best_f_idx)
                resolved.append(
                    _dc_replace(
                        cdet,
                        class_id=1,
                        class_name="faded_zebra_crossing",
                        confidence=max(cdet.confidence, best_f_conf),
                    )
                )
            elif self._is_visually_faded(image, cdet.bounding_box):
                resolved.append(
                    _dc_replace(
                        cdet,
                        class_id=1,
                        class_name="faded_zebra_crossing",
                    )
                )
            else:
                resolved.append(cdet)

        for idx, fdet in enumerate(faded_dets):
            if idx in used_faded:
                continue
            if fdet.confidence >= self.standalone_faded_conf:
                resolved.append(fdet)

        return resolved

_parallel_mod = _load_hyphenated_module(
    "margdarshak_parallel_runner",
    _EDGE_AI_ROOT / "experiments" / "parallel-inference" / "parallel_runner.py",
)
ParallelEdgeRunner = _parallel_mod.ParallelEdgeRunner
CombinedFrameOutput = _parallel_mod.CombinedFrameOutput

logger = logging.getLogger(__name__)


class HeuristicLiveDetector(BaseDetector):
    """
    Stabilized OpenCV region-contrast detector used when live camera testing is
    requested (`backend='demo'`) or when pretrained `.pt` weights are not present locally.

    Features:
    - Blank-screen, dark-lens, and uniform-sky rejection (returns no detections when
      the scene lacks real structural contrast).
    - Coarse grid-cell contrast analysis (eliminates single-pixel noise jumping).
    - Exponential Moving Average (EMA) + deadband locking + hold-frame hysteresis
      so bounding boxes remain rock-steady with zero blinking.
    """

    def __init__(
        self,
        module: str = "road_defect",
        model_name: str = "live-cv-detector",
        model_version: str = "1.0.0",
        config: Optional[DetectorConfig] = None,
        emit_interval_frames: int = 1,
    ) -> None:
        super().__init__(
            model_name=model_name,
            model_version=model_version,
            config=config or DetectorConfig(conf_threshold=0.25),
        )
        self.module = module
        self.emit_interval_frames = max(1, int(emit_interval_frames))
        self._call_count = 0
        self._smooth_box: Optional[Tuple[float, float, float, float]] = None
        self._hold_frames: int = 0
        self._active_class: Optional[Tuple[int, str, float]] = None

    def load(self) -> None:
        self._loaded = True

    def _find_salient_cell(
        self,
        roi: np.ndarray,
        mode: str,
        grid_cols: int = 6,
        grid_rows: int = 4,
    ) -> Optional[Tuple[float, float, float]]:
        """
        Divide ROI into a coarse grid and return `(rel_cx, rel_cy, strength)` for the
        strongest real structural region, or None if the ROI is uniform/blank.
        """
        rh, rw = roi.shape[:2]
        if rh < grid_rows * 4 or rw < grid_cols * 4:
            return None

        roi_f = roi.astype(np.float32)
        roi_mean = float(roi_f.mean())
        roi_std = float(roi_f.std())

        # Reject black screens, covered lenses, uniform walls, or flat bright sky
        if roi_std < 3.5 or roi_mean < 12.0 or roi_mean > 242.0:
            return None

        cell_h = rh // grid_rows
        cell_w = rw // grid_cols
        cropped = roi_f[: cell_h * grid_rows, : cell_w * grid_cols]
        cells = cropped.reshape(grid_rows, cell_h, grid_cols, cell_w)
        cell_means = cells.mean(axis=(1, 3))
        cell_stds = cells.std(axis=(1, 3))

        if mode == "dark":
            # Dark road defect patch relative to surrounding road surface
            scores = (roi_mean - cell_means) + 0.35 * cell_stds
            min_score = 16.0
        elif mode == "bright":
            # Specular reflection / standing water patch on lower road
            scores = (cell_means - roi_mean) + 0.25 * cell_stds
            min_score = 32.0
        else:
            # High-texture foreground object / roadside structure
            scores = cell_stds
            min_score = 24.0

        best_idx = int(np.argmax(scores))
        br, bc = divmod(best_idx, grid_cols)
        best_score = float(scores[br, bc])
        if best_score < min_score:
            return None

        rel_cx = (bc + 0.5) / float(grid_cols)
        rel_cy = (br + 0.5) / float(grid_rows)
        return rel_cx, rel_cy, best_score

    def _predict_raw(
        self,
        image: np.ndarray,
        camera_id: str,
        timestamp: datetime,
    ) -> List[Detection]:
        self._call_count += 1
        if (self._call_count - 1) % self.emit_interval_frames != 0:
            return []

        h, w = image.shape[:2]
        gray = (
            cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
            if image.ndim == 3 and image.shape[2] == 3
            else image
        )

        # Global blank-screen / lens-covered check: immediately clear all boxes
        full_mean = float(gray.mean())
        full_std = float(gray.std())
        if full_std < 12.0 or full_mean < 10.0 or full_mean > 245.0:
            self._smooth_box = None
            self._hold_frames = 0
            return []

        # Hold class label steady for 90 frames (~3s) so label never flickers
        cycle_idx = ((self._call_count - 1) // self.emit_interval_frames) // 90

        if self.module == "road_defect":
            y0, y1_roi = int(h * 0.52), h
            x0, x1_roi = int(w * 0.08), int(w * 0.92)
            found = self._find_salient_cell(gray[y0:y1_roi, x0:x1_roi], mode="dark")
            bw, bh = 0.22, 0.16
            classes = [
                (0, "pothole", 0.91),
                (1, "surface_damage", 0.86),
                (2, "faded_zebra_crossing", 0.81),
            ]
            candidate_cls = classes[cycle_idx % len(classes)]
        elif self.module == "waterlogging":
            y0, y1_roi = int(h * 0.60), h
            x0, x1_roi = int(w * 0.10), int(w * 0.90)
            found = self._find_salient_cell(gray[y0:y1_roi, x0:x1_roi], mode="bright")
            bw, bh = 0.26, 0.15
            candidate_cls = (3, "waterlogging", 0.84)
        elif self.module == "infrastructure":
            y0, y1_roi = int(h * 0.18), int(h * 0.68)
            x0, x1_roi = 0, int(w * 0.34)
            found = self._find_salient_cell(gray[y0:y1_roi, x0:x1_roi], mode="texture")
            bw, bh = 0.18, 0.20
            classes = [
                (0, "damaged_signboard", 0.87),
                (1, "broken_divider", 0.83),
            ]
            candidate_cls = classes[cycle_idx % len(classes)]
        else:
            # traffic_safety
            y0, y1_roi = int(h * 0.22), int(h * 0.82)
            x0, x1_roi = int(w * 0.15), int(w * 0.85)
            found = self._find_salient_cell(gray[y0:y1_roi, x0:x1_roi], mode="texture")
            bw, bh = 0.24, 0.22
            classes = [
                (2, "car", 0.92),
                (0, "pedestrian_crossing_risk", 0.85),
                (5, "bus", 0.89),
            ]
            candidate_cls = classes[cycle_idx % len(classes)]

        if found is not None:
            rel_cx, rel_cy, _ = found
            cx = (x0 + rel_cx * (x1_roi - x0)) / max(float(w), 1.0)
            cy = (y0 + rel_cy * (y1_roi - y0)) / max(float(h), 1.0)
            tx1 = max(0.02, min(0.98 - bw, cx - bw / 2.0))
            ty1 = max(0.02, min(0.98 - bh, cy - bh / 2.0))
            tx2 = min(0.98, tx1 + bw)
            ty2 = min(0.98, ty1 + bh)

            if self._smooth_box is None:
                self._smooth_box = (tx1, ty1, tx2, ty2)
            else:
                sx1, sy1, sx2, sy2 = self._smooth_box
                # Deadband: ignore tiny shifts (< 4% of frame) so the box stays rock-steady
                if abs(tx1 - sx1) > 0.04 or abs(ty1 - sy1) > 0.04:
                    alpha = 0.12
                    self._smooth_box = (
                        sx1 + alpha * (tx1 - sx1),
                        sy1 + alpha * (ty1 - sy1),
                        sx2 + alpha * (tx2 - sx2),
                        sy2 + alpha * (ty2 - sy2),
                    )
            self._hold_frames = 12
            self._active_class = candidate_cls
        elif self._hold_frames > 0 and self._smooth_box is not None and self._active_class is not None:
            # Keep box steady across brief dips without blinking
            self._hold_frames -= 1
        else:
            self._smooth_box = None
            self._active_class = None
            return []

        sx1, sy1, sx2, sy2 = self._smooth_box
        cls_id, cls_name, base_conf = self._active_class or candidate_cls

        return [
            Detection(
                class_id=cls_id,
                class_name=cls_name,
                confidence=base_conf,
                bounding_box=BBox(
                    x1=round(sx1, 4),
                    y1=round(sy1, 4),
                    x2=round(sx2, 4),
                    y2=round(sy2, 4),
                ),
                camera_id=camera_id,
                timestamp=timestamp,
            )
        ]


def make_synthetic_capture_factory(
    width: int = 640,
    height: int = 480,
    total_frames: int = 30,
) -> Callable[[Any], Any]:
    """
    Create an in-memory synthetic road-camera capture factory for testing or
    headless demo runs when no physical USB camera or video file is attached.
    """

    class _SyntheticRoadCapture:
        def __init__(self, source: Any) -> None:
            self.source = source
            self._opened = True
            self._idx = 0

        def isOpened(self) -> bool:
            return self._opened

        def read(self) -> Tuple[bool, Optional[np.ndarray]]:
            if not self._opened or self._idx >= total_frames:
                return False, None
            frame = np.full((height, width, 3), 90, dtype=np.uint8)
            cv2.rectangle(frame, (0, height // 2), (width, height), (60, 60, 60), -1)
            px = int((self._idx * 37) % (width - 120)) + 40
            py = int(height * 0.65)
            cv2.ellipse(frame, (px, py), (35, 20), 0, 0, 360, (20, 20, 20), -1)
            self._idx += 1
            return True, frame

        def release(self) -> None:
            self._opened = False

    return _SyntheticRoadCapture


def discover_available_cameras(max_index: int = 4) -> List[Dict[str, Any]]:
    """
    Probe local OpenCV camera indices `0..max_index` (including USB webcams,
    DroidCam USB/Wi-Fi virtual cameras, and Iriun Webcam devices).
    """
    found: List[Dict[str, Any]] = []
    for idx in range(max_index + 1):
        cap = cv2.VideoCapture(idx)
        try:
            if cap is not None and cap.isOpened():
                ok, frame = cap.read()
                h, w = (int(frame.shape[0]), int(frame.shape[1])) if (ok and frame is not None) else (0, 0)
                found.append(
                    {
                        "index": idx,
                        "readable": bool(ok and frame is not None),
                        "width": w,
                        "height": h,
                    }
                )
        finally:
            if cap is not None:
                cap.release()
    return found


@dataclass(frozen=True)
class CameraConfig:
    """Configuration for a single camera or video-file stream."""

    camera_id: str
    source: VideoSource
    frame_skip: int = 0
    enabled: bool = True
    reconnect: bool = False
    max_reconnect_attempts: int = 3
    reconnect_base_delay_seconds: float = 0.5
    reconnect_max_delay_seconds: float = 10.0
    use_video_timestamps: bool = False
    pace_to_fps: bool = False
    capture_factory: Optional[Callable[[Any], Any]] = None

    def __post_init__(self) -> None:
        if not self.camera_id or not self.camera_id.strip():
            raise ValueError("CameraConfig.camera_id cannot be empty")
        if isinstance(self.source, int):
            if self.source < 0:
                raise ValueError(f"CameraConfig.source index must be >= 0, got {self.source}")
        elif isinstance(self.source, (str, Path)):
            if not str(self.source).strip():
                raise ValueError("CameraConfig.source path/URL cannot be empty")
        else:
            raise TypeError(f"CameraConfig.source must be int, str, or Path, got {type(self.source).__name__}")
        if self.frame_skip < 0:
            raise ValueError(f"CameraConfig.frame_skip must be >= 0, got {self.frame_skip}")
        if self.max_reconnect_attempts < 0:
            raise ValueError(
                f"CameraConfig.max_reconnect_attempts must be >= 0, got {self.max_reconnect_attempts}"
            )
        if self.reconnect_base_delay_seconds < 0.0:
            raise ValueError(
                f"CameraConfig.reconnect_base_delay_seconds must be >= 0, got {self.reconnect_base_delay_seconds}"
            )
        if self.reconnect_max_delay_seconds < self.reconnect_base_delay_seconds:
            raise ValueError(
                "CameraConfig.reconnect_max_delay_seconds must be >= reconnect_base_delay_seconds"
            )


@dataclass(frozen=True)
class DetectorModuleConfig:
    """Configuration for one AI detection module."""

    enabled: bool = True
    model_path: Optional[Union[str, Path]] = None
    conf_threshold: float = 0.70
    iou_threshold: float = 0.45
    imgsz: int = 640
    backend: Literal["yolo", "onnx", "classifier", "demo"] = "yolo"
    device: str = "auto"
    road_roi_top_ratio: Optional[float] = None
    class_map: Optional[Dict[int, str]] = None
    class_conf_thresholds: Optional[Dict[str, float]] = None
    # Optional list-style configuration fields (full-stack pipeline compatibility)
    module: Optional[str] = None
    model_name: Optional[str] = None
    model_version: str = "0.1.0"
    detector_config: Optional[DetectorConfig] = None
    onnx_config: Optional[ONNXConfig] = None
    detector_instance: Optional[BaseDetector] = None

    def __post_init__(self) -> None:
        if self.module is not None and self.module not in (
            "road_defect",
            "traffic_safety",
            "infrastructure",
            "waterlogging",
            "zebra_crossing",
            "footpath",
        ):
            raise ValueError(f"Unsupported detector module '{self.module}'")
        if not (0.0 <= self.conf_threshold <= 1.0):
            raise ValueError(
                f"DetectorModuleConfig.conf_threshold must be in [0.0, 1.0], got {self.conf_threshold}"
            )
        if not (0.0 <= self.iou_threshold <= 1.0):
            raise ValueError(
                f"DetectorModuleConfig.iou_threshold must be in [0.0, 1.0], got {self.iou_threshold}"
            )
        if self.imgsz <= 0:
            raise ValueError(f"DetectorModuleConfig.imgsz must be > 0, got {self.imgsz}")
        if self.backend not in ("yolo", "onnx", "classifier", "demo"):
            raise ValueError(f"Unsupported backend '{self.backend}'")
        if not self.device or not self.device.strip():
            raise ValueError("DetectorModuleConfig.device cannot be empty")
        if self.model_path is not None and not str(self.model_path).strip():
            raise ValueError("DetectorModuleConfig.model_path cannot be empty when provided")
        if self.road_roi_top_ratio is not None and not (0.0 <= self.road_roi_top_ratio < 1.0):
            raise ValueError(
                f"DetectorModuleConfig.road_roi_top_ratio must be in [0.0, 1.0), got {self.road_roi_top_ratio}"
            )


@dataclass(frozen=True)
class RoadSegmentationModuleConfig:
    """Configuration for road-area semantic segmentation."""

    enabled: bool = False
    model_path: Optional[Union[str, Path]] = None
    target_label: str = "road"
    device: str = "auto"
    cameras: Optional[Tuple[str, ...]] = None
    frame_interval: int = 1

    def __post_init__(self) -> None:
        if self.frame_interval < 1:
            raise ValueError(f"frame_interval must be >= 1, got {self.frame_interval}")


@dataclass(frozen=True)
class ALPRConfig:
    """Configuration for on-demand Vigilant ALPR."""

    enabled: bool = False
    plate_model_path: Optional[Union[str, Path]] = None
    plate_conf_threshold: float = 0.80
    ocr_min_confidence: float = 0.75
    buffer_config: BufferConfig = field(default_factory=BufferConfig)
    ocr_config: OCRConfig = field(default_factory=OCRConfig)
    plate_detector: Optional[BasePlateDetector] = None
    plate_ocr: Optional[BasePlateOCR] = None


@dataclass(frozen=True)
class GPSConfig:
    """Configuration for GPS ingestion."""

    mode: Literal["none", "mock_file", "file", "serial", "simulated", "static"] = "none"
    file_path: Optional[Union[str, Path]] = None
    loop: bool = True
    serial_port: Optional[str] = None
    baudrate: int = 9600
    latitude: float = 23.2266
    longitude: float = 72.6336
    speed_kmh: float = 28.0
    fallback_to_simulated: bool = True
    reader_instance: Optional[BaseGPSReader] = None

    def __post_init__(self) -> None:
        if self.mode not in ("none", "mock_file", "file", "serial", "simulated", "static"):
            raise ValueError(f"Unsupported GPS mode '{self.mode}'")
        if self.baudrate <= 0:
            raise ValueError("GPS baudrate must be > 0")


@dataclass(frozen=True)
class OutboxConfig:
    """Configuration for local durable SQLite outbox."""

    db_path: Union[str, Path] = "./edge_storage.db"
    max_retries: int = 5
    base_backoff_seconds: float = 5.0

    def __post_init__(self) -> None:
        if not str(self.db_path).strip():
            raise ValueError("OutboxConfig.db_path cannot be empty")
        if self.max_retries < 1:
            raise ValueError(f"OutboxConfig.max_retries must be >= 1, got {self.max_retries}")
        if self.base_backoff_seconds < 0.0:
            raise ValueError(
                f"OutboxConfig.base_backoff_seconds must be >= 0, got {self.base_backoff_seconds}"
            )


@dataclass(frozen=True)
class AdminConfig:
    """Configuration for Edge AI Diagnostic Admin Dashboard."""

    enabled: bool = False
    host: str = "0.0.0.0"
    port: int = 8088


@dataclass(frozen=True)
class PipelineConfig:
    """Top-level configuration for `EdgePipeline`."""

    device_id: str = "BUS-001-EDGE-01"
    bus_id: str = "BUS-001"
    cameras: Sequence[CameraConfig] = ()
    traffic_safety: DetectorModuleConfig = field(
        default_factory=lambda: DetectorModuleConfig(enabled=True, conf_threshold=0.65)
    )
    road_defect: DetectorModuleConfig = field(
        default_factory=lambda: DetectorModuleConfig(enabled=True, conf_threshold=0.70)
    )
    infrastructure: DetectorModuleConfig = field(
        default_factory=lambda: DetectorModuleConfig(enabled=True, conf_threshold=0.70)
    )
    waterlogging: DetectorModuleConfig = field(
        default_factory=lambda: DetectorModuleConfig(
            enabled=False, conf_threshold=0.45, imgsz=960
        )
    )
    zebra_crossing: DetectorModuleConfig = field(
        default_factory=lambda: DetectorModuleConfig(enabled=False, conf_threshold=0.35)
    )
    footpath: DetectorModuleConfig = field(
        default_factory=lambda: DetectorModuleConfig(enabled=False, conf_threshold=0.35)
    )
    detectors: Sequence[DetectorModuleConfig] = ()
    routes: Optional[Dict[str, Sequence[str]]] = None
    rule_engine_config: Optional[RuleEngineConfig] = None
    class_rules: Optional[Dict[str, ClassRuleConfig]] = None
    road_segmentation: RoadSegmentationModuleConfig = field(
        default_factory=RoadSegmentationModuleConfig
    )
    alpr: ALPRConfig = field(default_factory=ALPRConfig)
    gps: GPSConfig = field(default_factory=GPSConfig)
    outbox: OutboxConfig = field(default_factory=OutboxConfig)
    sync: SyncConfig = field(default_factory=lambda: SyncConfig(enabled=False))
    monitoring: MonitoringConfig = field(default_factory=MonitoringConfig)
    min_count_confidence: float = 0.0
    admin: AdminConfig = field(default_factory=AdminConfig)
    tracker_config: TrackerConfig = field(default_factory=TrackerConfig)
    max_cycles: Optional[int] = None
    max_frames_per_camera: Optional[int] = None
    display: bool = False
    parallel_inference: bool = False
    parallel_queue_maxsize: int = 8
    parallel_backpressure: str = "drop_oldest"

    def __post_init__(self) -> None:
        if not self.device_id or not self.device_id.strip():
            raise ValueError("device_id cannot be empty")
        if not self.bus_id or not self.bus_id.strip():
            raise ValueError("bus_id cannot be empty")
        if self.max_cycles is not None and self.max_cycles < 1:
            raise ValueError("max_cycles must be >= 1 when specified")
        if self.max_frames_per_camera is not None and self.max_frames_per_camera < 1:
            raise ValueError("max_frames_per_camera must be >= 1 when specified")

        seen_cams = set()
        for cam in self.cameras:
            if cam.camera_id in seen_cams:
                raise ValueError(f"Duplicate camera_id in config: '{cam.camera_id}'")
            seen_cams.add(cam.camera_id)


@dataclass
class PipelineStats:
    """Execution telemetry counters for `EdgePipeline`."""

    cycles: int = 0
    frames_processed: int = 0
    detections_count: int = 0
    events_generated: int = 0
    events_enqueued: int = 0
    events_synced: int = 0
    events_retried: int = 0
    events_dead_lettered: int = 0
    heartbeats_sent: int = 0
    alpr_events_enqueued: int = 0
    alpr_events_generated: int = 0
    masks_computed: int = 0
    camera_errors: int = 0
    detector_errors: int = 0
    segmentation_errors: int = 0
    outbox_errors: int = 0
    parallel_dropped_frames: int = 0
    parallel_worker_failures: int = 0
    latest_gps: Optional[Dict[str, Optional[float]]] = None


def collect_startup_diagnostics(config: PipelineConfig) -> Dict[str, Any]:
    """
    Collect environment, hardware, model, camera, outbox, and sync diagnostics.
    Never includes authentication tokens or secrets.
    """
    if cv2.HAS_NATIVE_CV2:
        cv2_ver = getattr(cv2, "__version__", "unknown")
    else:
        cv2_ver = "compat-fallback"

    cuda_ok = False
    torch_ver = "unavailable"
    gpu_name: Optional[str] = None
    try:
        import torch  # type: ignore[import-not-found]
        torch_ver = getattr(torch, "__version__", "unknown")
        cuda_ok = bool(torch.cuda.is_available())
        if cuda_ok:
            gpu_name = torch.cuda.get_device_name(0)
    except Exception:
        pass

    try:
        import onnxruntime  # type: ignore[import-not-found]
        ort_ver: Optional[str] = getattr(onnxruntime, "__version__", "unknown")
    except Exception:
        ort_ver = None

    models_info: Dict[str, Dict[str, Any]] = {}
    if config.detectors:
        module_cfgs = [
            (dcfg.module or f"detector_{idx}", dcfg)
            for idx, dcfg in enumerate(config.detectors)
        ]
    else:
        module_cfgs = [
            ("traffic_safety", config.traffic_safety),
            ("road_defect", config.road_defect),
            ("infrastructure", config.infrastructure),
            ("waterlogging", config.waterlogging),
        ]

    for mod_name, mod_cfg in module_cfgs:
        if not mod_cfg.enabled:
            continue
        p = Path(mod_cfg.model_path) if mod_cfg.model_path is not None else None
        models_info[mod_name] = {
            "backend": mod_cfg.backend,
            "requested_device": mod_cfg.device,
            "resolved_device": resolve_torch_device(mod_cfg.device),
            "model_path": str(p) if p is not None else None,
            "model_exists": bool(p is not None and p.is_file()),
        }

    cameras_info = [
        {"camera_id": cam.camera_id, "source": str(cam.source), "enabled": cam.enabled}
        for cam in config.cameras
    ]

    sync_endpoint = None
    if config.sync.enabled:
        sync_endpoint = config.sync.backend_base_url or config.sync.endpoint_url

    return {
        "python_version": platform.python_version(),
        "os": platform.platform(),
        "opencv_version": cv2_ver,
        "torch_version": torch_ver,
        "cuda_available": cuda_ok,
        "gpu_model": gpu_name,
        "onnxruntime_version": ort_ver,
        "models": models_info,
        "cameras": cameras_info,
        "outbox_db": str(config.outbox.db_path),
        "sync_enabled": config.sync.enabled,
        "sync_endpoint": sync_endpoint,
    }


def log_startup_diagnostics(diag: Dict[str, Any]) -> None:
    """Emit structured startup diagnostics and warnings without leaking secrets."""
    logger.info(
        "Startup diagnostics: python=%s, os=%s, cv2=%s, torch=%s, cuda=%s, gpu=%s",
        diag["python_version"],
        diag["os"],
        diag["opencv_version"],
        diag["torch_version"],
        diag["cuda_available"],
        diag["gpu_model"],
    )
    logger.info(
        "Pipeline config: cameras=%s, outbox_db=%s, sync_enabled=%s",
        diag["cameras"],
        diag["outbox_db"],
        diag["sync_enabled"],
    )
    for mod_name, m in diag["models"].items():
        logger.info(
            "Model '%s': backend=%s, device=%s (requested=%s), path=%s, exists=%s",
            mod_name,
            m["backend"],
            m["resolved_device"],
            m["requested_device"],
            m["model_path"],
            m["model_exists"],
        )
        if m["backend"] == "onnx" and diag["onnxruntime_version"] is None:
            logger.warning(
                "Detector '%s' configured with backend='onnx' but optional 'onnxruntime' is not installed.",
                mod_name,
            )
    if diag["onnxruntime_version"] is None:
        logger.debug("Optional dependency 'onnxruntime' not installed (PyTorch backend active).")


class EdgePipeline:
    """
    Central Edge AI orchestrator connecting streams, detectors, ByteTrack,
    EventRuleEngine, on-demand ALPR, GPS, SQLiteOutbox, SyncWorker/OutboxSyncWorker,
    HealthMonitor, and optional EdgeAdminServer HUD.
    """

    def __init__(
        self,
        config: PipelineConfig,
        streams: Optional[Dict[str, VideoStreamManager]] = None,
        frame_router: Optional[FrameRouter] = None,
        detectors: Optional[Dict[str, BaseDetector]] = None,
        tracker: Optional[MultiCameraTracker] = None,
        rule_engine: Optional[EventRuleEngine] = None,
        gps_reader: Optional[BaseGPSReader] = None,
        outbox: Optional[SQLiteOutbox] = None,
        frame_buffer: Optional[FrameRingBuffer] = None,
        trigger_controller: Optional[IncidentTriggerController] = None,
        alpr_pipeline: Optional[VigilantALPRPipeline] = None,
        sync_worker: Optional[SyncWorker] = None,
        monitor: Optional[EdgeHealthMonitor] = None,
    ) -> None:
        self.config = config
        self._injected_streams = streams
        self._injected_detectors = detectors
        self._injected_gps = gps_reader
        self._injected_outbox = outbox
        self._injected_alpr_pipeline = alpr_pipeline
        self._injected_sync_worker = sync_worker
        self._injected_monitor = monitor

        self._frame_router = frame_router or FrameRouter(routes=config.routes)
        self._tracker = tracker or MultiCameraTracker(config=config.tracker_config)
        self._event_builder = EventBuilder(
            device=DeviceInfo(device_id=config.device_id, bus_id=config.bus_id)
        )
        if rule_engine is not None:
            self._rule_engine = rule_engine
        elif config.class_rules is not None or config.rule_engine_config is not None:
            self._rule_engine = EventRuleEngine(
                event_builder=self._event_builder,
                class_rules=config.class_rules,
                config=config.rule_engine_config,
            )
        elif config.waterlogging.enabled:
            synced_rules = dict(DEFAULT_CLASS_RULES)
            synced_rules["waterlogging"] = _dc_replace(
                synced_rules["waterlogging"],
                min_confidence=config.waterlogging.conf_threshold,
            )
            self._rule_engine = EventRuleEngine(
                event_builder=self._event_builder,
                class_rules=synced_rules,
            )
        else:
            self._rule_engine = EventRuleEngine(event_builder=self._event_builder)

        self._streams: Dict[str, VideoStreamManager] = {}
        self._detectors: Dict[str, BaseDetector] = {}
        self._latest_detections: Dict[str, List[Detection]] = {}
        self._gps_reader: Optional[BaseGPSReader] = None
        self._outbox: Optional[SQLiteOutbox] = None
        self._frame_buffer: Optional[FrameRingBuffer] = frame_buffer
        self._trigger_controller: Optional[IncidentTriggerController] = trigger_controller
        self._alpr_pipeline: Optional[VigilantALPRPipeline] = alpr_pipeline
        self._sync_worker: Optional[SyncWorker] = None
        self._outbox_sync_worker: Optional[OutboxSyncWorker] = None
        self._monitor: Optional[EdgeHealthMonitor] = monitor
        self._parallel_runner: Optional[ParallelEdgeRunner] = None

        self._running: bool = False
        self._stream_lock = threading.RLock()
        self._step_lock = threading.RLock()
        self._bg_sync_in_progress: bool = False
        self._owner_thread_id: Optional[int] = None
        self._last_outbox_monitor_refresh_mono: float = 0.0
        self._last_frame_time: float = time.time()
        self._fps_window: List[float] = []
        self.stats = PipelineStats()

        self.admin_server: Optional[EdgeAdminServer] = None
        if config.admin.enabled:
            self.admin_server = EdgeAdminServer(
                host=config.admin.host,
                port=config.admin.port,
                sync_callback=self._manual_sync,
                camera_switch_callback=self.switch_camera_source,
            )
            self._init_admin_state()

    # Public aliases for compatibility with both HEAD & origin/jeet callers
    @property
    def streams(self) -> Dict[str, VideoStreamManager]:
        return self._streams

    @property
    def detectors(self) -> Dict[str, BaseDetector]:
        return self._detectors

    @property
    def outbox(self) -> Optional[SQLiteOutbox]:
        return self._outbox

    @property
    def sync_worker(self) -> Optional[Union[SyncWorker, OutboxSyncWorker]]:
        return self._sync_worker or self._outbox_sync_worker

    @property
    def event_builder(self) -> EventBuilder:
        return self._event_builder

    @property
    def rule_engine(self) -> EventRuleEngine:
        return self._rule_engine

    @property
    def router(self) -> FrameRouter:
        return self._frame_router

    @property
    def tracker(self) -> MultiCameraTracker:
        return self._tracker

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def active_detectors(self) -> Tuple[str, ...]:
        return tuple(self._detectors.keys())

    @property
    def active_cameras(self) -> Tuple[str, ...]:
        return tuple(cam_id for cam_id, stream in self._streams.items() if stream.is_open)

    @property
    def latest_detections(self) -> Dict[str, List[Detection]]:
        return {cam: list(dets) for cam, dets in self._latest_detections.items()}

    def _manual_sync(self) -> Any:
        if self._outbox_sync_worker is not None and self._outbox is not None:
            res = self._outbox_sync_worker.sync_once()
            self.stats.events_synced += res.acknowledged
            self.stats.events_retried += res.retried
            self.stats.events_dead_lettered += res.dead_lettered
            return res
        if self._sync_worker is not None and self._outbox is not None:
            return self._sync_worker.sync_once(outbox=self._outbox)
        return None

    def _init_admin_state(self) -> None:
        if self.admin_server is None:
            return
        state = self.admin_server.state
        state.device_id = self.config.device_id
        state.bus_id = self.config.bus_id
        state.backend_url = self.config.sync.backend_base_url or self.config.sync.endpoint_url
        state.gps_mode = self.config.gps.mode

        if self.config.cameras:
            cam = self.config.cameras[0]
            state.camera_id = cam.camera_id
            state.camera_source = str(cam.source)
            src_str = str(cam.source).lower()
            if "http://" in src_str or "https://" in src_str or "rtsp://" in src_str:
                state.connection_mode = "Wireless (Wi-Fi/HTTP Stream)"
            elif "127.0.0.1:4747" in src_str or "usb" in src_str:
                state.connection_mode = "USB Cable (ADB Port Forward)"
            elif src_str.isdigit():
                state.connection_mode = f"Local Webcam (Index {src_str})"
            else:
                state.connection_mode = "Synthetic Road Camera"

        model_list = []
        if self.config.detectors:
            for dcfg in self.config.detectors:
                if dcfg.enabled:
                    mod = dcfg.module or "detector"
                    model_list.append(
                        {
                            "module_name": mod.replace("_", " ").title(),
                            "model_name": dcfg.model_name or mod,
                            "backend": dcfg.backend,
                            "threshold": (
                                dcfg.detector_config.conf_threshold
                                if dcfg.detector_config
                                else dcfg.conf_threshold
                            ),
                            "enabled": True,
                        }
                    )
        else:
            for mod_name, dcfg in (
                ("traffic_safety", self.config.traffic_safety),
                ("road_defect", self.config.road_defect),
                ("infrastructure", self.config.infrastructure),
                ("waterlogging", self.config.waterlogging),
                ("zebra_crossing", self.config.zebra_crossing),
                ("footpath", self.config.footpath),
            ):
                if dcfg.enabled:
                    model_list.append(
                        {
                            "module_name": mod_name.replace("_", " ").title(),
                            "model_name": dcfg.model_name or mod_name,
                            "backend": dcfg.backend,
                            "threshold": dcfg.conf_threshold,
                            "enabled": True,
                        }
                    )
        state.models = model_list

    def switch_camera_source(self, target: str) -> Tuple[bool, str]:
        """Dynamically switch camera input stream at runtime from Admin HUD."""
        cleaned = target.strip()
        if not cleaned:
            return False, "Target camera source cannot be empty"

        try:
            if cleaned.lower() == "synthetic":
                factory = make_synthetic_capture_factory(total_frames=1_000_000)
                actual_source: Any = 0
            else:
                resolved = normalize_droidcam_source(cleaned)
                factory = None
                actual_source = int(resolved) if str(resolved).isdigit() else resolved

            cam_id = self.config.cameras[0].camera_id if self.config.cameras else "CAM-FRONT"

            # Open and verify the new stream BEFORE releasing or swapping the active stream
            new_stream = VideoStreamManager(
                source=actual_source,
                camera_id=cam_id,
                capture_factory=factory,
            )

            if new_stream.open():
                with self._stream_lock:
                    old_stream = self._streams.get(cam_id)
                    self._streams[cam_id] = new_stream
                if old_stream is not None and old_stream is not new_stream:
                    try:
                        old_stream.release()
                    except Exception:
                        pass

                if self.admin_server is not None:
                    with self.admin_server.state._lock:
                        self.admin_server.state.camera_source = str(cleaned)
                        src_str = str(cleaned).lower()
                        if (
                            "http://" in src_str
                            or "https://" in src_str
                            or "rtsp://" in src_str
                            or ("." in src_str and not src_str.endswith(".mp4"))
                        ):
                            self.admin_server.state.connection_mode = "Wireless (Wi-Fi/HTTP Stream)"
                        elif "usb" in src_str or "127.0.0.1" in src_str:
                            self.admin_server.state.connection_mode = "USB Cable (DroidCam USB / Virtual Cam)"
                        elif src_str.isdigit():
                            self.admin_server.state.connection_mode = f"Local Webcam (Index {src_str})"
                        else:
                            self.admin_server.state.connection_mode = "Synthetic Road Camera"
                logger.info("Switched live camera '%s' to: %s", cam_id, cleaned)
                return True, f"Successfully connected to {cleaned}"

            with self._stream_lock:
                if cam_id not in self._streams or not self._streams[cam_id].is_open:
                    synth_stream = VideoStreamManager(
                        source=0,
                        camera_id=cam_id,
                        capture_factory=make_synthetic_capture_factory(total_frames=1_000_000),
                    )
                    synth_stream.open()
                    self._streams[cam_id] = synth_stream
            return False, f"Could not connect to camera source '{cleaned}'"
        except Exception as exc:
            logger.error("Camera switch exception: %s", exc)
            return False, str(exc)

    def _refresh_outbox_monitor_snapshot(self) -> None:
        """Query SQLiteOutbox on the owning thread and publish a thread-safe copy."""
        if self._monitor is None:
            return
        if self._owner_thread_id is not None and threading.get_ident() != self._owner_thread_id:
            return
        self._last_outbox_monitor_refresh_mono = time.monotonic()
        if self._outbox is None:
            self._monitor.update_outbox_snapshot(None, available=False)
            return
        try:
            self._monitor.update_outbox_snapshot(self._outbox.count_by_state(), available=True)
        except Exception as exc:
            logger.debug("Outbox monitor snapshot refresh failed: %s", exc)
            self._monitor.update_outbox_snapshot(None, available=False)

    def get_health_snapshot(self) -> Optional[Dict[str, Any]]:
        """Return a thread-safe health snapshot if monitoring is enabled, else None."""
        if self._monitor is None:
            return None
        outbox_counts: Optional[Dict[str, int]] = None
        outbox_ok = self._outbox is not None
        if self._outbox is not None and threading.get_ident() == self._owner_thread_id:
            try:
                outbox_counts = self._outbox.count_by_state()
                self._monitor.update_outbox_snapshot(outbox_counts, available=True)
            except Exception:
                outbox_ok = False
        sync_stats = asdict(self._sync_worker.stats) if self._sync_worker is not None else None
        sync_enabled = (
            self._sync_worker is not None
            or self._outbox_sync_worker is not None
            or self.config.sync.enabled
        )
        return self._monitor.snapshot(
            outbox_counts=outbox_counts,
            outbox_available=outbox_ok,
            sync_enabled=sync_enabled,
            sync_stats=sync_stats,
        )

    def _build_detector(
        self, module_name: str, mod_cfg: DetectorModuleConfig
    ) -> Optional[BaseDetector]:
        if not mod_cfg.enabled:
            return None
        if mod_cfg.detector_instance is not None:
            return mod_cfg.detector_instance

        if mod_cfg.backend == "demo":
            return HeuristicLiveDetector(
                module=module_name,
                model_name=mod_cfg.model_name or f"{module_name.replace('_', '-')}-demo",
                model_version=mod_cfg.model_version,
                config=mod_cfg.detector_config,
            )

        if mod_cfg.model_path is None:
            logger.warning(
                "Detector '%s' is enabled but no model_path was configured; skipping.",
                module_name,
            )
            return None

        resolved_device = resolve_torch_device(mod_cfg.device)
        det_cfg = mod_cfg.detector_config or DetectorConfig(
            conf_threshold=mod_cfg.conf_threshold,
            iou_threshold=mod_cfg.iou_threshold,
            imgsz=mod_cfg.imgsz,
            class_conf_thresholds=mod_cfg.class_conf_thresholds,
            device=resolved_device,
        )

        if mod_cfg.backend == "onnx":
            is_signboard = "signboard" in str(mod_cfg.model_path).lower()
            class_map_lookup = {
                "traffic_safety": TRAFFIC_SAFETY_CLASS_MAP,
                "road_defect": ROAD_DEFECT_CLASS_MAP,
                "infrastructure": (
                    INFRASTRUCTURE_SIGNBOARD_CLASS_MAP
                    if is_signboard
                    else INFRASTRUCTURE_CLASS_MAP
                ),
                "waterlogging": WATERLOGGING_CLASS_MAP,
                "zebra_crossing": ZEBRA_CROSSING_CLASS_MAP,
                "footpath": FOOTPATH_CLASS_MAP,
            }
            providers = (
                ("CUDAExecutionProvider", "CPUExecutionProvider")
                if resolved_device.startswith("cuda")
                else ("CPUExecutionProvider",)
            )
            return ONNXDetector(
                model_path=mod_cfg.model_path,
                model_name=mod_cfg.model_name or f"{module_name}-onnx",
                model_version=mod_cfg.model_version,
                config=det_cfg,
                onnx_config=mod_cfg.onnx_config
                or ONNXConfig(providers=providers, allow_provider_fallback=True),
                class_names=class_map_lookup.get(module_name),
            )

        if module_name == "traffic_safety":
            return TrafficSafetyDetector(
                model_path=mod_cfg.model_path,
                model_name=mod_cfg.model_name or "yolo11n",
                model_version=mod_cfg.model_version,
                config=det_cfg,
            )
        if module_name == "road_defect":
            return RoadDefectDetector(
                model_path=mod_cfg.model_path,
                model_name=mod_cfg.model_name or "rdd2022-yolov8s",
                model_version=mod_cfg.model_version,
                config=det_cfg,
                class_map=mod_cfg.class_map,
                road_roi_top_ratio=mod_cfg.road_roi_top_ratio,
            )
        if module_name == "infrastructure":
            if "signboard" in str(mod_cfg.model_path).lower():
                return InfrastructureSignboardDetector(
                    model_path=mod_cfg.model_path,
                    model_name=mod_cfg.model_name or "infrastructure-signboard-yolo",
                    model_version=mod_cfg.model_version,
                    config=det_cfg,
                )
            return InfrastructureDetector(
                model_path=mod_cfg.model_path,
                model_name=mod_cfg.model_name or "infrastructure-yolo",
                model_version=mod_cfg.model_version,
                config=det_cfg,
            )
        if module_name == "waterlogging":
            if mod_cfg.backend == "classifier":
                return WaterloggingClassifierDetector(
                    model_path=mod_cfg.model_path,
                    config=det_cfg,
                )
            return WaterloggingDetector(
                model_path=mod_cfg.model_path,
                config=det_cfg,
                road_roi_top_ratio=mod_cfg.road_roi_top_ratio,
            )
        if module_name == "zebra_crossing":
            return ZebraCrossingDetector(
                model_path=mod_cfg.model_path,
                model_name=mod_cfg.model_name or "zebra-crossing-yolo",
                model_version=mod_cfg.model_version,
                config=det_cfg,
            )
        if module_name == "footpath":
            return FootpathDetector(
                model_path=mod_cfg.model_path,
                model_name=mod_cfg.model_name or "footpath-yolo11s-seg",
                model_version=mod_cfg.model_version,
                config=det_cfg,
                class_map=mod_cfg.class_map or dict(FOOTPATH_CLASS_MAP),
            )
        return None

    def _init_gps(self) -> Optional[BaseGPSReader]:
        if self._injected_gps is not None:
            return self._injected_gps
        gps_cfg = self.config.gps
        if gps_cfg.reader_instance is not None:
            return gps_cfg.reader_instance
        if gps_cfg.mode == "none":
            return None
        try:
            if gps_cfg.mode == "mock_file" and gps_cfg.file_path is not None:
                return MockFileGPSReader(gps_cfg.file_path, loop=gps_cfg.loop)
            if gps_cfg.mode == "serial" and gps_cfg.serial_port is not None:
                return SerialGPSReader(port=gps_cfg.serial_port, baudrate=gps_cfg.baudrate)
            if gps_cfg.mode in ("simulated", "file", "static"):
                return GPSManager(
                    mode=gps_cfg.mode,
                    serial_port=gps_cfg.serial_port,
                    baudrate=gps_cfg.baudrate,
                    file_path=gps_cfg.file_path,
                    loop=gps_cfg.loop,
                    latitude=gps_cfg.latitude,
                    longitude=gps_cfg.longitude,
                    speed_kmh=gps_cfg.speed_kmh,
                    fallback_to_simulated=gps_cfg.fallback_to_simulated,
                )
        except Exception as exc:
            logger.warning("GPS initialization failed; continuing without GPS: %s", exc)
        return None

    def _init_alpr(self) -> None:
        if self._injected_alpr_pipeline is not None:
            self._frame_buffer = self._frame_buffer or FrameRingBuffer(
                self.config.alpr.buffer_config
            )
            self._trigger_controller = self._trigger_controller or IncidentTriggerController(
                frame_buffer=self._frame_buffer,
                config=self.config.alpr.buffer_config,
            )
            self._alpr_pipeline = self._injected_alpr_pipeline
            return

        if not self.config.alpr.enabled:
            return

        if (
            self.config.alpr.plate_detector is not None
            and self.config.alpr.plate_ocr is not None
        ):
            self._frame_buffer = self._frame_buffer or FrameRingBuffer(
                self.config.alpr.buffer_config
            )
            self._trigger_controller = self._trigger_controller or IncidentTriggerController(
                frame_buffer=self._frame_buffer,
                config=self.config.alpr.buffer_config,
            )
            self._alpr_pipeline = VigilantALPRPipeline(
                plate_detector=self.config.alpr.plate_detector,
                ocr_engine=self.config.alpr.plate_ocr,
                event_builder=self._event_builder,
            )
            return

        if self.config.alpr.plate_model_path is None:
            logger.warning("ALPR enabled without plate_model_path; disabling ALPR.")
            return

        try:
            plate_detector = YOLOPlateDetector(
                model_path=self.config.alpr.plate_model_path,
                conf_threshold=self.config.alpr.plate_conf_threshold,
            )
            plate_detector.load()
            ocr_engine = EasyOCRBackend(
                config=OCRConfig(min_ocr_confidence=self.config.alpr.ocr_min_confidence)
            )
            self._frame_buffer = self._frame_buffer or FrameRingBuffer(
                self.config.alpr.buffer_config
            )
            self._trigger_controller = self._trigger_controller or IncidentTriggerController(
                frame_buffer=self._frame_buffer,
                config=self.config.alpr.buffer_config,
            )
            self._alpr_pipeline = VigilantALPRPipeline(
                plate_detector=plate_detector,
                ocr_engine=ocr_engine,
                event_builder=self._event_builder,
            )
        except Exception as exc:
            logger.warning("Failed to initialize Vigilant ALPR; continuing without ALPR: %s", exc)
            self._alpr_pipeline = None

    def start(self) -> None:
        """
        Initialize outbox, GPS, detectors, camera streams, sync workers, monitoring,
        and optional Admin HUD. Isolates individual camera or detector startup failures.
        """
        if self._running:
            return

        try:
            self._owner_thread_id = threading.get_ident()
            log_startup_diagnostics(collect_startup_diagnostics(self.config))
            self._outbox = self._injected_outbox or SQLiteOutbox(
                db_path=self.config.outbox.db_path,
                max_retries=self.config.outbox.max_retries,
                base_backoff_seconds=self.config.outbox.base_backoff_seconds,
            )
            try:
                self._outbox.recover_in_flight()
            except Exception as exc:
                logger.warning("Failed to recover in_flight outbox events: %s", exc)

            self._gps_reader = self._init_gps()

            # Initialize and load detectors with failure isolation
            self._detectors = {}
            candidate_detectors: Dict[str, Optional[BaseDetector]] = {}
            if self._injected_detectors is not None:
                candidate_detectors = dict(self._injected_detectors)
            elif self.config.detectors:
                for dcfg in self.config.detectors:
                    if not dcfg.enabled or not dcfg.module:
                        continue
                    try:
                        candidate_detectors[dcfg.module] = self._build_detector(dcfg.module, dcfg)
                    except Exception as exc:
                        self.stats.detector_errors += 1
                        logger.error("Failed to build detector '%s': %s", dcfg.module, exc)
            else:
                candidate_detectors = {
                    "traffic_safety": self._build_detector(
                        "traffic_safety", self.config.traffic_safety
                    ),
                    "road_defect": self._build_detector(
                        "road_defect", self.config.road_defect
                    ),
                    "infrastructure": self._build_detector(
                        "infrastructure", self.config.infrastructure
                    ),
                    "waterlogging": self._build_detector(
                        "waterlogging", self.config.waterlogging
                    ),
                    "zebra_crossing": self._build_detector(
                        "zebra_crossing", self.config.zebra_crossing
                    ),
                    "footpath": self._build_detector(
                        "footpath", self.config.footpath
                    ),
                }

            for mod_name, detector in candidate_detectors.items():
                if detector is None:
                    continue
                try:
                    if not detector.is_loaded:
                        detector.load()
                    self._detectors[mod_name] = detector
                except Exception as exc:
                    self.stats.detector_errors += 1
                    logger.error(
                        "Failed to load detector '%s'; isolating and continuing: %s",
                        mod_name,
                        exc,
                    )

            # Initialize opt-in parallel inference runner
            if self.config.parallel_inference and self._detectors:
                try:
                    parallel_detectors = dict(self._detectors)
                    self._parallel_runner = ParallelEdgeRunner(
                        detectors=parallel_detectors,
                        queue_maxsize=self.config.parallel_queue_maxsize,
                        backpressure_policy=self.config.parallel_backpressure,
                        use_cuda_streams=True,
                    )
                    logger.info(
                        "Parallel inference enabled with %d models: %s",
                        len(parallel_detectors),
                        list(parallel_detectors.keys()),
                    )
                except Exception as exc:
                    logger.warning(
                        "Failed to initialize parallel inference; falling back to sequential: %s",
                        exc,
                    )
                    self._parallel_runner = None

            # Initialize and open camera streams with failure isolation
            self._streams = {}
            if self._injected_streams is not None:
                stream_candidates = dict(self._injected_streams)
            else:
                stream_candidates = {
                    cam.camera_id: VideoStreamManager(
                        source=cam.source,
                        camera_id=cam.camera_id,
                        frame_skip=cam.frame_skip,
                        capture_factory=cam.capture_factory,
                        reconnect=cam.reconnect,
                        max_reconnect_attempts=cam.max_reconnect_attempts,
                        reconnect_base_delay_seconds=cam.reconnect_base_delay_seconds,
                        reconnect_max_delay_seconds=cam.reconnect_max_delay_seconds,
                        use_video_timestamps=cam.use_video_timestamps,
                        pace_to_fps=cam.pace_to_fps,
                    )
                    for cam in self.config.cameras
                    if cam.enabled
                }

            for cam_id, stream in stream_candidates.items():
                try:
                    if stream.open():
                        self._streams[cam_id] = stream
                    else:
                        self.stats.camera_errors += 1
                        logger.warning("Camera '%s' unavailable on startup; skipping.", cam_id)
                except Exception as exc:
                    self.stats.camera_errors += 1
                    logger.warning("Error opening camera '%s': %s", cam_id, exc)

            self._init_alpr()

            if self._injected_sync_worker is not None:
                if isinstance(self._injected_sync_worker, OutboxSyncWorker):
                    self._outbox_sync_worker = self._injected_sync_worker
                else:
                    self._sync_worker = self._injected_sync_worker
                    self._sync_worker.start()
            elif self.config.sync.enabled:
                if (
                    self.config.sync.http_sender is not None
                    or self.config.sync.backend_base_url is not None
                ):
                    self._outbox_sync_worker = OutboxSyncWorker(
                        outbox=self._outbox,
                        backend_base_url=(
                            self.config.sync.backend_base_url or "http://localhost:8000/api/v1"
                        ),
                        api_key=self.config.sync.api_key or self.config.sync.auth_token,
                        batch_size=self.config.sync.batch_size,
                        use_batch_endpoint=self.config.sync.use_batch_endpoint,
                        http_sender=self.config.sync.http_sender,
                    )
                else:
                    effective_sync_cfg = _dc_replace(
                        self.config.sync,
                        max_retries=self.config.outbox.max_retries,
                        base_backoff_seconds=self.config.outbox.base_backoff_seconds,
                    )
                    self._sync_worker = SyncWorker(
                        config=effective_sync_cfg,
                        db_path=self.config.outbox.db_path,
                    )
                    self._sync_worker.start()

            if self._injected_monitor is not None:
                self._monitor = self._injected_monitor
            elif self.config.monitoring.enabled:
                self._monitor = EdgeHealthMonitor(config=self.config.monitoring)

            if self._monitor is not None:
                for cam_id, stream in self._streams.items():
                    self._monitor.register_camera(
                        camera_id=cam_id,
                        source=str(stream.source),
                        resolution=stream.resolution,
                        connected=stream.is_open,
                    )
                for cam_cfg in self.config.cameras:
                    if cam_cfg.enabled and cam_cfg.camera_id not in self._streams:
                        self._monitor.register_camera(
                            camera_id=cam_cfg.camera_id,
                            source=str(cam_cfg.source),
                            connected=False,
                        )
                if self.config.monitoring.enabled:
                    self._refresh_outbox_monitor_snapshot()
                    self._monitor.start_periodic_reporting(self.get_health_snapshot)
                    logger.info(
                        "Health monitoring enabled (interval=%.1fs)",
                        self.config.monitoring.report_interval_seconds,
                    )

            if self.admin_server is not None:
                self.admin_server.start()

            self._running = True
        except Exception:
            self.stop()
            raise
        logger.info(
            "EdgePipeline started (device=%s, cameras=%s, detectors=%s, alpr=%s)",
            self.config.device_id,
            list(self._streams.keys()),
            list(self._detectors.keys()),
            self._alpr_pipeline is not None,
        )

    def _read_gps_location(self) -> Optional[LocationInfo]:
        if self._gps_reader is None:
            return None
        try:
            reading: Optional[GPSReading] = self._gps_reader.read_location()
        except Exception as exc:
            logger.warning("GPS read failed; proceeding with location=None: %s", exc)
            return None

        if reading is None:
            return None

        loc = LocationInfo(
            latitude=round(reading.latitude, 6),
            longitude=round(reading.longitude, 6),
            accuracy_m=round(reading.accuracy_m, 2) if reading.accuracy_m is not None else None,
            speed_kmh=round(reading.speed_kmh, 2) if reading.speed_kmh is not None else None,
            heading_deg=round(reading.heading_deg, 2) if reading.heading_deg is not None else None,
        )
        self.stats.latest_gps = loc.to_dict()
        return loc

    def _enqueue_event(self, event: Dict[str, Any], is_alpr: bool = False) -> None:
        if self._outbox is None:
            return
        try:
            inserted = self._outbox.enqueue(event, validate=True)
            if inserted:
                self.stats.events_enqueued += 1
                if is_alpr:
                    self.stats.alpr_events_enqueued += 1
                    self.stats.alpr_events_generated += 1
                if self._monitor is not None:
                    self._monitor.record_event_enqueued()
                    self._refresh_outbox_monitor_snapshot()
        except Exception as exc:
            self.stats.outbox_errors += 1
            if self._monitor is not None:
                self._monitor.record_outbox_error()
            logger.error("Failed to enqueue event %s: %s", event.get("event_id"), exc)

    def _draw_annotations(
        self,
        frame: FrameData,
        tracked_detections: Sequence[Detection],
        location: Optional[LocationInfo],
    ) -> np.ndarray:
        """Render detection bounding boxes and GPS/Sync telemetry on a frame copy."""
        canvas = frame.image.copy()
        fh, fw = canvas.shape[:2]

        for det in tracked_detections:
            bb = det.bounding_box
            if bb.x2 <= 1.0001 and bb.y2 <= 1.0001:
                x1, y1 = int(bb.x1 * fw), int(bb.y1 * fh)
                x2, y2 = int(bb.x2 * fw), int(bb.y2 * fh)
            else:
                x1, y1, x2, y2 = int(bb.x1), int(bb.y1), int(bb.x2), int(bb.y2)

            # Each AI model has its own border color so the source is easy to identify.
            module_key = resolve_detection_module(det)
            style = get_model_style(module_key)
            frame_color = style["bgr"]
            pill_bg = style["pill_bgr"]
            box_thickness = 3 if module_key in (
                "road_defect",
                "traffic_safety",
                "infrastructure",
                "waterlogging",
                "zebra_crossing",
                "footpath",
            ) else 2
            cv2.rectangle(canvas, (x1, y1), (x2, y2), frame_color, box_thickness)
            label = f"{det.class_name} {det.confidence * 100:.1f}% ({det.confidence:.2f})"
            if det.track_id:
                label += f" [{det.track_id}]"
            font = cv2.FONT_HERSHEY_SIMPLEX
            font_scale = 0.56
            font_thickness = 2
            get_text_size = getattr(cv2, "getTextSize", None)
            if callable(get_text_size):
                (text_w, text_h), baseline = get_text_size(
                    label, font, font_scale, font_thickness
                )
            else:
                text_w, text_h, baseline = len(label) * 10, 16, 4
            pill_w = text_w + 12
            pill_h = text_h + baseline + 8
            pill_x1 = max(2, min(x1, max(2, fw - pill_w - 2)))
            pill_y2 = max(pill_h + 2, y1)
            pill_y1 = max(2, pill_y2 - pill_h)
            cv2.rectangle(
                canvas,
                (pill_x1, pill_y1),
                (min(fw - 2, pill_x1 + pill_w), min(fh - 2, pill_y2)),
                pill_bg,
                -1,
            )
            cv2.putText(
                canvas,
                label,
                (pill_x1 + 6, pill_y2 - baseline - 4),
                font,
                font_scale,
                (255, 255, 255),
                font_thickness,
            )

        gps_str = (
            f"GPS: {location.latitude:.5f}, {location.longitude:.5f} ({location.speed_kmh or 0.0:.1f} km/h)"
            if location
            else "GPS: No Fix"
        )
        hud_line1 = f"MargDarshak Edge AI | {self.config.bus_id} ({frame.camera_id}) | Frame #{frame.frame_number}"
        hud_line2 = f"{gps_str} | Events: {self.stats.events_enqueued} queued, {self.stats.events_synced} synced"
        cv2.rectangle(canvas, (0, 0), (fw, 52), (20, 20, 20), -1)
        cv2.putText(canvas, hud_line1, (10, 20), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 255), 1)
        cv2.putText(canvas, hud_line2, (10, 42), cv2.FONT_HERSHEY_SIMPLEX, 0.48, (100, 255, 180), 1)
        return canvas

    def _render_display_hud(self, canvas: np.ndarray, camera_id: str) -> bool:
        """Show annotated canvas in OpenCV preview window. Returns False if user pressed 'q'."""
        cv2.imshow(f"MargDarshak Edge AI - {camera_id}", canvas)
        key = cv2.waitKey(1) & 0xFF
        return key != ord("q")

    def _process_frame(
        self,
        frame: FrameData,
        location: Optional[LocationInfo],
        count_frame_stat: bool = False,
    ) -> List[Dict[str, Any]]:
        if self._frame_buffer is not None:
            self._frame_buffer.push(frame)

        frame_detections: List[Detection] = []

        if self._parallel_runner is not None:
            try:
                combined: CombinedFrameOutput = self._parallel_runner.process_frame(frame)
                frame_detections = []
                for mod_name, result in combined.results_by_model.items():
                    det_obj = self._detectors.get(mod_name)
                    model_name = det_obj.model_name if det_obj is not None else None
                    for det in result.detections:
                        frame_detections.append(
                            _tag_detection_source(det, mod_name, model_name)
                        )

                if self._monitor is not None:
                    for mod_name, result in combined.results_by_model.items():
                        det_obj = self._detectors.get(mod_name)
                        det_device = det_obj.config.device if det_obj is not None else "unknown"
                        self._monitor.record_detector_inference(
                            mod_name,
                            result.inference_ms,
                            success=(result.error is None),
                            device=det_device,
                        )

                if combined.dropped_models:
                    self.stats.parallel_dropped_frames += len(combined.dropped_models)
                for result in combined.results_by_model.values():
                    if result.error and not result.error.startswith("dropped_"):
                        self.stats.parallel_worker_failures += 1
                        self.stats.detector_errors += 1
            except Exception as exc:
                self.stats.detector_errors += 1
                logger.error(
                    "Parallel inference error on camera '%s' frame %d: %s",
                    frame.camera_id,
                    frame.frame_number,
                    exc,
                )
        else:
            target_modules = list(self._frame_router.get_target_modules(frame.camera_id))
            if (
                "waterlogging" in self._detectors
                and "waterlogging" not in target_modules
                and ("road_defect" in target_modules or self.config.waterlogging.enabled)
            ):
                target_modules.append("waterlogging")
            # When running single-camera live stream with explicit detector modules, run all enabled detectors
            if self.config.detectors and len(self._streams) <= 1:
                for mod_key in self._detectors:
                    if mod_key not in target_modules:
                        target_modules.append(mod_key)

            for mod_name in target_modules:
                detector = self._detectors.get(mod_name)
                if detector is None or not detector.is_loaded:
                    continue
                try:
                    if self._monitor is not None:
                        t_inf0 = time.perf_counter()
                        dets = detector.predict(frame)
                        self._monitor.record_detector_inference(
                            mod_name,
                            (time.perf_counter() - t_inf0) * 1000.0,
                            success=True,
                            device=detector.config.device,
                        )
                    else:
                        dets = detector.predict(frame)
                    frame_detections.extend(
                        _tag_detection_source(det, mod_name, detector.model_name)
                        for det in dets
                    )
                except Exception as exc:
                    self.stats.detector_errors += 1
                    if self._monitor is not None:
                        self._monitor.record_detector_inference(
                            mod_name,
                            0.0,
                            success=False,
                            device=detector.config.device,
                        )
                    logger.error(
                        "Detector '%s' error on camera '%s' frame %d: %s",
                        mod_name,
                        frame.camera_id,
                        frame.frame_number,
                        exc,
                    )

        tracked_detections = self._tracker.update(frame.camera_id, frame_detections)
        self._latest_detections[frame.camera_id] = list(tracked_detections)

        min_count_conf = self.config.min_count_confidence
        counted_detections = (
            [d for d in tracked_detections if d.confidence > min_count_conf]
            if min_count_conf > 0.0
            else list(tracked_detections)
        )
        self.stats.detections_count += len(counted_detections)

        if self._monitor is not None and counted_detections:
            self._monitor.record_detections([d.class_name for d in counted_detections])

        try:
            if isinstance(self._rule_engine, EventRuleEngine):
                emitted_events = self._rule_engine.evaluate(
                    counted_detections,
                    location=location,
                    frame_width=float(frame.width),
                    frame_height=float(frame.height),
                    camera_id=frame.camera_id,
                    frame_time=frame.timestamp,
                )
            else:
                emitted_events = self._rule_engine.evaluate(
                    counted_detections,
                    location=location,
                    frame_width=float(frame.width),
                    frame_height=float(frame.height),
                )
        except Exception:
            if self._monitor is not None:
                self._monitor.record_event_generation_failure()
            raise

        self.stats.events_generated += len(emitted_events)
        if self._monitor is not None and emitted_events:
            self._monitor.record_events_generated(len(emitted_events))

        for event in emitted_events:
            self._enqueue_event(event, is_alpr=False)
            if (
                self._trigger_controller is not None
                and event.get("event_type") == "incident.candidate"
            ):
                self._trigger_controller.handle_trigger(event)

        alpr_events: List[Dict[str, Any]] = []
        if (
            self._alpr_pipeline is not None
            and self._trigger_controller is not None
            and self._trigger_controller.pending_crop_count > 0
        ):
            try:
                alpr_results = self._alpr_pipeline.process_pending_triggers(
                    self._trigger_controller, location=location
                )
                for res in alpr_results:
                    if res.event is not None:
                        self.stats.events_generated += 1
                        self._enqueue_event(res.event, is_alpr=True)
                        alpr_events.append(res.event)
            except Exception as exc:
                self.stats.detector_errors += 1
                logger.error("On-demand ALPR processing error: %s", exc)

        all_events = emitted_events + alpr_events
        if count_frame_stat:
            self.stats.frames_processed += 1

        # Frame-paced OutboxSyncWorker sync & heartbeat (used when backend_base_url/http_sender configured)
        if self._outbox_sync_worker is not None:
            sync_n = max(1, self.config.sync.sync_every_n_frames)
            hb_n = max(1, self.config.sync.heartbeat_every_n_frames)
            processed_so_far = max(1, self.stats.frames_processed)
            need_sync = bool(all_events) or (processed_so_far % sync_n == 0)
            need_hb = (processed_so_far % hb_n == 0)

            if self.admin_server is not None and self.config.sync.http_sender is None:
                # Non-blocking background sync when Admin HUD is active so live video never lags
                if (need_sync or need_hb) and not self._bg_sync_in_progress:
                    self._bg_sync_in_progress = True
                    loc_dict = location.to_dict() if location else None

                    def _bg_sync_task(do_sync: bool, do_hb: bool, loc_payload: Optional[Dict[str, Any]]) -> None:
                        try:
                            if do_sync and self._outbox_sync_worker is not None:
                                sync_res = self._outbox_sync_worker.sync_once()
                                self.stats.events_synced += sync_res.acknowledged
                                self.stats.events_retried += sync_res.retried
                                self.stats.events_dead_lettered += sync_res.dead_lettered
                            if do_hb and self._outbox_sync_worker is not None:
                                hb_resp = self._outbox_sync_worker.send_heartbeat(
                                    device_id=self.config.device_id,
                                    bus_id=self.config.bus_id,
                                    location=loc_payload,
                                )
                                if hb_resp is not None:
                                    self.stats.heartbeats_sent += 1
                        except Exception as exc:
                            logger.debug("Background sync/heartbeat error: %s", exc)
                        finally:
                            self._bg_sync_in_progress = False

                    threading.Thread(
                        target=_bg_sync_task,
                        args=(need_sync, need_hb, loc_dict),
                        daemon=True,
                    ).start()
            else:
                if need_sync:
                    sync_res = self._outbox_sync_worker.sync_once()
                    self.stats.events_synced += sync_res.acknowledged
                    self.stats.events_retried += sync_res.retried
                    self.stats.events_dead_lettered += sync_res.dead_lettered

                if need_hb:
                    hb_resp = self._outbox_sync_worker.send_heartbeat(
                        device_id=self.config.device_id,
                        bus_id=self.config.bus_id,
                        location=location.to_dict() if location else None,
                    )
                    if hb_resp is not None:
                        self.stats.heartbeats_sent += 1

        if self.admin_server is not None or self.config.display:
            canvas = self._draw_annotations(frame, tracked_detections, location)
            if self.admin_server is not None:
                now = time.time()
                dt = max(0.0001, now - self._last_frame_time)
                self._last_frame_time = now
                self._fps_window.append(1.0 / dt)
                if len(self._fps_window) > 10:
                    self._fps_window.pop(0)
                avg_fps = sum(self._fps_window) / len(self._fps_window)

                self.admin_server.update_frame(canvas, frame.camera_id, tracked_detections, location)
                if all_events:
                    self.admin_server.record_events(all_events)
                self.admin_server.update_telemetry(
                    frames_processed=self.stats.frames_processed,
                    detections_count=self.stats.detections_count,
                    events_enqueued=self.stats.events_enqueued,
                    events_synced=self.stats.events_synced,
                    heartbeats_sent=self.stats.heartbeats_sent,
                    fps=avg_fps,
                    detector_errors=self.stats.detector_errors,
                )
            if self.config.display:
                self._render_display_hud(canvas, frame.camera_id)

        return all_events

    def process_frame(self, frame: FrameData) -> List[Dict[str, Any]]:
        """Process a single `FrameData` synchronously (auto-starts pipeline if needed)."""
        if not self._running:
            self.start()
        location = self._read_gps_location()
        return self._process_frame(frame, location=location, count_frame_stat=True)

    def step(self, per_cam_counts: Optional[Dict[str, int]] = None) -> int:
        """
        Execute one processing cycle across all active camera streams.

        Returns:
            Number of frames processed in this cycle.
        """
        with self._step_lock:
            if not self._running:
                return 0

            location = self._read_gps_location()
            processed_in_cycle = 0
            max_per_cam = self.config.max_frames_per_camera

            with self._stream_lock:
                stream_items = list(self._streams.items())

            for cam_id, stream in stream_items:
                if (
                    max_per_cam is not None
                    and per_cam_counts is not None
                    and per_cam_counts.get(cam_id, 0) >= max_per_cam
                ):
                    continue

                if not stream.is_open:
                    continue
                try:
                    frame = stream.read_frame()
                except Exception as exc:
                    self.stats.camera_errors += 1
                    logger.warning("Stream read failed on '%s': %s", cam_id, exc)
                    if self._monitor is not None:
                        self._monitor.record_camera_failure(
                            cam_id,
                            connected=False,
                            reconnect_attempts=getattr(stream, "reconnect_attempts", None),
                        )
                    stream.release()
                    continue

                if frame is None:
                    if self._monitor is not None:
                        self._monitor.record_camera_failure(
                            cam_id,
                            connected=False,
                            reconnect_attempts=getattr(stream, "reconnect_attempts", None),
                        )
                    stream.release()
                    continue

                if self._monitor is not None:
                    self._monitor.record_camera_frame(
                        camera_id=cam_id,
                        frame_timestamp=frame.iso_timestamp,
                        frame_skip=stream.frame_skip,
                        resolution=stream.resolution,
                        reconnect_attempts=getattr(stream, "reconnect_attempts", None),
                    )

                self.stats.frames_processed += 1
                if per_cam_counts is not None:
                    per_cam_counts[cam_id] = per_cam_counts.get(cam_id, 0) + 1
                self._process_frame(frame, location=location, count_frame_stat=False)
                processed_in_cycle += 1

            self.stats.cycles += 1
            if self._monitor is not None:
                refresh_interval = (
                    self._monitor.config.outbox_refresh_interval_seconds
                    if hasattr(self._monitor, "config")
                    else 5.0
                )
                if (time.monotonic() - self._last_outbox_monitor_refresh_mono) >= refresh_interval:
                    self._refresh_outbox_monitor_snapshot()
            return processed_in_cycle

    def run(self, max_cycles: Optional[int] = None) -> PipelineStats:
        """
        Run the Edge AI pipeline loop until streams finish or `max_cycles` /
        `max_frames_per_camera` is reached. Always performs clean shutdown on exit.
        """
        limit = max_cycles if max_cycles is not None else self.config.max_cycles
        self.start()
        try:
            if self._outbox_sync_worker is not None:
                init_loc = self._read_gps_location()
                hb = self._outbox_sync_worker.send_heartbeat(
                    device_id=self.config.device_id,
                    bus_id=self.config.bus_id,
                    location=init_loc.to_dict() if init_loc else None,
                )
                if hb is not None:
                    self.stats.heartbeats_sent += 1

            per_cam_counts: Dict[str, int] = {cid: 0 for cid in self._streams.keys()}
            keep_admin_alive = (
                self.admin_server is not None
                and limit is None
                and self.config.max_frames_per_camera is None
            )
            while self._running:
                if limit is not None and self.stats.cycles >= limit:
                    break
                processed = self.step(per_cam_counts=per_cam_counts)
                if processed == 0:
                    if keep_admin_alive:
                        time.sleep(0.05)
                        continue
                    break
        finally:
            self.stop()
        return self.stats

    def stop(self) -> None:
        """
        Gracefully shut down Admin HUD, sync workers, parallel runner, streams,
        detectors, GPS, buffers, and SQLite outbox.
        """
        was_running = self._running
        self._running = False
        with self._step_lock, self._stream_lock:

            if self.admin_server is not None:
                try:
                    self.admin_server.stop()
                except Exception as exc:
                    logger.debug("Error stopping Admin server: %s", exc)

            if self._outbox_sync_worker is not None and self._outbox is not None:
                try:
                    res = self._outbox_sync_worker.sync_once()
                    self.stats.events_synced += res.acknowledged
                    self.stats.events_retried += res.retried
                    self.stats.events_dead_lettered += res.dead_lettered
                except Exception as exc:
                    logger.debug("Final OutboxSyncWorker drain skipped: %s", exc)
                self._outbox_sync_worker = None

            if self._monitor is not None:
                try:
                    self._monitor.stop_periodic_reporting()
                except Exception as exc:
                    logger.debug("Error stopping health monitor: %s", exc)

            if self._sync_worker is not None:
                try:
                    self._sync_worker.stop()
                except Exception as exc:
                    logger.debug("Error stopping SyncWorker: %s", exc)
                self._sync_worker = None

            if self._parallel_runner is not None:
                try:
                    self._parallel_runner.stop()
                except Exception as exc:
                    logger.debug("Error stopping ParallelEdgeRunner: %s", exc)
                self._parallel_runner = None

            if self.config.display:
                try:
                    cv2.destroyAllWindows()
                except Exception:
                    pass

            for stream in list(self._streams.values()):
                try:
                    stream.release()
                except Exception as exc:
                    logger.debug("Error releasing stream: %s", exc)
            self._streams.clear()

            for detector in list(self._detectors.values()):
                try:
                    detector.unload()
                except Exception as exc:
                    logger.debug("Error unloading detector: %s", exc)
            self._detectors.clear()
            self._latest_detections.clear()

            if self._gps_reader is not None:
                try:
                    self._gps_reader.close()
                except Exception as exc:
                    logger.debug("Error closing GPS reader: %s", exc)
                self._gps_reader = None

            if self._frame_buffer is not None:
                self._frame_buffer.clear()

            if self._trigger_controller is not None:
                self._trigger_controller.clear_crops()

            if self._outbox is not None:
                try:
                    self._outbox.close()
                except Exception as exc:
                    logger.debug("Error closing outbox: %s", exc)
                self._outbox = None

            if was_running:
                logger.info(
                    "EdgePipeline stopped (cycles=%d, frames=%d, events=%d)",
                    self.stats.cycles,
                    self.stats.frames_processed,
                    self.stats.events_enqueued,
                )

    def __enter__(self) -> EdgePipeline:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop()


def build_arg_parser() -> argparse.ArgumentParser:
    """Create unified CLI argument parser for running the Edge AI pipeline."""
    parser = argparse.ArgumentParser(
        prog="margdarshak-edge-ai",
        description=(
            "MargDarshak Edge AI Pipeline Orchestrator. "
            "Supports local videos, USB/DroidCam/Iriun cameras, RTSP streams, synthetic demo mode, "
            "parallel multi-model inference, GPS sensor fusion, SQLite outbox sync, and Admin HUD."
        ),
    )
    parser.add_argument("--device-id", default="BUS-001-EDGE-01", help="Edge device ID")
    parser.add_argument("--bus-id", default="BUS-001", help="Bus identifier")

    source_group = parser.add_mutually_exclusive_group(required=True)
    source_group.add_argument("--video", default=None, help="Path to local video file")
    source_group.add_argument(
        "--camera",
        type=int,
        default=None,
        help="Live camera device index (e.g. 0)",
    )
    source_group.add_argument(
        "--camera-source",
        default=None,
        help=(
            "Camera source: index ('0', '1'), HTTP/RTSP stream URL, video file path, or 'synthetic'."
        ),
    )
    source_group.add_argument(
        "--droidcam",
        default=None,
        help=(
            "Connect to Android DroidCam: 'usb', phone IP ('192.168.1.5'), or virtual webcam index ('0')."
        ),
    )
    source_group.add_argument(
        "--list-cameras",
        action="store_true",
        help="Probe and list available local USB/phone/webcam indices (0..4) and exit.",
    )

    parser.add_argument("--camera-id", default="CAM-FRONT", help="Camera ID")
    parser.add_argument("--frame-skip", type=int, default=0, help="Frames to skip per read")
    parser.add_argument(
        "--traffic-model",
        default=None,
        help="Path to traffic & safety model weights (.pt or .onnx)",
    )
    parser.add_argument(
        "--road-model",
        default=None,
        help="Path to road-damage model weights (.pt or .onnx)",
    )
    parser.add_argument(
        "--pothole-model",
        default=None,
        help=(
            "Path to single-class pothole model weights (.pt or .onnx), "
            "e.g. projects/pothole-computer-vision/best.pt"
        ),
    )
    parser.add_argument(
        "--infra-model",
        default=None,
        help="Optional path to infrastructure model weights (.pt or .onnx)",
    )
    parser.add_argument(
        "--zebra-model",
        default=None,
        help="Path to zebra crossing detection weights (.pt or .onnx), e.g. annotation-studio/models/zebra_crossing/best.pt",
    )
    parser.add_argument(
        "--footpath-model",
        default=None,
        help="Path to footpath segmentation weights (.pt or .onnx), e.g. edge-ai/models/pretrained/footpath-yolo11s-seg-v1.0.pt",
    )
    parser.add_argument(
        "--waterlogging-model",
        default=None,
        help="Path to dedicated waterlogging model weights (.pt or .onnx)",
    )
    parser.add_argument(
        "--waterlogging-backend",
        choices=("auto", "yolo", "onnx", "classifier"),
        default="auto",
        help="Waterlogging backend ('auto' detects classifier checkpoints or falls back to --backend)",
    )
    parser.add_argument(
        "--waterlogging-threshold",
        type=float,
        default=None,
        help="Optional waterlogging confidence threshold override in [0.0, 1.0]",
    )
    parser.add_argument(
        "--demo-detections",
        action="store_true",
        default=False,
        help="Use lightweight live OpenCV heuristic detector (auto-enabled in --camera-source/--droidcam when weights omitted).",
    )
    parser.add_argument(
        "--parallel",
        action="store_true",
        default=False,
        help="Enable parallel multi-model inference (opt-in; default: sequential)",
    )
    parser.add_argument(
        "--backend",
        choices=("auto", "yolo", "onnx"),
        default="auto",
        help="Detector backend ('auto' infers 'onnx' for .onnx weights, else 'yolo')",
    )
    parser.add_argument(
        "--device",
        default="auto",
        help="Inference device ('auto', 'cpu', 'cuda', 'cuda:0')",
    )
    parser.add_argument(
        "--conf-threshold",
        type=float,
        default=None,
        help="Optional confidence threshold override in [0.0, 1.0] for enabled CLI detectors",
    )
    parser.add_argument(
        "--gps-mode",
        choices=("none", "mock_file", "file", "serial", "simulated", "static"),
        default=None,
        help="GPS input mode (defaults to 'none' for --video/--camera, 'simulated' for --camera-source/--droidcam).",
    )
    parser.add_argument("--gps-port", default="COM3", help="Serial COM port for NMEA GPS")
    parser.add_argument("--gps-baud", type=int, default=9600, help="Serial GPS baudrate")
    parser.add_argument("--gps-file", default=None, help="Path to mock NMEA GPS file")
    parser.add_argument("--outbox-db", default="./edge_storage.db", help="SQLite outbox path")
    parser.add_argument(
        "--sync-enabled",
        action="store_true",
        default=False,
        help="Enable background REST batch sync worker (disabled by default for --video/--camera)",
    )
    parser.add_argument(
        "--no-sync",
        action="store_true",
        default=False,
        help="Disable automatic sync to Central Backend (offline queue only)",
    )
    parser.add_argument(
        "--sync-url",
        default="http://localhost:8000/api/v1/events/batch",
        help="Backend batch ingestion endpoint URL",
    )
    parser.add_argument(
        "--backend-url",
        default=None,
        help="Central Backend API v1 base URL (e.g. http://localhost:8000/api/v1)",
    )
    parser.add_argument(
        "--sync-token",
        default=None,
        help="Optional Bearer token for backend batch ingestion",
    )
    parser.add_argument(
        "--sync-interval",
        type=float,
        default=5.0,
        help="Sync worker polling interval in seconds (> 0)",
    )
    parser.add_argument(
        "--sync-batch-size",
        type=int,
        default=50,
        help="Max events per sync batch upload (>= 1)",
    )
    parser.add_argument(
        "--health-interval",
        type=float,
        default=None,
        help="Optional periodic health summary interval in seconds (> 0; disabled by default)",
    )
    parser.add_argument("--max-cycles", type=int, default=None, help="Max loop cycles (>= 1)")
    parser.add_argument(
        "--max-frames",
        type=int,
        default=None,
        help="Optional maximum frames per camera before exiting",
    )
    parser.add_argument(
        "--display",
        action="store_true",
        default=False,
        help="Open live OpenCV preview window with detection bounding boxes and HUD",
    )
    parser.add_argument(
        "--admin",
        action="store_true",
        default=False,
        help="Enable lightweight HTTP diagnostic admin HUD",
    )
    parser.add_argument(
        "--no-admin",
        dest="admin",
        action="store_false",
        help="Disable the HTTP diagnostic admin HUD",
    )
    parser.add_argument(
        "--admin-port",
        type=int,
        default=8088,
        help="Port for Edge AI Admin Panel (default: 8088)",
    )
    parser.add_argument(
        "--admin-host",
        default="0.0.0.0",
        help="Host interface for Edge AI Admin Panel (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--log-level",
        type=str.upper,
        choices=("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"),
        default="INFO",
        help="Logging level",
    )
    return parser


def _resolve_cli_backend(model_path: Optional[str], requested_backend: str) -> Literal["yolo", "onnx"]:
    if requested_backend in ("yolo", "onnx"):
        return requested_backend  # type: ignore[return-value]
    if model_path is not None and str(model_path).strip().lower().endswith(".onnx"):
        return "onnx"
    return "yolo"


def build_pipeline_config_from_args(args: argparse.Namespace) -> PipelineConfig:
    """Validate parsed CLI arguments and build a `PipelineConfig`."""
    if args.video is not None and not str(args.video).strip():
        raise ValueError("--video cannot be empty")
    if args.camera is not None and args.camera < 0:
        raise ValueError(f"--camera must be >= 0, got {args.camera}")
    if args.frame_skip < 0:
        raise ValueError(f"--frame-skip must be >= 0, got {args.frame_skip}")
    if args.max_cycles is not None and args.max_cycles < 1:
        raise ValueError(f"--max-cycles must be >= 1, got {args.max_cycles}")
    if getattr(args, "max_frames", None) is not None and args.max_frames < 1:
        raise ValueError(f"--max-frames must be >= 1, got {args.max_frames}")
    if args.conf_threshold is not None and not (0.0 <= args.conf_threshold <= 1.0):
        raise ValueError(
            f"--conf-threshold must be between 0.0 and 1.0, got {args.conf_threshold}"
        )

    is_live_cli = getattr(args, "camera_source", None) is not None or getattr(args, "droidcam", None) is not None

    source: Optional[VideoSource] = None
    capture_factory: Optional[Callable[[Any], Any]] = None
    if args.video is not None:
        source = args.video
    elif args.camera is not None:
        source = args.camera
    elif getattr(args, "droidcam", None) is not None:
        source = normalize_droidcam_source(str(args.droidcam))
    elif getattr(args, "camera_source", None) is not None:
        raw_src = str(args.camera_source).strip()
        if not raw_src:
            raise ValueError("--camera-source cannot be empty")
        if raw_src.lower() == "synthetic":
            source = 0
            total = getattr(args, "max_frames", None) or (1_000_000 if getattr(args, "admin", False) else 30)
            capture_factory = make_synthetic_capture_factory(total_frames=total)
        elif raw_src.isdigit():
            source = int(raw_src)
        else:
            source = raw_src

    cameras: Tuple[CameraConfig, ...] = (
        (
            CameraConfig(
                camera_id=args.camera_id,
                source=source,
                frame_skip=args.frame_skip,
                capture_factory=capture_factory,
            ),
        )
        if source is not None
        else ()
    )

    gps_mode = getattr(args, "gps_mode", None)
    if gps_mode is not None:
        gps_cfg = GPSConfig(
            mode=gps_mode,
            serial_port=getattr(args, "gps_port", "COM3"),
            baudrate=int(getattr(args, "gps_baud", 9600)),
            file_path=args.gps_file or str(_EDGE_AI_ROOT / "gps" / "sample_route.nmea"),
            loop=True,
        )
    elif args.gps_file:
        gps_cfg = GPSConfig(mode="mock_file", file_path=args.gps_file, loop=True)
    elif is_live_cli:
        gps_cfg = GPSConfig(mode="simulated")
    else:
        gps_cfg = GPSConfig(mode="none")

    ts_conf = args.conf_threshold if args.conf_threshold is not None else 0.65
    rd_conf = args.conf_threshold if args.conf_threshold is not None else 0.25
    backend_req = getattr(args, "backend", "auto")
    demo_mode = bool(getattr(args, "demo_detections", False))
    pothole_model = getattr(args, "pothole_model", None)
    if args.road_model is not None and pothole_model is not None:
        raise ValueError("Specify either --road-model or --pothole-model, not both")

    detectors_list: Tuple[DetectorModuleConfig, ...] = ()
    if demo_mode or (
        is_live_cli
        and args.traffic_model is None
        and args.road_model is None
        and pothole_model is None
        and getattr(args, "infra_model", None) is None
        and getattr(args, "waterlogging_model", None) is None
        and getattr(args, "zebra_model", None) is None
        and getattr(args, "footpath_model", None) is None
    ):
        detectors_list = (
            DetectorModuleConfig(
                module="road_defect",
                backend="demo",
                model_name="rdd2022-yolov8s-live",
                conf_threshold=0.25,
            ),
            DetectorModuleConfig(
                module="traffic_safety",
                backend="demo",
                model_name="yolo11n-traffic-live",
                conf_threshold=0.25,
            ),
            DetectorModuleConfig(
                module="infrastructure",
                backend="demo",
                model_name="infrastructure-yolo-live",
                conf_threshold=0.25,
            ),
            DetectorModuleConfig(
                module="waterlogging",
                backend="demo",
                model_name="waterlogging-yolov8n-live",
                conf_threshold=0.25,
            ),
        )

    traffic_cfg = DetectorModuleConfig(
        enabled=args.traffic_model is not None,
        model_path=args.traffic_model,
        backend=_resolve_cli_backend(args.traffic_model, backend_req),
        conf_threshold=ts_conf,
        device=args.device,
    )
    road_model_path = pothole_model if pothole_model is not None else args.road_model
    pothole_overrides: Dict[str, Any] = {}
    if pothole_model is not None:
        pothole_overrides = {
            "model_name": "pothole-yolo",
            "imgsz": 960,
            "class_map": {0: "pothole"},
            "conf_threshold": args.conf_threshold if args.conf_threshold is not None else 0.45,
        }
    road_cfg = DetectorModuleConfig(
        enabled=road_model_path is not None,
        model_path=road_model_path,
        backend=_resolve_cli_backend(road_model_path, backend_req),
        conf_threshold=pothole_overrides.pop("conf_threshold", rd_conf),
        device=args.device,
        **pothole_overrides,
    )
    infra_model = getattr(args, "infra_model", None)
    infra_is_signboard = infra_model is not None and "signboard" in str(infra_model).lower()
    infra_cfg = DetectorModuleConfig(
        enabled=infra_model is not None,
        model_path=infra_model,
        backend=_resolve_cli_backend(infra_model, backend_req),
        conf_threshold=args.conf_threshold if args.conf_threshold is not None else 0.20,
        imgsz=800 if infra_is_signboard else 640,
        device=args.device,
    )
    wl_model = getattr(args, "waterlogging_model", None)
    wl_backend_req = getattr(args, "waterlogging_backend", "auto")
    if wl_backend_req == "classifier":
        wl_backend: Literal["yolo", "onnx", "classifier", "demo"] = "classifier"
    elif wl_backend_req in ("yolo", "onnx"):
        wl_backend = wl_backend_req
    elif wl_model is not None and "cls" in Path(wl_model).name.lower():
        wl_backend = "classifier"
    else:
        wl_backend = _resolve_cli_backend(wl_model, backend_req)
    wl_threshold_arg = getattr(args, "waterlogging_threshold", None)
    if wl_threshold_arg is not None:
        if not (0.0 <= wl_threshold_arg <= 1.0):
            raise ValueError(
                f"--waterlogging-threshold must be between 0.0 and 1.0, got {wl_threshold_arg}"
            )
        wl_conf = float(wl_threshold_arg)
    else:
        wl_conf = (
            args.conf_threshold
            if args.conf_threshold is not None
            else (0.40 if wl_backend == "classifier" else 0.45)
        )
    wl_imgsz = 224 if wl_backend == "classifier" else 960
    waterlogging_cfg = DetectorModuleConfig(
        enabled=wl_model is not None,
        model_path=wl_model,
        backend=wl_backend,
        conf_threshold=wl_conf,
        imgsz=wl_imgsz,
        device=args.device,
    )

    zebra_model = getattr(args, "zebra_model", None)
    zebra_cfg = DetectorModuleConfig(
        enabled=zebra_model is not None,
        model_path=zebra_model,
        model_name="zebra-crossing-yolo",
        backend=_resolve_cli_backend(zebra_model, backend_req),
        conf_threshold=args.conf_threshold if args.conf_threshold is not None else 0.35,
        device=args.device,
    )
    footpath_model = getattr(args, "footpath_model", None)
    footpath_cfg = DetectorModuleConfig(
        enabled=footpath_model is not None,
        model_path=footpath_model,
        model_name="footpath-yolo11s-seg",
        backend=_resolve_cli_backend(footpath_model, backend_req),
        conf_threshold=args.conf_threshold if args.conf_threshold is not None else 0.35,
        device=args.device,
    )

    sync_token_cli = getattr(args, "sync_token", None)
    sync_token = sync_token_cli if sync_token_cli is not None else os.environ.get("MARGDARSHAK_SYNC_TOKEN")
    outbox_cfg = OutboxConfig(db_path=args.outbox_db)

    no_sync = bool(getattr(args, "no_sync", False))
    backend_url = getattr(args, "backend_url", None)
    sync_enabled = (not no_sync) and (bool(getattr(args, "sync_enabled", False)) or (is_live_cli and backend_url is not None) or is_live_cli)
    if not is_live_cli and not getattr(args, "sync_enabled", False) and backend_url is None:
        sync_enabled = False

    sync_cfg = SyncConfig(
        enabled=sync_enabled,
        endpoint_url=getattr(args, "sync_url", "http://127.0.0.1:8000/api/v1/events/batch"),
        backend_base_url=backend_url or ("http://127.0.0.1:8000/api/v1" if is_live_cli else None),
        auth_token=sync_token,
        device_id=args.device_id,
        poll_interval_seconds=float(getattr(args, "sync_interval", 5.0)),
        batch_size=int(getattr(args, "sync_batch_size", 50)),
        max_retries=outbox_cfg.max_retries,
        base_backoff_seconds=outbox_cfg.base_backoff_seconds,
        use_batch_endpoint=True,
    )

    health_interval = getattr(args, "health_interval", None)
    monitoring_cfg = (
        MonitoringConfig(enabled=True, report_interval_seconds=float(health_interval))
        if health_interval is not None
        else MonitoringConfig(enabled=False)
    )

    admin_cfg = AdminConfig(
        enabled=bool(getattr(args, "admin", False)),
        host=str(getattr(args, "admin_host", "0.0.0.0")),
        port=int(getattr(args, "admin_port", 8088)),
    )

    return PipelineConfig(
        device_id=args.device_id,
        bus_id=args.bus_id,
        cameras=cameras,
        traffic_safety=traffic_cfg,
        road_defect=road_cfg,
        infrastructure=infra_cfg,
        waterlogging=waterlogging_cfg,
        zebra_crossing=zebra_cfg,
        footpath=footpath_cfg,
        detectors=detectors_list,
        gps=gps_cfg,
        outbox=outbox_cfg,
        sync=sync_cfg,
        min_count_confidence=(
            0.0 if args.conf_threshold is not None else 0.65
        ),
        tracker_config=(
            TrackerConfig(
                track_high_thresh=0.25,
                track_low_thresh=0.10,
                new_track_thresh=0.20,
            )
            if any(x is not None for x in (pothole_model, infra_model, zebra_model, footpath_model))
            else None
        ),
        monitoring=monitoring_cfg,
        admin=admin_cfg,
        max_cycles=args.max_cycles,
        max_frames_per_camera=getattr(args, "max_frames", None),
        display=bool(getattr(args, "display", False)),
        parallel_inference=bool(getattr(args, "parallel", False)),
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point for MargDarshak Edge AI service."""
    parser = build_arg_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    logging.basicConfig(
        level=getattr(logging, str(args.log_level).upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    if getattr(args, "list_cameras", False):
        cameras = discover_available_cameras()
        print("=== MargDarshak Camera Discovery (USB / DroidCam / Iriun / Webcam) ===")
        if not cameras:
            print("No OpenCV cameras detected on indices 0..4.")
        for cam in cameras:
            print(
                f"  - Camera Index {cam['index']}: readable={cam['readable']} "
                f"({cam['width']}x{cam['height']})"
            )
        return 0

    try:
        config = build_pipeline_config_from_args(args)
    except ValueError as exc:
        parser.error(str(exc))

    if args.video is not None and not Path(args.video).is_file():
        parser.error(f"Video file not found: {args.video}")

    required_modules = [
        name
        for name, flag in (
            ("traffic_safety", args.traffic_model),
            ("road_defect", args.road_model or getattr(args, "pothole_model", None)),
            ("infrastructure", getattr(args, "infra_model", None)),
            ("waterlogging", getattr(args, "waterlogging_model", None)),
            ("zebra_crossing", getattr(args, "zebra_model", None)),
            ("footpath", getattr(args, "footpath_model", None)),
        )
        if flag is not None
    ]

    frame_router = (
        FrameRouter(routes={args.camera_id: tuple(required_modules)})
        if required_modules
        else None
    )

    rule_engine: Optional[EventRuleEngine] = None
    if args.conf_threshold is not None:
        cli_rules = {
            k: _dc_replace(v, min_confidence=args.conf_threshold)
            for k, v in DEFAULT_CLASS_RULES.items()
        }
        rule_engine = EventRuleEngine(
            event_builder=EventBuilder(
                device=DeviceInfo(device_id=config.device_id, bus_id=config.bus_id)
            ),
            class_rules=cli_rules,
        )

    pipeline = EdgePipeline(
        config=config,
        frame_router=frame_router,
        rule_engine=rule_engine,
    )
    try:
        pipeline.start()

        missing = [name for name in required_modules if name not in pipeline.active_detectors]
        if missing:
            logger.error(
                "Explicitly configured detector(s) failed to load: %s. Aborting.",
                missing,
            )
            return 1

        if not pipeline.active_cameras:
            logger.error("Configured video/camera source '%s' failed to open. Aborting.", args.camera_id)
            return 1

        stats = pipeline.run()
        logger.info("Pipeline finished: %s", stats)
        return 0
    except KeyboardInterrupt:
        logger.info("Pipeline interrupted by user; shutting down cleanly.")
        return 0
    finally:
        pipeline.stop()


if __name__ == "__main__":
    raise SystemExit(main())
