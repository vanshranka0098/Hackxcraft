"""
MargDarshak - End-to-End Edge AI Pipeline Orchestrator

Coordinates camera stream capture, frame routing, isolated AI detectors
(Traffic & Safety, Road Defects, Infrastructure), ByteTrack multi-object
tracking, event rule evaluation, on-demand Vigilant ALPR, GPS ingestion,
and durable SQLite outbox persistence.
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
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Sequence, Tuple, Union

_EDGE_AI_ROOT = Path(__file__).resolve().parent
for _sub in (
    _EDGE_AI_ROOT,
    _EDGE_AI_ROOT / "event-generator",
    _EDGE_AI_ROOT / "gps",
    _EDGE_AI_ROOT / "storage",
    _EDGE_AI_ROOT / "models" / "vigilant-alpr",
):
    _sub_str = str(_sub)
    if _sub_str not in sys.path:
        sys.path.insert(0, _sub_str)

from dataclasses import replace as _dc_replace
from builder import DeviceInfo, EventBuilder, LocationInfo
from common.types import Detection
from inference.base_detector import BaseDetector, DetectorConfig
from inference.frame_router import FrameRouter
from inference.onnx_detector import ONNXConfig, ONNXDetector
from inference.road_segmenter import resolve_torch_device
from inference.stream_manager import FrameData, VideoSource, VideoStreamManager
from monitoring import EdgeHealthMonitor, MonitoringConfig
from nmea_parser import GPSReading
from outbox import SQLiteOutbox
from reader import BaseGPSReader, MockFileGPSReader, SerialGPSReader
from rules import DEFAULT_CLASS_RULES, EventRuleEngine
from sync_worker import SyncConfig, SyncWorker
from tracking.tracker import MultiCameraTracker, TrackerConfig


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
WaterloggingDetector = _waterlogging_mod.WaterloggingDetector
WATERLOGGING_CLASS_MAP = _waterlogging_mod.WATERLOGGING_CLASS_MAP
WaterloggingClassifierDetector = _waterlogging_cls_mod.WaterloggingClassifierDetector

_parallel_mod = _load_hyphenated_module(
    "margdarshak_parallel_runner",
    _EDGE_AI_ROOT / "experiments" / "parallel-inference" / "parallel_runner.py",
)
ParallelEdgeRunner = _parallel_mod.ParallelEdgeRunner
CombinedFrameOutput = _parallel_mod.CombinedFrameOutput

logger = logging.getLogger(__name__)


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
    backend: Literal["yolo", "onnx"] = "yolo"
    device: str = "auto"
    road_roi_top_ratio: Optional[float] = None

    def __post_init__(self) -> None:
        if not (0.0 <= self.conf_threshold <= 1.0):
            raise ValueError(f"DetectorModuleConfig.conf_threshold must be in [0.0, 1.0], got {self.conf_threshold}")
        if not (0.0 <= self.iou_threshold <= 1.0):
            raise ValueError(f"DetectorModuleConfig.iou_threshold must be in [0.0, 1.0], got {self.iou_threshold}")
        if self.imgsz <= 0:
            raise ValueError(f"DetectorModuleConfig.imgsz must be > 0, got {self.imgsz}")
        if self.backend not in ("yolo", "onnx", "classifier"):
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


@dataclass(frozen=True)
class GPSConfig:
    """Configuration for GPS ingestion."""

    mode: Literal["none", "mock_file", "serial"] = "none"
    file_path: Optional[Union[str, Path]] = None
    loop: bool = True
    serial_port: Optional[str] = None
    baudrate: int = 9600

    def __post_init__(self) -> None:
        if self.mode not in ("none", "mock_file", "serial"):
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
class PipelineConfig:
    """Top-level configuration for `EdgePipeline`."""

    device_id: str = "BUS-001-EDGE-01"
    bus_id: str = "BUS-001"
    cameras: Tuple[CameraConfig, ...] = ()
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
    road_segmentation: RoadSegmentationModuleConfig = field(
        default_factory=RoadSegmentationModuleConfig
    )
    alpr: ALPRConfig = field(default_factory=ALPRConfig)
    gps: GPSConfig = field(default_factory=GPSConfig)
    outbox: OutboxConfig = field(default_factory=OutboxConfig)
    sync: SyncConfig = field(default_factory=lambda: SyncConfig(enabled=False))
    monitoring: MonitoringConfig = field(default_factory=MonitoringConfig)
    tracker_config: TrackerConfig = field(default_factory=TrackerConfig)
    max_cycles: Optional[int] = None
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
    events_enqueued: int = 0
    alpr_events_enqueued: int = 0
    masks_computed: int = 0
    detector_errors: int = 0
    segmentation_errors: int = 0
    outbox_errors: int = 0
    parallel_dropped_frames: int = 0
    parallel_worker_failures: int = 0


def collect_startup_diagnostics(config: PipelineConfig) -> Dict[str, Any]:
    """
    Collect environment, hardware, model, camera, outbox, and sync diagnostics.
    Never includes authentication tokens or secrets.
    """
    try:
        import cv2  # type: ignore[import-not-found]
        cv2_ver = getattr(cv2, "__version__", "unknown")
    except Exception:
        cv2_ver = "unavailable"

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
    for mod_name, mod_cfg in (
        ("traffic_safety", config.traffic_safety),
        ("road_defect", config.road_defect),
        ("infrastructure", config.infrastructure),
        ("waterlogging", config.waterlogging),
    ):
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
        "sync_endpoint": config.sync.endpoint_url if config.sync.enabled else None,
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
    EventRuleEngine, on-demand ALPR, GPS, and SQLiteOutbox.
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

        self._frame_router = frame_router or FrameRouter()
        self._tracker = tracker or MultiCameraTracker(config=config.tracker_config)
        self._event_builder = EventBuilder(
            device=DeviceInfo(device_id=config.device_id, bus_id=config.bus_id)
        )
        if rule_engine is not None:
            self._rule_engine = rule_engine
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
        self._monitor: Optional[EdgeHealthMonitor] = monitor
        self._parallel_runner: Optional[ParallelEdgeRunner] = None

        self._running: bool = False
        self._owner_thread_id: Optional[int] = None
        self._last_outbox_monitor_refresh_mono: float = 0.0
        self.stats = PipelineStats()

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
        # Only query SQLiteOutbox directly when called from the owning pipeline thread
        if self._outbox is not None and threading.get_ident() == self._owner_thread_id:
            try:
                outbox_counts = self._outbox.count_by_state()
                self._monitor.update_outbox_snapshot(outbox_counts, available=True)
            except Exception:
                outbox_ok = False
        sync_stats = asdict(self._sync_worker.stats) if self._sync_worker is not None else None
        sync_enabled = self._sync_worker is not None or self.config.sync.enabled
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
        if mod_cfg.model_path is None:
            logger.warning(
                "Detector '%s' is enabled but no model_path was configured; skipping.",
                module_name,
            )
            return None

        resolved_device = resolve_torch_device(mod_cfg.device)
        det_cfg = DetectorConfig(
            conf_threshold=mod_cfg.conf_threshold,
            iou_threshold=mod_cfg.iou_threshold,
            imgsz=mod_cfg.imgsz,
            device=resolved_device,
        )

        if mod_cfg.backend == "onnx":
            class_map_lookup = {
                "traffic_safety": TRAFFIC_SAFETY_CLASS_MAP,
                "road_defect": ROAD_DEFECT_CLASS_MAP,
                "infrastructure": INFRASTRUCTURE_CLASS_MAP,
                "waterlogging": WATERLOGGING_CLASS_MAP,
            }
            providers = (
                ("CUDAExecutionProvider", "CPUExecutionProvider")
                if resolved_device.startswith("cuda")
                else ("CPUExecutionProvider",)
            )
            return ONNXDetector(
                model_path=mod_cfg.model_path,
                model_name=f"{module_name}-onnx",
                config=det_cfg,
                onnx_config=ONNXConfig(
                    providers=providers,
                    allow_provider_fallback=True,
                ),
                class_names=class_map_lookup.get(module_name),
            )

        if module_name == "traffic_safety":
            return TrafficSafetyDetector(model_path=mod_cfg.model_path, config=det_cfg)
        if module_name == "road_defect":
            return RoadDefectDetector(
                model_path=mod_cfg.model_path,
                config=det_cfg,
                road_roi_top_ratio=mod_cfg.road_roi_top_ratio,
            )
        if module_name == "infrastructure":
            return InfrastructureDetector(model_path=mod_cfg.model_path, config=det_cfg)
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
        return None

    def _init_gps(self) -> Optional[BaseGPSReader]:
        if self._injected_gps is not None:
            return self._injected_gps
        gps_cfg = self.config.gps
        try:
            if gps_cfg.mode == "mock_file" and gps_cfg.file_path is not None:
                return MockFileGPSReader(gps_cfg.file_path, loop=gps_cfg.loop)
            if gps_cfg.mode == "serial" and gps_cfg.serial_port is not None:
                return SerialGPSReader(port=gps_cfg.serial_port, baudrate=gps_cfg.baudrate)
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
        Initialize outbox, GPS, detectors, camera streams, and optional ALPR.
        Isolates individual camera or detector startup failures.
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
            candidate_detectors: Dict[str, Optional[BaseDetector]]
            if self._injected_detectors is not None:
                candidate_detectors = dict(self._injected_detectors)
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
                }

            for mod_name, detector in candidate_detectors.items():
                if detector is None:
                    continue
                try:
                    if not detector.is_loaded:
                        detector.load()
                    self._detectors[mod_name] = detector
                except Exception as exc:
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
                        logger.warning("Camera '%s' unavailable on startup; skipping.", cam_id)
                except Exception as exc:
                    logger.warning("Error opening camera '%s': %s", cam_id, exc)

            self._init_alpr()

            if self._injected_sync_worker is not None:
                self._sync_worker = self._injected_sync_worker
                self._sync_worker.start()
            elif self.config.sync.enabled:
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

        return LocationInfo(
            latitude=reading.latitude,
            longitude=reading.longitude,
            accuracy_m=reading.accuracy_m,
            speed_kmh=reading.speed_kmh,
            heading_deg=reading.heading_deg,
        )

    def _enqueue_event(self, event: Dict[str, Any], is_alpr: bool = False) -> None:
        if self._outbox is None:
            return
        try:
            inserted = self._outbox.enqueue(event, validate=True)
            if inserted:
                self.stats.events_enqueued += 1
                if is_alpr:
                    self.stats.alpr_events_enqueued += 1
                if self._monitor is not None:
                    self._monitor.record_event_enqueued()
                    self._refresh_outbox_monitor_snapshot()
        except Exception as exc:
            self.stats.outbox_errors += 1
            if self._monitor is not None:
                self._monitor.record_outbox_error()
            logger.error("Failed to enqueue event %s: %s", event.get("event_id"), exc)

    def _process_frame(self, frame: FrameData, location: Optional[LocationInfo]) -> None:
        if self._frame_buffer is not None:
            self._frame_buffer.push(frame)

        frame_detections: List[Detection] = []

        if self._parallel_runner is not None:
            try:
                combined: CombinedFrameOutput = self._parallel_runner.process_frame(frame)
                frame_detections = list(combined.all_detections)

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
            target_modules = self._frame_router.get_target_modules(frame.camera_id)
            if (
                "waterlogging" in self._detectors
                and "waterlogging" not in target_modules
                and ("road_defect" in target_modules or self.config.waterlogging.enabled)
            ):
                target_modules.append("waterlogging")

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
                    frame_detections.extend(dets)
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

        if self._monitor is not None and frame_detections:
            self._monitor.record_detections([d.class_name for d in frame_detections])

        try:
            if isinstance(self._rule_engine, EventRuleEngine):
                emitted_events = self._rule_engine.evaluate(
                    tracked_detections,
                    location=location,
                    frame_width=float(frame.width),
                    frame_height=float(frame.height),
                    camera_id=frame.camera_id,
                    frame_time=frame.timestamp,
                )
            else:
                emitted_events = self._rule_engine.evaluate(
                    tracked_detections,
                    location=location,
                    frame_width=float(frame.width),
                    frame_height=float(frame.height),
                )
        except Exception:
            if self._monitor is not None:
                self._monitor.record_event_generation_failure()
            raise

        if self._monitor is not None and emitted_events:
            self._monitor.record_events_generated(len(emitted_events))

        for event in emitted_events:
            self._enqueue_event(event, is_alpr=False)
            if (
                self._trigger_controller is not None
                and event.get("event_type") == "incident.candidate"
            ):
                self._trigger_controller.handle_trigger(event)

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
                        self._enqueue_event(res.event, is_alpr=True)
            except Exception as exc:
                logger.error("On-demand ALPR processing error: %s", exc)

    def step(self) -> int:
        """
        Execute one processing cycle across all active camera streams.

        Returns:
            Number of frames processed in this cycle.
        """
        if not self._running:
            return 0

        location = self._read_gps_location()
        processed_in_cycle = 0

        for cam_id in list(self._streams.keys()):
            stream = self._streams[cam_id]
            if not stream.is_open:
                continue
            try:
                frame = stream.read_frame()
            except Exception as exc:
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

            self._process_frame(frame, location=location)
            processed_in_cycle += 1
            self.stats.frames_processed += 1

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
        Run the Edge AI pipeline loop until streams finish or `max_cycles` is reached.
        Always performs clean shutdown on exit.
        """
        limit = max_cycles if max_cycles is not None else self.config.max_cycles
        self.start()
        try:
            while self._running:
                if limit is not None and self.stats.cycles >= limit:
                    break
                processed = self.step()
                if processed == 0:
                    break
        finally:
            self.stop()
        return self.stats

    def stop(self) -> None:
        """
        Gracefully shut down streams, detectors, GPS, buffers, and SQLite outbox.
        Preserves all pending events in SQLite.
        """
        was_running = self._running
        self._running = False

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

        for stream in self._streams.values():
            try:
                stream.release()
            except Exception as exc:
                logger.debug("Error releasing stream: %s", exc)
        self._streams.clear()

        for detector in self._detectors.values():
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
    """Create CLI argument parser for running the Edge AI pipeline."""
    parser = argparse.ArgumentParser(
        description="MargDarshak Edge AI Pipeline Orchestrator"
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
    parser.add_argument("--gps-file", default=None, help="Path to mock NMEA GPS file")
    parser.add_argument("--outbox-db", default="./edge_storage.db", help="SQLite outbox path")
    parser.add_argument(
        "--sync-enabled",
        action="store_true",
        default=False,
        help="Enable background REST batch sync worker (disabled by default)",
    )
    parser.add_argument(
        "--sync-url",
        default="http://localhost:8000/api/v1/events/batch",
        help="Backend batch ingestion endpoint URL",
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
    if args.conf_threshold is not None and not (0.0 <= args.conf_threshold <= 1.0):
        raise ValueError(
            f"--conf-threshold must be between 0.0 and 1.0, got {args.conf_threshold}"
        )

    source: Optional[VideoSource] = None
    if args.video is not None:
        source = args.video
    elif args.camera is not None:
        source = args.camera

    cameras: Tuple[CameraConfig, ...] = (
        (
            CameraConfig(
                camera_id=args.camera_id,
                source=source,
                frame_skip=args.frame_skip,
            ),
        )
        if source is not None
        else ()
    )

    gps_cfg = (
        GPSConfig(mode="mock_file", file_path=args.gps_file, loop=True)
        if args.gps_file
        else GPSConfig(mode="none")
    )

    ts_conf = args.conf_threshold if args.conf_threshold is not None else 0.65
    rd_conf = args.conf_threshold if args.conf_threshold is not None else 0.25
    backend_req = getattr(args, "backend", "auto")

    traffic_cfg = DetectorModuleConfig(
        enabled=args.traffic_model is not None,
        model_path=args.traffic_model,
        backend=_resolve_cli_backend(args.traffic_model, backend_req),
        conf_threshold=ts_conf,
        device=args.device,
    )
    road_cfg = DetectorModuleConfig(
        enabled=args.road_model is not None,
        model_path=args.road_model,
        backend=_resolve_cli_backend(args.road_model, backend_req),
        conf_threshold=rd_conf,
        device=args.device,
    )
    infra_cfg = DetectorModuleConfig(enabled=False)
    wl_model = getattr(args, "waterlogging_model", None)
    wl_backend_req = getattr(args, "waterlogging_backend", "auto")
    if wl_backend_req == "classifier":
        wl_backend = "classifier"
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
        wl_conf = args.conf_threshold if args.conf_threshold is not None else (0.40 if wl_backend == "classifier" else 0.45)
    wl_imgsz = 224 if wl_backend == "classifier" else 960
    waterlogging_cfg = DetectorModuleConfig(
        enabled=wl_model is not None,
        model_path=wl_model,
        backend=wl_backend,
        conf_threshold=wl_conf,
        imgsz=wl_imgsz,
        device=args.device,
    )

    sync_token_cli = getattr(args, "sync_token", None)
    sync_token = sync_token_cli if sync_token_cli is not None else os.environ.get("MARGDARSHAK_SYNC_TOKEN")
    outbox_cfg = OutboxConfig(db_path=args.outbox_db)
    sync_cfg = SyncConfig(
        enabled=bool(getattr(args, "sync_enabled", False)),
        endpoint_url=getattr(args, "sync_url", "http://localhost:8000/api/v1/events/batch"),
        auth_token=sync_token,
        device_id=args.device_id,
        poll_interval_seconds=float(getattr(args, "sync_interval", 5.0)),
        batch_size=int(getattr(args, "sync_batch_size", 50)),
        max_retries=outbox_cfg.max_retries,
        base_backoff_seconds=outbox_cfg.base_backoff_seconds,
    )

    health_interval = getattr(args, "health_interval", None)
    monitoring_cfg = (
        MonitoringConfig(enabled=True, report_interval_seconds=float(health_interval))
        if health_interval is not None
        else MonitoringConfig(enabled=False)
    )

    return PipelineConfig(
        device_id=args.device_id,
        bus_id=args.bus_id,
        cameras=cameras,
        traffic_safety=traffic_cfg,
        road_defect=road_cfg,
        infrastructure=infra_cfg,
        waterlogging=waterlogging_cfg,
        gps=gps_cfg,
        outbox=outbox_cfg,
        sync=sync_cfg,
        monitoring=monitoring_cfg,
        max_cycles=args.max_cycles,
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
            ("road_defect", args.road_model),
            ("waterlogging", getattr(args, "waterlogging_model", None)),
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
