"""
MargDarshak - Edge AI Complete Pipeline Orchestrator & CLI Runner (`edge-ai/main.py`)

Connects:
1. Live Camera Input (`VideoStreamManager`: USB/DroidCam/Iriun camera index 0/1, RTSP/HTTP stream, video file, or synthetic road camera).
2. Frame Routing (`FrameRouter`: maps `CAM-FRONT`, `CAM-REAR`, `CAM-SIDE` to target AI modules).
3. Multi-Module AI Inference (`RoadDefectDetector`, `TrafficSafetyDetector`, `InfrastructureDetector`, `ONNXDetector`, and `HeuristicLiveDetector` fallback for immediate live camera testing without multi-GB weights).
4. Multi-Camera Object Tracking (`MultiCameraTracker` / `ByteTracker`).
5. GPS & Sensor Fusion (`GPSManager`: live Serial NMEA COM port, NMEA track file replay, or Simulated Urban Bus Route).
6. Event Rule & Cooldown Engine (`EventRuleEngine` + `EventBuilder` + `EventValidator` conforming to API Contract v1.0.0).
7. On-Demand Vigilant ALPR (`FrameRingBuffer` + `IncidentTriggerController` + `VigilantALPRPipeline`, triggered strictly on `incident.candidate`).
8. Durable Offline Queue & Edge-to-Cloud Sync (`SQLiteOutbox` + `OutboxSyncWorker` syncing to `POST /api/v1/events/batch`, `POST /api/v1/events`, and `POST /api/v1/devices/heartbeat`).
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

import numpy as np

# Ensure all edge-ai subpackages are on sys.path
_EDGE_ROOT = Path(__file__).resolve().parent
_SUBDIRS = [
    _EDGE_ROOT,
    _EDGE_ROOT / "admin",
    _EDGE_ROOT / "common",
    _EDGE_ROOT / "inference",
    _EDGE_ROOT / "tracking",
    _EDGE_ROOT / "gps",
    _EDGE_ROOT / "event-generator",
    _EDGE_ROOT / "storage",
    _EDGE_ROOT / "models" / "traffic-safety",
    _EDGE_ROOT / "models" / "road-defects",
    _EDGE_ROOT / "models" / "infrastructure",
    _EDGE_ROOT / "models" / "vigilant-alpr",
]
for _p in _SUBDIRS:
    _s = str(_p)
    if _s not in sys.path:
        sys.path.insert(0, _s)

from builder import DeviceInfo, EventBuilder, LocationInfo, SourceInfo
from common import cv2_compat as cv2
from common.bbox import BBox
from common.types import Detection
from controller import BufferConfig, FrameRingBuffer, IncidentTriggerController
from gps.nmea_parser import GPSReading
from gps.reader import BaseGPSReader, GPSManager
from inference.base_detector import BaseDetector, DetectorConfig
from inference.droidcam import normalize_droidcam_source
from inference.frame_router import DEFAULT_CAMERA_ROUTES, FrameRouter
from inference.onnx_detector import ONNXConfig, ONNXDetector
from inference.stream_manager import FrameData, VideoStreamManager
from ocr import BasePlateDetector, BasePlateOCR, OCRConfig, VigilantALPRPipeline
from outbox import SQLiteOutbox
from rules import ClassRuleConfig, EventRuleEngine, RuleEngineConfig
from sync_worker import HttpSenderFn, OutboxSyncWorker
from tracking.tracker import MultiCameraTracker, TrackerConfig
from admin_server import EdgeAdminServer, EdgeAdminState

# Import domain detectors via explicit file loading to avoid module name collision on 'detector'
import importlib.util


def _load_detector_class(subdir: str, class_name: str) -> Any:
    mod_path = _EDGE_ROOT / "models" / subdir / "detector.py"
    spec = importlib.util.spec_from_file_location(f"margdarshak_{subdir.replace('-', '_')}_det", mod_path)
    if spec is None or spec.loader is None:
        raise ImportError(f"Unable to load detector module from {mod_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return getattr(module, class_name)


TrafficSafetyDetector = _load_detector_class("traffic-safety", "TrafficSafetyDetector")
RoadDefectDetector = _load_detector_class("road-defects", "RoadDefectDetector")
InfrastructureDetector = _load_detector_class("infrastructure", "InfrastructureDetector")

logger = logging.getLogger("margdarshak.edge_ai")


class HeuristicLiveDetector(BaseDetector):
    """
    Lightweight OpenCV contour/gradient detector used when live camera testing is
    requested (`backend='demo'`) or when pretrained `.pt` weights are not present locally.

    Analyzes actual live camera frame pixels (dark road regions / edges) to emit
    realistic, deterministic `Detection` objects (`pothole`, `surface_damage`,
    `damaged_signboard`, `car`, `pedestrian`) so the full Edge -> Outbox -> Backend ->
    GIS Map Dashboard pipeline can be verified live with a USB smartphone camera.
    """

    def __init__(
        self,
        module: str = "road_defect",
        model_name: str = "live-cv-detector",
        model_version: str = "1.0.0",
        config: Optional[DetectorConfig] = None,
        emit_interval_frames: int = 3,
    ) -> None:
        super().__init__(
            model_name=model_name,
            model_version=model_version,
            config=config or DetectorConfig(conf_threshold=0.25),
        )
        self.module = module
        self.emit_interval_frames = max(1, int(emit_interval_frames))
        self._call_count = 0

    def load(self) -> None:
        self._loaded = True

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

        # Find salient dark or high-gradient patch in lower half of the live camera frame
        roi_top = h // 3
        roi = gray[roi_top:, :]
        min_val, max_val, min_loc, _ = cv2.minMaxLoc(roi)
        cx = float(min_loc[0]) / max(float(w), 1.0)
        cy = float(min_loc[1] + roi_top) / max(float(h), 1.0)

        # Clamp normalized center so bounding box stays strictly inside [0.05, 0.95]
        cx = max(0.20, min(0.80, cx))
        cy = max(0.45, min(0.82, cy))
        bw, bh = 0.18, 0.14
        x1 = round(max(0.01, cx - bw / 2.0), 4)
        y1 = round(max(0.01, cy - bh / 2.0), 4)
        x2 = round(min(0.99, x1 + bw), 4)
        y2 = round(min(0.99, y1 + bh), 4)

        cycle_idx = (self._call_count - 1) // self.emit_interval_frames

        if self.module == "road_defect":
            classes = [
                (0, "pothole", 0.89),
                (1, "surface_damage", 0.84),
                (3, "waterlogging", 0.81),
                (2, "faded_zebra_crossing", 0.78),
            ]
            cls_id, cls_name, base_conf = classes[cycle_idx % len(classes)]
        elif self.module == "infrastructure":
            classes = [
                (0, "damaged_signboard", 0.86),
                (1, "broken_divider", 0.83),
            ]
            cls_id, cls_name, base_conf = classes[cycle_idx % len(classes)]
        else:
            # traffic_safety
            classes = [
                (0, "pedestrian_crossing_risk", 0.79),
                (2, "car", 0.91),
                (5, "bus", 0.88),
            ]
            cls_id, cls_name, base_conf = classes[cycle_idx % len(classes)]

        return [
            Detection(
                class_id=cls_id,
                class_name=cls_name,
                confidence=base_conf,
                bounding_box=BBox(x1=x1, y1=y1, x2=x2, y2=y2),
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
            # Draw synthetic asphalt road surface and moving defect patch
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
    """Configuration for a single camera input stream."""

    camera_id: str
    source: Union[int, str, Path]
    frame_skip: int = 0
    capture_factory: Optional[Callable[[Any], Any]] = None

    def __post_init__(self) -> None:
        if not self.camera_id or not self.camera_id.strip():
            raise ValueError("CameraConfig.camera_id cannot be empty")
        if self.frame_skip < 0:
            raise ValueError("CameraConfig.frame_skip must be >= 0")


@dataclass(frozen=True)
class DetectorModuleConfig:
    """Configuration for an Edge AI detection module."""

    module: str  # 'road_defect', 'traffic_safety', 'infrastructure'
    model_path: Optional[Union[str, Path]] = None
    backend: str = "yolo"  # 'yolo', 'onnx', or 'demo'
    model_name: Optional[str] = None
    model_version: str = "0.1.0"
    detector_config: Optional[DetectorConfig] = None
    onnx_config: Optional[ONNXConfig] = None
    road_roi_top_ratio: float = 0.0
    enabled: bool = True
    detector_instance: Optional[BaseDetector] = None

    def __post_init__(self) -> None:
        if self.module not in ("road_defect", "traffic_safety", "infrastructure"):
            raise ValueError(f"Unsupported detector module '{self.module}'")
        if self.backend not in ("yolo", "onnx", "demo"):
            raise ValueError(f"Unsupported backend '{self.backend}'")


@dataclass(frozen=True)
class ALPRConfig:
    """Configuration for on-demand Vigilant ALPR."""

    enabled: bool = False
    buffer_config: BufferConfig = field(default_factory=BufferConfig)
    ocr_config: OCRConfig = field(default_factory=OCRConfig)
    plate_detector: Optional[BasePlateDetector] = None
    plate_ocr: Optional[BasePlateOCR] = None


@dataclass(frozen=True)
class GPSConfig:
    """Configuration for Edge GPS ingestion."""

    mode: str = "simulated"  # 'serial', 'file', 'simulated', 'static', 'none'
    serial_port: Optional[str] = None
    baudrate: int = 9600
    file_path: Optional[Union[str, Path]] = None
    loop: bool = True
    latitude: float = 21.1702
    longitude: float = 72.8311
    speed_kmh: float = 28.0
    fallback_to_simulated: bool = True
    reader_instance: Optional[BaseGPSReader] = None


@dataclass(frozen=True)
class OutboxConfig:
    """Configuration for local SQLite event outbox persistence."""

    db_path: Union[str, Path] = _EDGE_ROOT / "data" / "edge_outbox.db"
    max_retries: int = 5
    base_backoff_seconds: float = 5.0


@dataclass(frozen=True)
class SyncConfig:
    """Configuration for Edge-to-Cloud OutboxSyncWorker synchronization."""

    enabled: bool = True
    backend_base_url: str = "http://localhost:8000/api/v1"
    api_key: Optional[str] = None
    batch_size: int = 50
    use_batch_endpoint: bool = True
    sync_every_n_frames: int = 5
    heartbeat_every_n_frames: int = 15
    http_sender: Optional[HttpSenderFn] = None


@dataclass(frozen=True)
class AdminConfig:
    """Configuration for Edge AI Diagnostic Admin Dashboard."""

    enabled: bool = True
    host: str = "0.0.0.0"
    port: int = 8088


@dataclass(frozen=True)
class PipelineConfig:
    """Top-level configuration for `EdgePipeline`."""

    device_id: str = "BUS-102-EDGE-01"
    bus_id: str = "BUS-102"
    cameras: Sequence[CameraConfig] = field(default_factory=tuple)
    detectors: Sequence[DetectorModuleConfig] = field(default_factory=tuple)
    routes: Optional[Dict[str, Sequence[str]]] = None
    tracker_config: Optional[TrackerConfig] = None
    rule_engine_config: Optional[RuleEngineConfig] = None
    class_rules: Optional[Dict[str, ClassRuleConfig]] = None
    alpr: ALPRConfig = field(default_factory=ALPRConfig)
    gps: GPSConfig = field(default_factory=GPSConfig)
    outbox: OutboxConfig = field(default_factory=OutboxConfig)
    sync: SyncConfig = field(default_factory=SyncConfig)
    admin: AdminConfig = field(default_factory=AdminConfig)
    max_frames_per_camera: Optional[int] = None
    display: bool = False

    def __post_init__(self) -> None:
        if not self.device_id or not self.device_id.strip():
            raise ValueError("device_id cannot be empty")
        if not self.bus_id or not self.bus_id.strip():
            raise ValueError("bus_id cannot be empty")
        if self.max_frames_per_camera is not None and self.max_frames_per_camera < 1:
            raise ValueError("max_frames_per_camera must be >= 1 when specified")


@dataclass
class PipelineStats:
    """Runtime telemetry counters for `EdgePipeline` execution."""

    frames_processed: int = 0
    detections_count: int = 0
    events_generated: int = 0
    events_enqueued: int = 0
    events_synced: int = 0
    events_retried: int = 0
    events_dead_lettered: int = 0
    heartbeats_sent: int = 0
    alpr_events_generated: int = 0
    camera_errors: int = 0
    detector_errors: int = 0
    latest_gps: Optional[Dict[str, Optional[float]]] = None


class EdgePipeline:
    """
    End-to-end MargDarshak Edge AI orchestrator connecting:
    Live Camera -> FrameRouter -> Detectors -> ByteTracker -> EventRuleEngine ->
    GPS attachment -> On-Demand ALPR -> SQLiteOutbox -> OutboxSyncWorker -> Backend API.
    """

    def __init__(self, config: PipelineConfig) -> None:
        self.config = config
        self.device_info = DeviceInfo(
            device_id=config.device_id,
            bus_id=config.bus_id,
        )
        self.event_builder = EventBuilder(device=self.device_info)
        self.rule_engine = EventRuleEngine(
            event_builder=self.event_builder,
            class_rules=config.class_rules,
            config=config.rule_engine_config,
        )
        self.router = FrameRouter(routes=config.routes)
        self.tracker = MultiCameraTracker(config=config.tracker_config)

        # Ring buffer & on-demand ALPR controller
        self.ring_buffer = FrameRingBuffer(config=config.alpr.buffer_config)
        self.trigger_controller = IncidentTriggerController(
            ring_buffer=self.ring_buffer,
            config=config.alpr.buffer_config,
        )
        self.alpr_pipeline: Optional[VigilantALPRPipeline] = None
        if (
            config.alpr.enabled
            and config.alpr.plate_detector is not None
            and config.alpr.plate_ocr is not None
        ):
            self.alpr_pipeline = VigilantALPRPipeline(
                controller=self.trigger_controller,
                plate_detector=config.alpr.plate_detector,
                plate_ocr=config.alpr.plate_ocr,
                event_builder=self.event_builder,
                config=config.alpr.ocr_config,
            )

        self.streams: Dict[str, VideoStreamManager] = {}
        self.detectors: Dict[str, BaseDetector] = {}
        self.gps_reader: Optional[BaseGPSReader] = None
        self.outbox: Optional[SQLiteOutbox] = None
        self.sync_worker: Optional[OutboxSyncWorker] = None
        self.stats = PipelineStats()
        self._running = False
        self._last_frame_time = time.time()
        self._fps_window: List[float] = []

        self.admin_server: Optional[EdgeAdminServer] = None
        if config.admin.enabled:
            self.admin_server = EdgeAdminServer(
                host=config.admin.host,
                port=config.admin.port,
                sync_callback=self._manual_sync,
                camera_switch_callback=self.switch_camera_source,
            )
            self._init_admin_state()

    def switch_camera_source(self, target: str) -> Tuple[bool, str]:
        """Dynamically switch camera input stream at runtime."""
        cleaned = target.strip()
        if not cleaned:
            return False, "Target camera source cannot be empty"

        try:
            if cleaned.lower() == "synthetic":
                resolved = "synthetic"
                factory = make_synthetic_capture_factory(total_frames=10000)
                actual_source: Any = 0
            else:
                resolved = normalize_droidcam_source(cleaned)
                factory = None
                actual_source = int(resolved) if str(resolved).isdigit() else resolved

            cam_id = self.config.cameras[0].camera_id if self.config.cameras else "CAM-FRONT"

            # Release previous stream
            old_stream = self.streams.get(cam_id)
            if old_stream is not None:
                try:
                    old_stream.release()
                except Exception:
                    pass

            # Open new stream
            new_stream = VideoStreamManager(
                source=actual_source,
                camera_id=cam_id,
                capture_factory=factory,
            )

            if new_stream.open():
                self.streams[cam_id] = new_stream
                if self.admin_server is not None:
                    with self.admin_server.state._lock:
                        self.admin_server.state.camera_source = str(cleaned)
                        src_str = str(cleaned).lower()
                        if "http://" in src_str or "https://" in src_str or "rtsp://" in src_str or ("." in src_str and not src_str.endswith(".mp4")):
                            self.admin_server.state.connection_mode = "Wireless (Wi-Fi/HTTP Stream)"
                        elif "usb" in src_str or "127.0.0.1" in src_str:
                            self.admin_server.state.connection_mode = "USB Cable (ADB Port Forward)"
                        elif src_str.isdigit():
                            self.admin_server.state.connection_mode = f"Local Webcam (Index {src_str})"
                        else:
                            self.admin_server.state.connection_mode = "Synthetic Road Camera"
                logger.info("Switched live camera '%s' to: %s", cam_id, cleaned)
                return True, f"Successfully connected to {cleaned}"
            else:
                # If opening failed and we have no active stream, fallback to synthetic
                if cam_id not in self.streams or not self.streams[cam_id].is_open:
                    synth_stream = VideoStreamManager(
                        source=0,
                        camera_id=cam_id,
                        capture_factory=make_synthetic_capture_factory(total_frames=10000),
                    )
                    synth_stream.open()
                    self.streams[cam_id] = synth_stream
                return False, f"Could not connect to camera source '{cleaned}'"
        except Exception as exc:
            logger.error("Camera switch exception: %s", exc)
            return False, str(exc)

    def _manual_sync(self) -> Any:
        if self.sync_worker is not None and self.outbox is not None:
            res = self.sync_worker.sync_once()
            self.stats.events_synced += res.acknowledged
            self.stats.events_retried += res.retried
            self.stats.events_dead_lettered += res.dead_lettered
            return res
        return None

    def _init_admin_state(self) -> None:
        if self.admin_server is None:
            return
        state = self.admin_server.state
        state.device_id = self.config.device_id
        state.bus_id = self.config.bus_id
        state.backend_url = self.config.sync.backend_base_url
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
        for dcfg in self.config.detectors:
            if dcfg.enabled:
                model_list.append({
                    "module_name": dcfg.module.replace("_", " ").title(),
                    "model_name": dcfg.model_name or dcfg.module,
                    "backend": dcfg.backend,
                    "threshold": (dcfg.detector_config.conf_threshold if dcfg.detector_config else 0.25),
                    "enabled": True,
                })
        state.models = model_list

    def _build_detector(self, dcfg: DetectorModuleConfig) -> Optional[BaseDetector]:
        if not dcfg.enabled:
            return None
        if dcfg.detector_instance is not None:
            return dcfg.detector_instance

        model_name = dcfg.model_name or f"{dcfg.module.replace('_', '-')}-{dcfg.backend}"

        if dcfg.backend == "demo":
            return HeuristicLiveDetector(
                module=dcfg.module,
                model_name=model_name,
                model_version=dcfg.model_version,
                config=dcfg.detector_config,
            )

        if dcfg.model_path is None:
            raise ValueError(f"model_path is required for module '{dcfg.module}' when backend='{dcfg.backend}'")

        if dcfg.backend == "onnx":
            return ONNXDetector(
                model_path=dcfg.model_path,
                model_name=model_name,
                model_version=dcfg.model_version,
                config=dcfg.detector_config,
                onnx_config=dcfg.onnx_config,
            )

        if dcfg.module == "road_defect":
            return RoadDefectDetector(
                model_path=dcfg.model_path,
                model_name=model_name,
                model_version=dcfg.model_version,
                config=dcfg.detector_config,
                road_roi_top_ratio=dcfg.road_roi_top_ratio,
            )
        if dcfg.module == "traffic_safety":
            return TrafficSafetyDetector(
                model_path=dcfg.model_path,
                model_name=model_name,
                model_version=dcfg.model_version,
                config=dcfg.detector_config,
            )
        if dcfg.module == "infrastructure":
            return InfrastructureDetector(
                model_path=dcfg.model_path,
                model_name=model_name,
                model_version=dcfg.model_version,
                config=dcfg.detector_config,
            )
        return None

    def start(self) -> None:
        """Initialize outbox, sync worker, GPS reader, detectors, and camera streams."""
        if self._running:
            return

        # 1. Initialize SQLiteOutbox & recover any interrupted in-flight events
        self.outbox = SQLiteOutbox(
            db_path=self.config.outbox.db_path,
            max_retries=self.config.outbox.max_retries,
            base_backoff_seconds=self.config.outbox.base_backoff_seconds,
        )
        self.outbox.recover_in_flight()

        # 2. Initialize OutboxSyncWorker if sync is enabled
        if self.config.sync.enabled:
            self.sync_worker = OutboxSyncWorker(
                outbox=self.outbox,
                backend_base_url=self.config.sync.backend_base_url,
                api_key=self.config.sync.api_key,
                batch_size=self.config.sync.batch_size,
                use_batch_endpoint=self.config.sync.use_batch_endpoint,
                http_sender=self.config.sync.http_sender,
            )

        # 3. Initialize GPS Reader
        if self.config.gps.reader_instance is not None:
            self.gps_reader = self.config.gps.reader_instance
        else:
            self.gps_reader = GPSManager(
                mode=self.config.gps.mode,
                serial_port=self.config.gps.serial_port,
                baudrate=self.config.gps.baudrate,
                file_path=self.config.gps.file_path,
                loop=self.config.gps.loop,
                latitude=self.config.gps.latitude,
                longitude=self.config.gps.longitude,
                speed_kmh=self.config.gps.speed_kmh,
                fallback_to_simulated=self.config.gps.fallback_to_simulated,
            )

        # 4. Load Detectors with failure isolation
        self.detectors.clear()
        for dcfg in self.config.detectors:
            if not dcfg.enabled:
                continue
            try:
                detector = self._build_detector(dcfg)
                if detector is not None:
                    if not detector.is_loaded:
                        detector.load()
                    self.detectors[dcfg.module] = detector
                    logger.info("Loaded detector module '%s' (%s)", dcfg.module, detector.model_name)
            except Exception as exc:
                self.stats.detector_errors += 1
                logger.error("Failed to load detector for module '%s': %s", dcfg.module, exc)

        # 5. Open Camera Streams with failure isolation
        self.streams.clear()
        for cam_cfg in self.config.cameras:
            stream = VideoStreamManager(
                source=cam_cfg.source,
                camera_id=cam_cfg.camera_id,
                frame_skip=cam_cfg.frame_skip,
                capture_factory=cam_cfg.capture_factory,
            )
            if stream.open():
                self.streams[cam_cfg.camera_id] = stream
            else:
                self.stats.camera_errors += 1
                logger.warning(
                    "Camera stream '%s' (source=%s) could not be opened",
                    cam_cfg.camera_id,
                    cam_cfg.source,
                )

        if self.admin_server is not None:
            self.admin_server.start()

        self._running = True

    def stop(self) -> None:
        """Final sync drain, release camera streams, unload detectors, close GPS & outbox."""
        if not self._running and self.outbox is None:
            return

        if self.admin_server is not None:
            self.admin_server.stop()

        # Final sync cycle before shutdown if sync_worker is active
        if self.sync_worker is not None and self.outbox is not None:
            try:
                res = self.sync_worker.sync_once()
                self.stats.events_synced += res.acknowledged
                self.stats.events_retried += res.retried
                self.stats.events_dead_lettered += res.dead_lettered
            except Exception as exc:
                logger.debug("Final sync on shutdown skipped: %s", exc)

        if self.config.display:
            try:
                cv2.destroyAllWindows()
            except Exception:
                pass

        for stream in self.streams.values():
            try:
                stream.release()
            except Exception:
                pass
        self.streams.clear()

        for det in self.detectors.values():
            try:
                det.unload()
            except Exception:
                pass
        self.detectors.clear()

        if self.gps_reader is not None:
            try:
                self.gps_reader.close()
            except Exception:
                pass
            self.gps_reader = None

        if self.outbox is not None:
            try:
                self.outbox.close()
            except Exception:
                pass
            self.outbox = None

        self._running = False

    def _read_current_location(self) -> Optional[LocationInfo]:
        if self.gps_reader is None:
            return None
        try:
            fix: Optional[GPSReading] = self.gps_reader.read_location()
        except Exception as exc:
            logger.warning("GPS read error: %s", exc)
            return None
        if fix is None:
            return None
        loc = LocationInfo(
            latitude=round(fix.latitude, 6),
            longitude=round(fix.longitude, 6),
            accuracy_m=round(fix.accuracy_m, 2) if fix.accuracy_m is not None else None,
            speed_kmh=round(fix.speed_kmh, 2) if fix.speed_kmh is not None else None,
            heading_deg=round(fix.heading_deg, 2) if fix.heading_deg is not None else None,
        )
        self.stats.latest_gps = loc.to_dict()
        return loc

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

            color = (0, 140, 255) if "pothole" in det.class_name or "damage" in det.class_name else (0, 220, 100)
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)
            label = f"{det.class_name} {det.confidence:.2f}"
            if det.track_id:
                label += f" [{det.track_id}]"
            cv2.putText(
                canvas,
                label,
                (max(4, x1), max(18, y1 - 6)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                color,
                2,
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

    def process_frame(self, frame: FrameData) -> List[Dict[str, Any]]:
        """
        Process a single captured `FrameData` through routing, detection, tracking,
        rule evaluation, on-demand ALPR, outbox persistence, and periodic backend sync.
        """
        if not self._running:
            self.start()

        self.stats.frames_processed += 1
        self.ring_buffer.push(frame)

        target_modules = self.router.get_target_modules(frame.camera_id)
        raw_detections: List[Detection] = []

        for mod_name in target_modules:
            detector = self.detectors.get(mod_name)
            if detector is None:
                continue
            try:
                preds = detector.predict(frame)
                raw_detections.extend(preds)
            except Exception as exc:
                self.stats.detector_errors += 1
                logger.error(
                    "Detector '%s' failed on %s frame %d: %s",
                    mod_name,
                    frame.camera_id,
                    frame.frame_number,
                    exc,
                )

        self.stats.detections_count += len(raw_detections)

        # Update per-camera ByteTracker
        tracked_detections = self.tracker.update(frame.camera_id, raw_detections)

        # Read current GPS fix
        location = self._read_current_location()

        # Evaluate event rules & cooldowns
        emitted_events = self.rule_engine.evaluate(
            detections=tracked_detections,
            location=location,
            frame_width=float(frame.width),
            frame_height=float(frame.height),
        )
        self.stats.events_generated += len(emitted_events)

        # Check on-demand ALPR triggers
        alpr_events: List[Dict[str, Any]] = []
        for ev in emitted_events:
            if ev.get("event_type") == "incident.candidate":
                self.trigger_controller.handle_event(ev, now=frame.timestamp)

        if self.alpr_pipeline is not None and self.trigger_controller.pending_count > 0:
            try:
                alpr_events = self.alpr_pipeline.process_pending(location=location)
                self.stats.alpr_events_generated += len(alpr_events)
                self.stats.events_generated += len(alpr_events)
            except Exception as exc:
                self.stats.detector_errors += 1
                logger.error("On-demand ALPR failed: %s", exc)

        all_events = emitted_events + alpr_events

        # Persist in durable SQLiteOutbox
        if self.outbox is not None:
            for ev in all_events:
                if self.outbox.enqueue(ev):
                    self.stats.events_enqueued += 1

        # Periodic Edge-to-Cloud sync and heartbeat
        if self.sync_worker is not None:
            sync_n = max(1, self.config.sync.sync_every_n_frames)
            hb_n = max(1, self.config.sync.heartbeat_every_n_frames)

            if all_events or (self.stats.frames_processed % sync_n == 0):
                sync_res = self.sync_worker.sync_once()
                self.stats.events_synced += sync_res.acknowledged
                self.stats.events_retried += sync_res.retried
                self.stats.events_dead_lettered += sync_res.dead_lettered

            if self.stats.frames_processed % hb_n == 0:
                hb_resp = self.sync_worker.send_heartbeat(
                    device_id=self.config.device_id,
                    bus_id=self.config.bus_id,
                    location=location.to_dict() if location else None,
                )
                if hb_resp is not None:
                    self.stats.heartbeats_sent += 1

        # Draw annotated canvas for Admin Dashboard & Live Display
        canvas = self._draw_annotations(frame, tracked_detections, location)

        # Update Admin Server State, live stream, and telemetry
        if self.admin_server is not None:
            now = time.time()
            dt = max(0.0001, now - self._last_frame_time)
            self._last_frame_time = now
            inst_fps = 1.0 / dt
            self._fps_window.append(inst_fps)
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

    def run(self) -> PipelineStats:
        """
        Run the multi-camera round-robin frame ingestion loop until all streams
        reach EOF or `max_frames_per_camera` is reached.
        """
        if not self._running:
            self.start()

        try:
            active_ids = list(self.streams.keys())
            per_cam_counts: Dict[str, int] = {cid: 0 for cid in active_ids}
            max_frames = self.config.max_frames_per_camera

            # Send initial device heartbeat on startup if sync is enabled
            if self.sync_worker is not None:
                init_loc = self._read_current_location()
                hb = self.sync_worker.send_heartbeat(
                    device_id=self.config.device_id,
                    bus_id=self.config.bus_id,
                    location=init_loc.to_dict() if init_loc else None,
                )
                if hb is not None:
                    self.stats.heartbeats_sent += 1

            while active_ids:
                exhausted: List[str] = []
                for cid in active_ids:
                    if max_frames is not None and per_cam_counts[cid] >= max_frames:
                        exhausted.append(cid)
                        continue

                    stream = self.streams.get(cid)
                    if stream is None or not stream.is_open:
                        exhausted.append(cid)
                        continue

                    frame = stream.read_frame()
                    if frame is None:
                        exhausted.append(cid)
                        continue

                    per_cam_counts[cid] += 1
                    self.process_frame(frame)

                for cid in exhausted:
                    if cid in active_ids:
                        active_ids.remove(cid)
        finally:
            self.stop()

        return self.stats

    def __enter__(self) -> EdgePipeline:
        self.start()
        return self

    def __exit__(self, exc_type: Any, exc_val: Any, exc_tb: Any) -> None:
        self.stop()


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="margdarshak-edge-ai",
        description=(
            "MargDarshak Edge AI Live Camera, GPS & Cloud Sync Runner. "
            "Supports USB/DroidCam/Iriun smartphone cameras (index 0, 1), IP/RTSP streams, "
            "video files, Serial NMEA / Simulated Route GPS, and real-time Backend synchronization."
        ),
    )
    parser.add_argument(
        "--list-cameras",
        action="store_true",
        help="Probe and list available local USB / phone / laptop cameras (indices 0..4) and exit.",
    )
    parser.add_argument(
        "--device-id",
        default="BUS-102-EDGE-01",
        help="Edge unit device identifier (default: BUS-102-EDGE-01).",
    )
    parser.add_argument(
        "--bus-id",
        default="BUS-102",
        help="Bus vehicle identifier (default: BUS-102).",
    )
    parser.add_argument(
        "--camera-id",
        default="CAM-FRONT",
        help="Camera identifier for routing (default: CAM-FRONT).",
    )
    parser.add_argument(
        "--camera-source",
        default="0",
        help=(
            "Camera source: integer device index ('0', '1' for USB/DroidCam/Iriun phone camera), "
            "HTTP/RTSP stream URL ('http://192.168.1.5:4747/video'), video file path, or 'synthetic'."
        ),
    )
    parser.add_argument(
        "--droidcam",
        default=None,
        help=(
            "Connect directly to an Android phone running DroidCam: pass 'usb' (for USB ADB "
            "port-forward http://127.0.0.1:4747/video), phone IP ('192.168.1.5' or '192.168.42.129:4747'), "
            "or virtual webcam index ('0', '1'). Overrides --camera-source."
        ),
    )
    parser.add_argument(
        "--frame-skip",
        type=int,
        default=0,
        help="Number of frames to skip between processed frames (default: 0).",
    )
    parser.add_argument(
        "--max-frames",
        type=int,
        default=None,
        help="Optional maximum number of frames to process before exiting.",
    )
    parser.add_argument(
        "--road-model",
        default=str(_EDGE_ROOT / "models" / "pretrained" / "rdd2022-yolov8s.pt"),
        help="Path to Road Defect YOLO/ONNX model weights.",
    )
    parser.add_argument(
        "--traffic-model",
        default=str(_EDGE_ROOT / "models" / "pretrained" / "yolo11n.pt"),
        help="Path to Traffic & Safety YOLO/ONNX model weights.",
    )
    parser.add_argument(
        "--infra-model",
        default=None,
        help="Optional path to Infrastructure YOLO/ONNX model weights.",
    )
    parser.add_argument(
        "--demo-detections",
        action="store_true",
        help=(
            "Use live OpenCV pixel/contour detector (auto-enabled if .pt model weights "
            "are not found on disk) so live camera + GPS + Backend sync works immediately."
        ),
    )
    parser.add_argument(
        "--gps-mode",
        choices=["simulated", "serial", "file", "static", "none"],
        default="simulated",
        help="GPS input mode: 'simulated' (moving bus route), 'serial' (COM port), 'file' (NMEA file), 'static', or 'none'.",
    )
    parser.add_argument(
        "--gps-port",
        default="COM3",
        help="Serial port for NMEA GPS when --gps-mode=serial (default: COM3).",
    )
    parser.add_argument(
        "--gps-baud",
        type=int,
        default=9600,
        help="Baudrate for serial GPS (default: 9600).",
    )
    parser.add_argument(
        "--gps-file",
        default=str(_EDGE_ROOT / "gps" / "sample_route.nmea"),
        help="Path to NMEA track file when --gps-mode=file.",
    )
    parser.add_argument(
        "--outbox-db",
        default=str(_EDGE_ROOT / "data" / "edge_outbox.db"),
        help="Path to local SQLite outbox database file.",
    )
    parser.add_argument(
        "--backend-url",
        default="http://localhost:8000/api/v1",
        help="Central Backend API v1 base URL (default: http://localhost:8000/api/v1).",
    )
    parser.add_argument(
        "--no-sync",
        action="store_true",
        help="Disable automatic background sync to Central Backend (offline queue only).",
    )
    parser.add_argument(
        "--display",
        action="store_true",
        help="Open live OpenCV preview window with detection bounding boxes and GPS/Sync HUD.",
    )
    parser.add_argument(
        "--admin",
        action="store_true",
        default=True,
        help="Enable lightweight HTTP diagnostic admin panel (default: enabled on http://localhost:8088).",
    )
    parser.add_argument(
        "--no-admin",
        dest="admin",
        action="store_false",
        help="Disable the HTTP diagnostic admin panel.",
    )
    parser.add_argument(
        "--admin-port",
        type=int,
        default=8088,
        help="Port for Edge AI Admin Panel (default: 8088).",
    )
    parser.add_argument(
        "--admin-host",
        default="0.0.0.0",
        help="Host interface for Edge AI Admin Panel (default: 0.0.0.0).",
    )
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    """CLI entry point for MargDarshak Edge AI service."""
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.list_cameras:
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

    # Resolve camera source (--droidcam, 'synthetic', integer index, or file/URL)
    raw_source = str(args.camera_source).strip()
    capture_factory: Optional[Callable[[Any], Any]] = None
    if args.droidcam:
        resolved_source: Union[int, str] = normalize_droidcam_source(str(args.droidcam))
        logger.info("Configured Android DroidCam source: %s -> %s", args.droidcam, resolved_source)
    elif raw_source.lower() == "synthetic":
        resolved_source = 0
        capture_factory = make_synthetic_capture_factory(
            total_frames=args.max_frames or 30
        )
    elif raw_source.isdigit():
        resolved_source = int(raw_source)
    else:
        resolved_source = raw_source

    cam_cfg = CameraConfig(
        camera_id=args.camera_id,
        source=resolved_source,
        frame_skip=max(0, args.frame_skip),
        capture_factory=capture_factory,
    )

    # Resolve detector modules (use real YOLO/ONNX if weights exist, else fallback to live heuristic detector)
    detector_configs: List[DetectorModuleConfig] = []
    road_path = Path(args.road_model) if args.road_model else None
    traffic_path = Path(args.traffic_model) if args.traffic_model else None
    infra_path = Path(args.infra_model) if args.infra_model else None

    if not args.demo_detections and road_path and road_path.is_file():
        detector_configs.append(
            DetectorModuleConfig(
                module="road_defect",
                model_path=road_path,
                backend="onnx" if road_path.suffix.lower() == ".onnx" else "yolo",
                model_name="rdd2022-yolov8s",
            )
        )
    else:
        logger.info(
            "Using live OpenCV road defect detector (weights not found at %s or --demo-detections enabled)",
            road_path,
        )
        detector_configs.append(
            DetectorModuleConfig(
                module="road_defect",
                backend="demo",
                model_name="road-defect-live-cv",
            )
        )

    if not args.demo_detections and traffic_path and traffic_path.is_file():
        detector_configs.append(
            DetectorModuleConfig(
                module="traffic_safety",
                model_path=traffic_path,
                backend="onnx" if traffic_path.suffix.lower() == ".onnx" else "yolo",
                model_name="yolo11n-traffic",
            )
        )
    else:
        detector_configs.append(
            DetectorModuleConfig(
                module="traffic_safety",
                backend="demo",
                model_name="traffic-safety-live-cv",
            )
        )

    if infra_path and infra_path.is_file() and not args.demo_detections:
        detector_configs.append(
            DetectorModuleConfig(
                module="infrastructure",
                model_path=infra_path,
                backend="onnx" if infra_path.suffix.lower() == ".onnx" else "yolo",
                model_name="infrastructure-yolo",
            )
        )

    pipeline_cfg = PipelineConfig(
        device_id=args.device_id,
        bus_id=args.bus_id,
        cameras=[cam_cfg],
        detectors=detector_configs,
        gps=GPSConfig(
            mode=args.gps_mode,
            serial_port=args.gps_port,
            baudrate=args.gps_baud,
            file_path=args.gps_file,
        ),
        outbox=OutboxConfig(db_path=args.outbox_db),
        sync=SyncConfig(
            enabled=not args.no_sync,
            backend_base_url=args.backend_url,
            use_batch_endpoint=True,
        ),
        admin=AdminConfig(
            enabled=args.admin,
            host=args.admin_host,
            port=args.admin_port,
        ),
        max_frames_per_camera=args.max_frames,
        display=args.display,
    )

    pipeline = EdgePipeline(pipeline_cfg)
    stats = pipeline.run()
    logger.info(
        "EdgePipeline finished: frames=%d, detections=%d, events_generated=%d, "
        "enqueued=%d, synced=%d, heartbeats=%d, latest_gps=%s",
        stats.frames_processed,
        stats.detections_count,
        stats.events_generated,
        stats.events_enqueued,
        stats.events_synced,
        stats.heartbeats_sent,
        stats.latest_gps,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
