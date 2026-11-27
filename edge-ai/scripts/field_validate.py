"""
MargDarshak — Edge AI Field Validation & Acceptance Runner

Runs the existing `EdgePipeline` against a recorded CCTV/dashcam video or live
camera/RTSP source, captures `EdgeHealthMonitor` metrics, outbox state, warnings,
errors, and stream interruptions, and outputs a structured JSON + terminal report.

Note: Does not compute accuracy/precision/recall without ground-truth labels.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

_EDGE_AI_ROOT = Path(__file__).resolve().parent.parent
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

from inference.base_detector import BaseDetector
from inference.frame_router import FrameRouter
from inference.stream_manager import VideoStreamManager
from main import (
    CameraConfig,
    DetectorModuleConfig,
    EdgePipeline,
    OutboxConfig,
    PipelineConfig,
    _resolve_cli_backend,
)
from monitoring import EdgeHealthMonitor, MonitoringConfig, sanitize_error_message


class _LogCaptureHandler(logging.Handler):
    """Captures WARNING and ERROR log records safely without secrets."""

    def __init__(self) -> None:
        super().__init__(level=logging.WARNING)
        self.warnings: List[str] = []
        self.errors: List[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        msg = sanitize_error_message(self.format(record)) or ""
        if record.levelno >= logging.ERROR:
            self.errors.append(msg)
        elif record.levelno >= logging.WARNING:
            self.warnings.append(msg)


def run_field_validation(
    source: Any,
    camera_id: str = "CAM-FRONT",
    traffic_model: Optional[Path] = None,
    road_model: Optional[Path] = None,
    device: str = "auto",
    conf_threshold: Optional[float] = None,
    frame_skip: int = 0,
    use_video_timestamps: bool = True,
    pace_to_fps: bool = False,
    reconnect: bool = False,
    max_cycles: Optional[int] = None,
    outbox_db: Path = Path("./field_validation_outbox.db"),
    min_fps: Optional[float] = None,
    max_detector_errors: int = 0,
    max_outbox_errors: int = 0,
    synthetic_test_input: bool = False,
    injected_detectors: Optional[Dict[str, BaseDetector]] = None,
    injected_streams: Optional[Dict[str, VideoStreamManager]] = None,
) -> Dict[str, Any]:
    """
    Execute `EdgePipeline` with `EdgeHealthMonitor` on a video/camera source
    and return a structured field-validation report.
    """
    is_live = isinstance(source, int) or (isinstance(source, str) and "://" in source)
    source_type = "live_camera" if is_live else "recorded_video"

    capture_handler = _LogCaptureHandler()
    capture_handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root_logger = logging.getLogger()
    root_logger.addHandler(capture_handler)

    monitor = EdgeHealthMonitor(
        MonitoringConfig(
            enabled=True,
            report_interval_seconds=60.0,
            outbox_refresh_interval_seconds=0.5,
        )
    )

    required_modules: List[str] = []
    if traffic_model is not None or (injected_detectors and "traffic_safety" in injected_detectors):
        required_modules.append("traffic_safety")
    if road_model is not None or (injected_detectors and "road_defect" in injected_detectors):
        required_modules.append("road_defect")

    ts_conf = conf_threshold if conf_threshold is not None else 0.65
    rd_conf = conf_threshold if conf_threshold is not None else 0.25

    cfg = PipelineConfig(
        device_id="BUS-FIELD-VAL-01",
        bus_id="BUS-FIELD-VAL",
        cameras=(
            CameraConfig(
                camera_id=camera_id,
                source=source,
                frame_skip=frame_skip,
                reconnect=reconnect if is_live else False,
                use_video_timestamps=use_video_timestamps if not is_live else False,
                pace_to_fps=pace_to_fps if not is_live else False,
            ),
        ),
        traffic_safety=DetectorModuleConfig(
            enabled=traffic_model is not None,
            model_path=traffic_model,
            backend=_resolve_cli_backend(str(traffic_model) if traffic_model else None, "auto"),
            conf_threshold=ts_conf,
            device=device,
        ),
        road_defect=DetectorModuleConfig(
            enabled=road_model is not None,
            model_path=road_model,
            backend=_resolve_cli_backend(str(road_model) if road_model else None, "auto"),
            conf_threshold=rd_conf,
            device=device,
        ),
        infrastructure=DetectorModuleConfig(enabled=False),
        outbox=OutboxConfig(db_path=outbox_db),
        monitoring=monitor.config,
        max_cycles=max_cycles,
    )

    frame_router = FrameRouter(routes={camera_id: tuple(required_modules)}) if required_modules else None
    pipeline = EdgePipeline(
        config=cfg,
        streams=injected_streams,
        frame_router=frame_router,
        detectors=injected_detectors,
        monitor=monitor,
    )

    source_fps: Optional[float] = None
    resolution: Optional[List[int]] = None
    snapshot: Optional[Dict[str, Any]] = None
    startup_ok = False
    shutdown_ok = False
    processing_duration_s = 0.0
    fatal_error: Optional[str] = None

    try:
        pipeline.start()
        missing = [m for m in required_modules if m not in pipeline.active_detectors]
        active_cams = pipeline.active_cameras
        startup_ok = (len(missing) == 0) and (camera_id in active_cams)

        stream_obj = pipeline._streams.get(camera_id)
        if stream_obj is not None:
            source_fps = stream_obj.stream_fps
            if stream_obj.resolution is not None:
                resolution = [stream_obj.resolution[0], stream_obj.resolution[1]]

        if startup_ok:
            t0 = time.perf_counter()
            pipeline.run()
            processing_duration_s = time.perf_counter() - t0

        snapshot = pipeline.get_health_snapshot()
    except Exception as exc:
        fatal_error = sanitize_error_message(str(exc))
    finally:
        try:
            pipeline.stop()
            shutdown_ok = (not pipeline.is_running) and (pipeline._outbox is None)
        except Exception as exc:
            capture_handler.errors.append(f"Shutdown error: {exc}")
        root_logger.removeHandler(capture_handler)

    stats = pipeline.stats
    cam_snap = (snapshot or {}).get("cameras", {}).get(camera_id, {})
    effective_fps = (
        round(stats.frames_processed / processing_duration_s, 3)
        if processing_duration_s > 0.0 and stats.frames_processed > 0
        else 0.0
    )

    unexpected_stream_errors = [
        w for w in (capture_handler.warnings + capture_handler.errors)
        if "Stream read error" in w or "Stream read failed" in w
    ]
    monitor_health_status = (snapshot or {}).get("health_status", "UNKNOWN")
    if source_type == "recorded_video":
        if not startup_ok or fatal_error is not None or stats.frames_processed == 0:
            final_status = "FAILED"
        elif unexpected_stream_errors:
            final_status = "DEGRADED"
        else:
            final_status = "COMPLETED"
    else:
        final_status = monitor_health_status

    acceptance_checks = {
        "startup_and_model_loading": "PASS" if startup_ok and fatal_error is None else "FAIL",
        "video_decoding_and_frames": "PASS" if stats.frames_processed > 0 else "FAIL",
        "no_unexpected_stream_errors": "PASS" if not unexpected_stream_errors else "FAIL",
        "error_limits": (
            "PASS"
            if stats.detector_errors <= max_detector_errors and stats.outbox_errors <= max_outbox_errors
            else "FAIL"
        ),
        "outbox_snapshot_available": (
            "PASS" if (snapshot or {}).get("storage", {}).get("outbox_available") else "FAIL"
        ),
        "graceful_shutdown": "PASS" if shutdown_ok else "FAIL",
    }
    if min_fps is not None:
        acceptance_checks["effective_fps_threshold"] = "PASS" if effective_fps >= min_fps else "FAIL"

    overall_passed = all(v == "PASS" for v in acceptance_checks.values())
    detections_total = (snapshot or {}).get("detections", {}).get("total", 0)
    events_generated = (snapshot or {}).get("events", {}).get("generated", 0)

    return {
        "metadata": {
            "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
            "source_type": source_type,
            "source": str(source),
            "camera_id": camera_id,
            "synthetic_test_input": synthetic_test_input,
            "original_video_preserved": True,
        },
        "configuration": {
            "device": device,
            "traffic_model": str(traffic_model) if traffic_model else None,
            "road_model": str(road_model) if road_model else None,
            "conf_threshold": conf_threshold,
            "frame_skip": frame_skip,
            "use_video_timestamps": use_video_timestamps,
            "pace_to_fps": pace_to_fps,
            "outbox_db": str(outbox_db),
            "acceptance_thresholds": {
                "min_fps": min_fps,
                "max_detector_errors": max_detector_errors,
                "max_outbox_errors": max_outbox_errors,
            },
        },
        "measured_results": {
            "resolution": resolution or cam_snap.get("resolution"),
            "source_fps": source_fps,
            "frames_received": cam_snap.get("frames_received", 0),
            "frames_processed": stats.frames_processed,
            "frames_skipped": cam_snap.get("frames_skipped", 0),
            "processing_duration_s": round(processing_duration_s, 4),
            "effective_fps": effective_fps,
            "per_detector": (snapshot or {}).get("detectors", {}),
            "detections_total": detections_total,
            "detections_by_class": (snapshot or {}).get("detections", {}).get("by_class", {}),
            "events_generated": events_generated,
            "events_enqueued": stats.events_enqueued,
            "outbox_counts_by_state": (snapshot or {}).get("storage", {}).get("counts_by_state"),
            "final_status": final_status,
            "monitor_health_status": monitor_health_status,
            "health_reasons": (snapshot or {}).get("reasons", []),
        },
        "unmeasured_metrics": [
            "precision_recall_map (requires ground-truth annotations)",
            "false_positive_false_negative_rates (requires ground-truth annotations)",
            "physical_defect_dimensions (requires camera calibration)",
        ],
        "warnings_and_errors": {
            "fatal_error": fatal_error,
            "detector_errors": stats.detector_errors,
            "outbox_errors": stats.outbox_errors,
            "unexpected_stream_errors": unexpected_stream_errors,
            "reconnect_attempts": cam_snap.get("reconnect_attempts", 0),
            "consecutive_read_failures": cam_snap.get("consecutive_read_failures", 0),
            "warnings": capture_handler.warnings,
            "errors": capture_handler.errors,
        },
        "acceptance_evaluation": {
            "passed": overall_passed,
            "functional_execution": {
                "passed": overall_passed,
                "checks": acceptance_checks,
            },
            "detection_quality": {
                "status": "UNVERIFIED",
                "detections_total": detections_total,
                "reason": "Requires labelled ground-truth annotations; zero or non-zero detections do not prove accuracy, precision, recall, mAP, FP, or FN.",
            },
            "event_quality": {
                "status": "UNVERIFIED",
                "events_generated": events_generated,
                "reason": "Requires expected-event annotations or manual review; zero or non-zero events do not prove event correctness or usefulness.",
            },
        },
    }


def format_validation_summary(report: Dict[str, Any]) -> str:
    m = report["measured_results"]
    a = report["acceptance_evaluation"]
    lines = [
        "=== MargDarshak Edge AI Field Validation Summary ===",
        f"Source     : {report['metadata']['source']} ({report['metadata']['source_type']}, synthetic={report['metadata']['synthetic_test_input']})",
        f"Resolution : {m['resolution']} | Source FPS: {m['source_fps']}",
        f"Frames     : processed={m['frames_processed']}, received={m['frames_received']}, skipped={m['frames_skipped']}",
        f"Throughput : {m['effective_fps']} FPS ({m['processing_duration_s']}s)",
        f"Detections : {m['detections_total']} ({m['detections_by_class']})",
        f"Events     : generated={m['events_generated']}, enqueued={m['events_enqueued']}",
        f"Outbox     : {m['outbox_counts_by_state']}",
        f"Status     : {m['final_status']} (monitor={m['monitor_health_status']})",
        f"Functional : {'PASS' if a['functional_execution']['passed'] else 'FAIL'} -> {a['functional_execution']['checks']}",
        f"Quality    : detection={a['detection_quality']['status']}, event={a['event_quality']['status']}",
    ]
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MargDarshak Edge AI Field Validation Runner")
    grp = parser.add_mutually_exclusive_group(required=True)
    grp.add_argument("--video", default=None, help="Path to recorded CCTV/dashcam video")
    grp.add_argument("--camera", type=int, default=None, help="Live camera device index")
    grp.add_argument("--rtsp", default=None, help="Live RTSP stream URL")
    parser.add_argument("--camera-id", default="CAM-FRONT")
    parser.add_argument("--traffic-model", default=None)
    parser.add_argument("--road-model", default=None)
    parser.add_argument("--device", default="auto")
    parser.add_argument("--conf-threshold", type=float, default=None)
    parser.add_argument("--frame-skip", type=int, default=0)
    parser.add_argument("--use-video-timestamps", action="store_true", default=True)
    parser.add_argument("--pace-to-fps", action="store_true", default=False)
    parser.add_argument("--reconnect", action="store_true", default=False)
    parser.add_argument("--max-cycles", type=int, default=None)
    parser.add_argument("--outbox-db", default="./field_validation_outbox.db")
    parser.add_argument("--min-fps", type=float, default=None)
    parser.add_argument("--max-detector-errors", type=int, default=0)
    parser.add_argument("--max-outbox-errors", type=int, default=0)
    parser.add_argument("--synthetic-label", action="store_true", default=False)
    parser.add_argument("--output-json", default=None)
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    args = build_arg_parser().parse_args(list(argv) if argv is not None else None)
    source: Any = args.video if args.video is not None else (args.camera if args.camera is not None else args.rtsp)

    report = run_field_validation(
        source=source,
        camera_id=args.camera_id,
        traffic_model=Path(args.traffic_model) if args.traffic_model else None,
        road_model=Path(args.road_model) if args.road_model else None,
        device=args.device,
        conf_threshold=args.conf_threshold,
        frame_skip=args.frame_skip,
        use_video_timestamps=args.use_video_timestamps,
        pace_to_fps=args.pace_to_fps,
        reconnect=args.reconnect,
        max_cycles=args.max_cycles,
        outbox_db=Path(args.outbox_db),
        min_fps=args.min_fps,
        max_detector_errors=args.max_detector_errors,
        max_outbox_errors=args.max_outbox_errors,
        synthetic_test_input=args.synthetic_label,
    )

    print(format_validation_summary(report))
    if args.output_json:
        out_p = Path(args.output_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Wrote field validation JSON report to {out_p}")

    return 0 if report["acceptance_evaluation"]["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
