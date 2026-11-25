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
import sys
from dataclasses import dataclass, field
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
from nmea_parser import GPSReading
from outbox import SQLiteOutbox
from reader import BaseGPSReader, MockFileGPSReader, SerialGPSReader
from rules import DEFAULT_CLASS_RULES, EventRuleEngine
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

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class CameraConfig:
    """Configuration for a single camera or video-file stream."""

    camera_id: str
    source: VideoSource
    frame_skip: int = 0
    enabled: bool = True

    def __post_init__(self) -> None:
        if not self.camera_id or not self.camera_id.strip():
            raise ValueError("CameraConfig.camera_id cannot be empty")
        if self.frame_skip < 0:
            raise ValueError(f"frame_skip must be >= 0, got {self.frame_skip}")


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
            raise ValueError("conf_threshold must be in [0.0, 1.0]")
        if not (0.0 <= self.iou_threshold <= 1.0):
            raise ValueError("iou_threshold must be in [0.0, 1.0]")
        if self.imgsz <= 0:
            raise ValueError("imgsz must be > 0")
        if self.backend not in ("yolo", "onnx"):
            raise ValueError(f"Unsupported backend '{self.backend}'")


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
    road_segmentation: RoadSegmentationModuleConfig = field(
        default_factory=RoadSegmentationModuleConfig
    )
    alpr: ALPRConfig = field(default_factory=ALPRConfig)
    gps: GPSConfig = field(default_factory=GPSConfig)
    outbox: OutboxConfig = field(default_factory=OutboxConfig)
    tracker_config: TrackerConfig = field(default_factory=TrackerConfig)
    max_cycles: Optional[int] = None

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
    ) -> None:
        self.config = config
        self._injected_streams = streams
        self._injected_detectors = detectors
        self._injected_gps = gps_reader
        self._injected_outbox = outbox
        self._injected_alpr_pipeline = alpr_pipeline

        self._frame_router = frame_router or FrameRouter()
        self._tracker = tracker or MultiCameraTracker(config=config.tracker_config)
        self._event_builder = EventBuilder(
            device=DeviceInfo(device_id=config.device_id, bus_id=config.bus_id)
        )
        self._rule_engine = rule_engine or EventRuleEngine(event_builder=self._event_builder)

        self._streams: Dict[str, VideoStreamManager] = {}
        self._detectors: Dict[str, BaseDetector] = {}
        self._latest_detections: Dict[str, List[Detection]] = {}
        self._gps_reader: Optional[BaseGPSReader] = None
        self._outbox: Optional[SQLiteOutbox] = None
        self._frame_buffer: Optional[FrameRingBuffer] = frame_buffer
        self._trigger_controller: Optional[IncidentTriggerController] = trigger_controller
        self._alpr_pipeline: Optional[VigilantALPRPipeline] = alpr_pipeline

        self._running: bool = False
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

        self._running = True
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
        except Exception as exc:
            self.stats.outbox_errors += 1
            logger.error("Failed to enqueue event %s: %s", event.get("event_id"), exc)

    def _process_frame(self, frame: FrameData, location: Optional[LocationInfo]) -> None:
        if self._frame_buffer is not None:
            self._frame_buffer.push(frame)

        target_modules = self._frame_router.get_target_modules(frame.camera_id)
        frame_detections: List[Detection] = []

        for mod_name in target_modules:
            detector = self._detectors.get(mod_name)
            if detector is None or not detector.is_loaded:
                continue
            try:
                dets = detector.predict(frame)
                frame_detections.extend(dets)
            except Exception as exc:
                self.stats.detector_errors += 1
                logger.error(
                    "Detector '%s' error on camera '%s' frame %d: %s",
                    mod_name,
                    frame.camera_id,
                    frame.frame_number,
                    exc,
                )

        tracked_detections = self._tracker.update(frame.camera_id, frame_detections)
        self._latest_detections[frame.camera_id] = list(tracked_detections)

        emitted_events = self._rule_engine.evaluate(
            tracked_detections,
            location=location,
            frame_width=float(frame.width),
            frame_height=float(frame.height),
        )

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
                stream.release()
                continue

            if frame is None:
                stream.release()
                continue

            self._process_frame(frame, location=location)
            processed_in_cycle += 1
            self.stats.frames_processed += 1

        self.stats.cycles += 1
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

    return PipelineConfig(
        device_id=args.device_id,
        bus_id=args.bus_id,
        cameras=cameras,
        traffic_safety=traffic_cfg,
        road_defect=road_cfg,
        infrastructure=infra_cfg,
        gps=gps_cfg,
        outbox=OutboxConfig(db_path=args.outbox_db),
        max_cycles=args.max_cycles,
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
