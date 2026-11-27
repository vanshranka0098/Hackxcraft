"""
MargDarshak — Edge AI GPU & CPU Performance Benchmarking Utility

Benchmarks TrafficSafetyDetector (yolo11n.pt) and RoadDefectDetector
(rdd2022-yolov8s.pt) on CPU and CUDA, multi-camera EdgePipeline throughput
over synthetic OpenCV video streams, sustained-duration stability, and
synthetic downstream processing (Tracker -> EventRuleEngine -> SQLiteOutbox).

Note: Synthetic OpenCV video streams and synthetic detections measure pipeline
throughput and resource behavior, NOT real-world detection accuracy on CCTV footage.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

import numpy as np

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

from builder import DeviceInfo, EventBuilder
from common import cv2_compat as cv2
from common.bbox import BBox
from common.types import Detection
from inference.base_detector import BaseDetector, DetectorConfig
from inference.frame_router import FrameRouter
from inference.stream_manager import FrameData, VideoStreamManager
from main import (
    CameraConfig,
    EdgePipeline,
    OutboxConfig,
    PipelineConfig,
    RoadDefectDetector,
    TrafficSafetyDetector,
)
from outbox import SQLiteOutbox
from rules import EventRuleEngine, TrafficBehaviorConfig
from tracking.tracker import MultiCameraTracker

try:
    import psutil  # type: ignore[import-untyped]
except ImportError:
    psutil = None  # type: ignore[assignment]

try:
    import torch
except ImportError:
    torch = None  # type: ignore[assignment]


DEFAULT_YOLO11N_PATH = _EDGE_AI_ROOT / "models" / "pretrained" / "yolo11n.pt"
DEFAULT_RDD2022_PATH = _EDGE_AI_ROOT / "models" / "pretrained" / "rdd2022-yolov8s.pt"


def _get_cpu_rss_mb() -> Optional[float]:
    if psutil is None:
        return None
    try:
        return round(psutil.Process(os.getpid()).memory_info().rss / (1024.0 * 1024.0), 3)
    except Exception:
        return None


def _cuda_available() -> bool:
    return bool(torch is not None and torch.cuda.is_available())


def _cuda_sync(device: str) -> None:
    if device.startswith("cuda") and _cuda_available():
        torch.cuda.synchronize()


def _reset_cuda_peak_stats(device: str) -> None:
    if device.startswith("cuda") and _cuda_available():
        torch.cuda.reset_peak_memory_stats()


def _get_cuda_memory_mb(device: str) -> Dict[str, Optional[float]]:
    """
    Return PyTorch CUDA tensor memory metrics (NOT total system/driver VRAM).
    """
    if not (device.startswith("cuda") and _cuda_available()):
        return {
            "pytorch_peak_allocated_mb": None,
            "pytorch_allocated_mb": None,
            "pytorch_reserved_mb": None,
        }
    scale = 1024.0 * 1024.0
    return {
        "pytorch_peak_allocated_mb": round(torch.cuda.max_memory_allocated() / scale, 3),
        "pytorch_allocated_mb": round(torch.cuda.memory_allocated() / scale, 3),
        "pytorch_reserved_mb": round(torch.cuda.memory_reserved() / scale, 3),
    }


def _percentile(sorted_values: Sequence[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return float(sorted_values[0])
    k = (len(sorted_values) - 1) * (pct / 100.0)
    f = int(k)
    c = min(f + 1, len(sorted_values) - 1)
    if f == c:
        return float(sorted_values[f])
    return float(sorted_values[f] + (sorted_values[c] - sorted_values[f]) * (k - f))


def _summarize_latencies(latencies_ms: Sequence[float], total_duration_s: float) -> Dict[str, float]:
    ordered = sorted(latencies_ms)
    count = len(ordered)
    if count == 0:
        return {
            "mean_latency_ms": 0.0,
            "median_latency_ms": 0.0,
            "p95_latency_ms": 0.0,
            "min_latency_ms": 0.0,
            "max_latency_ms": 0.0,
            "fps": 0.0,
        }
    fps = (count / total_duration_s) if total_duration_s > 0.0 else 0.0
    return {
        "mean_latency_ms": round(statistics.fmean(ordered), 3),
        "median_latency_ms": round(statistics.median(ordered), 3),
        "p95_latency_ms": round(_percentile(ordered, 95.0), 3),
        "min_latency_ms": round(ordered[0], 3),
        "max_latency_ms": round(ordered[-1], 3),
        "fps": round(fps, 3),
    }


def collect_environment_info() -> Dict[str, Any]:
    """Collect hardware, OS, Python, and ML library versions."""
    cuda_ok = _cuda_available()
    cuda_name = torch.cuda.get_device_name(0) if cuda_ok else None
    total_vram_mb = None
    free_vram_mb = None
    if cuda_ok:
        try:
            props = torch.cuda.get_device_properties(0)
            total_vram_mb = round(props.total_memory / (1024.0 * 1024.0), 2)
            free_bytes, _ = torch.cuda.mem_get_info(0)
            free_vram_mb = round(free_bytes / (1024.0 * 1024.0), 2)
        except Exception:
            pass

    try:
        import ultralytics  # type: ignore[import-not-found]
        ultralytics_ver = getattr(ultralytics, "__version__", "unknown")
    except Exception:
        ultralytics_ver = "unavailable"

    return {
        "timestamp_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "cuda_available": cuda_ok,
        "cuda_device_name": cuda_name,
        "cuda_device_total_memory_mb": total_vram_mb,
        "cuda_device_free_memory_mb": free_vram_mb,
        "libraries": {
            "cv2": getattr(cv2, "__version__", "unknown"),
            "numpy": getattr(np, "__version__", "unknown"),
            "torch": getattr(torch, "__version__", "unavailable") if torch is not None else "unavailable",
            "ultralytics": ultralytics_ver,
            "psutil": getattr(psutil, "__version__", "unavailable") if psutil is not None else "unavailable",
        },
    }


def build_detector(
    model_key: str,
    model_path: Path,
    device: str,
) -> BaseDetector:
    """Instantiate the requested Edge AI detector without loading weights yet."""
    if device.startswith("cuda") and not _cuda_available():
        raise RuntimeError("CUDA device requested but torch.cuda.is_available() is False")

    if model_key == "yolo11n":
        return TrafficSafetyDetector(
            model_path=model_path,
            config=DetectorConfig(conf_threshold=0.25, iou_threshold=0.45, imgsz=640, device=device),
        )
    if model_key == "rdd2022":
        return RoadDefectDetector(
            model_path=model_path,
            config=DetectorConfig(conf_threshold=0.25, iou_threshold=0.45, imgsz=640, device=device),
        )
    raise ValueError(f"Unsupported model_key '{model_key}'; expected 'yolo11n' or 'rdd2022'")


def benchmark_single_model(
    model_key: str,
    model_path: Path,
    device: str,
    warmup_iters: int = 5,
    measured_iters: int = 30,
    repeats: int = 1,
    width: int = 640,
    height: int = 480,
    detector_factory: Optional[Callable[[str, Path, str], BaseDetector]] = None,
) -> Dict[str, Any]:
    """Benchmark a single detector on a single device, separating cold-start from warmed-up metrics."""
    if warmup_iters < 0 or measured_iters < 1 or repeats < 1:
        raise ValueError("warmup_iters >= 0, measured_iters >= 1, repeats >= 1 required")

    factory = detector_factory or build_detector
    rng = np.random.default_rng(42)
    frame_img = rng.integers(0, 255, (height, width, 3), dtype=np.uint8)
    frame = FrameData(image=frame_img, camera_id="CAM-BENCH", frame_number=0)

    run_results: List[Dict[str, Any]] = []
    for rep in range(repeats):
        detector = factory(model_key, model_path, device)
        cpu_before = _get_cpu_rss_mb()

        t_load_start = time.perf_counter()
        detector.load()
        _cuda_sync(device)
        load_time_ms = (time.perf_counter() - t_load_start) * 1000.0

        try:
            cold_start_ms: Optional[float] = None
            for w_idx in range(warmup_iters):
                _cuda_sync(device)
                t_w0 = time.perf_counter()
                detector.predict(frame)
                _cuda_sync(device)
                if w_idx == 0:
                    cold_start_ms = round((time.perf_counter() - t_w0) * 1000.0, 3)

            _reset_cuda_peak_stats(device)
            latencies_ms: List[float] = []
            t_bench_start = time.perf_counter()
            for _ in range(measured_iters):
                _cuda_sync(device)
                t0 = time.perf_counter()
                detector.predict(frame)
                _cuda_sync(device)
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            total_duration_s = time.perf_counter() - t_bench_start

            gpu_mem = _get_cuda_memory_mb(device)
            cpu_after = _get_cpu_rss_mb()
            cpu_delta = (
                round(cpu_after - cpu_before, 3)
                if cpu_after is not None and cpu_before is not None
                else None
            )
            stats = _summarize_latencies(latencies_ms, total_duration_s)
            run_results.append(
                {
                    "repeat": rep + 1,
                    "model_load_time_ms": round(load_time_ms, 3),
                    "cold_start_latency_ms": cold_start_ms,
                    "total_duration_s": round(total_duration_s, 4),
                    "cpu_rss_mb": cpu_after,
                    "cpu_rss_delta_mb": cpu_delta,
                    **gpu_mem,
                    **stats,
                }
            )
        finally:
            detector.unload()

    return {
        "model_key": model_key,
        "model_path": str(model_path),
        "device": device,
        "cuda_device_name": torch.cuda.get_device_name(0) if device.startswith("cuda") and _cuda_available() else None,
        "resolution": f"{width}x{height}",
        "warmup_iters": warmup_iters,
        "measured_iters": measured_iters,
        "repeats": repeats,
        "runs": run_results,
        "summary": {
            "mean_fps": round(statistics.fmean(r["fps"] for r in run_results), 3),
            "mean_latency_ms": round(statistics.fmean(r["mean_latency_ms"] for r in run_results), 3),
            "p95_latency_ms": round(statistics.fmean(r["p95_latency_ms"] for r in run_results), 3),
            "model_load_time_ms": round(statistics.fmean(r["model_load_time_ms"] for r in run_results), 3),
            "cold_start_latency_ms": run_results[0]["cold_start_latency_ms"],
        },
    }


def _write_synthetic_avi(path: Path, num_frames: int, width: int, height: int, fps: float = 30.0) -> None:
    fourcc = cv2.VideoWriter_fourcc(*"MJPG")  # type: ignore[attr-defined]
    writer = cv2.VideoWriter(str(path), fourcc, fps, (width, height))
    try:
        for i in range(num_frames):
            frame = np.full((height, width, 3), (i * 29) % 255, dtype=np.uint8)
            writer.write(frame)
    finally:
        writer.release()


def benchmark_multi_camera_pipeline(
    yolo_path: Path,
    rdd_path: Path,
    device: str,
    num_frames_per_cam: int = 30,
    warmup_iters: int = 3,
    width: int = 640,
    height: int = 480,
    detector_factory: Optional[Callable[[str, Path, str], BaseDetector]] = None,
) -> Dict[str, Any]:
    """
    Benchmark two simultaneous synthetic video streams (CAM-FRONT + CAM-REAR)
    through EdgePipeline with explicit detector warmup before measurement.
    """
    factory = detector_factory or build_detector
    with tempfile.TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        vid_front = tmp_dir / "front.avi"
        vid_rear = tmp_dir / "rear.avi"
        _write_synthetic_avi(vid_front, num_frames_per_cam, width, height)
        _write_synthetic_avi(vid_rear, num_frames_per_cam, width, height)

        ts_det = factory("yolo11n", yolo_path, device)
        rd_det = factory("rdd2022", rdd_path, device)

        per_cam_latencies: Dict[str, List[float]] = {"CAM-FRONT": [], "CAM-REAR": []}
        per_det_latencies: Dict[str, List[float]] = {"traffic_safety": [], "road_defect": []}
        per_cam_frames: Dict[str, int] = {"CAM-FRONT": 0, "CAM-REAR": 0}
        decode_latencies_ms: List[float] = []

        class _TimedStream(VideoStreamManager):
            def read_frame(self) -> Optional[FrameData]:
                t0 = time.perf_counter()
                frame = super().read_frame()
                if frame is not None:
                    decode_latencies_ms.append((time.perf_counter() - t0) * 1000.0)
                    per_cam_frames[self.camera_id] = per_cam_frames.get(self.camera_id, 0) + 1
                return frame

        class _TimedDetector(BaseDetector):
            def __init__(self, mod_name: str, inner: BaseDetector) -> None:
                super().__init__(inner.model_name, inner.model_version, inner.config)
                self._mod_name = mod_name
                self._inner = inner

            def load(self) -> None:
                self._inner.load()
                self._loaded = self._inner.is_loaded

            def unload(self) -> None:
                self._inner.unload()
                super().unload()

            def _predict_raw(self, image: np.ndarray, camera_id: str, timestamp: datetime):
                _cuda_sync(device)
                t0 = time.perf_counter()
                out = self._inner.predict(
                    FrameData(image=image, camera_id=camera_id, frame_number=0, timestamp=timestamp)
                )
                _cuda_sync(device)
                dt_ms = (time.perf_counter() - t0) * 1000.0
                per_cam_latencies.setdefault(camera_id, []).append(dt_ms)
                per_det_latencies.setdefault(self._mod_name, []).append(dt_ms)
                return out

        ts_wrapped = _TimedDetector("traffic_safety", ts_det)
        rd_wrapped = _TimedDetector("road_defect", rd_det)

        cfg = PipelineConfig(
            device_id="BUS-BENCH-01",
            bus_id="BUS-BENCH",
            cameras=(
                CameraConfig(camera_id="CAM-FRONT", source=vid_front),
                CameraConfig(camera_id="CAM-REAR", source=vid_rear),
            ),
            outbox=OutboxConfig(db_path=tmp_dir / "bench_outbox.db"),
        )
        pipeline = EdgePipeline(
            config=cfg,
            streams={
                "CAM-FRONT": _TimedStream(vid_front, "CAM-FRONT"),
                "CAM-REAR": _TimedStream(vid_rear, "CAM-REAR"),
            },
            frame_router=FrameRouter(
                routes={"CAM-FRONT": ["road_defect", "traffic_safety"], "CAM-REAR": ["traffic_safety"]}
            ),
            detectors={"traffic_safety": ts_wrapped, "road_defect": rd_wrapped},
        )

        t_setup_start = time.perf_counter()
        pipeline.start()
        try:
            # Explicit warmup of all loaded detectors BEFORE timed measurement
            warm_frame = FrameData(
                image=np.zeros((height, width, 3), dtype=np.uint8),
                camera_id="CAM-WARMUP",
                frame_number=0,
            )
            for _ in range(warmup_iters):
                _cuda_sync(device)
                ts_det.predict(warm_frame)
                rd_det.predict(warm_frame)
                _cuda_sync(device)
            setup_s = time.perf_counter() - t_setup_start

            _reset_cuda_peak_stats(device)
            t_proc_start = time.perf_counter()
            while pipeline.step() > 0:
                pass
            processing_duration_s = time.perf_counter() - t_proc_start
        finally:
            t_stop_start = time.perf_counter()
            pipeline.stop()
            teardown_s = time.perf_counter() - t_stop_start

        gpu_mem = _get_cuda_memory_mb(device)
        stats = pipeline.stats
        expected_total = num_frames_per_cam * 2
        frame_drops = max(0, expected_total - stats.frames_processed)
        combined_fps = round(stats.frames_processed / processing_duration_s, 3) if processing_duration_s > 0 else 0.0

        per_camera_report: Dict[str, Any] = {}
        for cam_id, lats in per_cam_latencies.items():
            f_cnt = per_cam_frames.get(cam_id, 0)
            cam_summary = _summarize_latencies(lats, processing_duration_s)
            per_camera_report[cam_id] = {
                "frames_processed": f_cnt,
                "inference_calls": len(lats),
                "fps": round(f_cnt / processing_duration_s, 3) if processing_duration_s > 0 else 0.0,
                "mean_inference_latency_ms": cam_summary["mean_latency_ms"],
                "p95_inference_latency_ms": cam_summary["p95_latency_ms"],
            }

        per_detector_report: Dict[str, Any] = {}
        for mod_name, lats in per_det_latencies.items():
            det_summary = _summarize_latencies(lats, processing_duration_s)
            per_detector_report[mod_name] = {
                "inference_calls": len(lats),
                "mean_latency_ms": det_summary["mean_latency_ms"],
                "p95_latency_ms": det_summary["p95_latency_ms"],
            }

        decode_summary = _summarize_latencies(decode_latencies_ms, processing_duration_s)
        return {
            "device": device,
            "execution_mode": "sequential_per_cycle_synthetic_video",
            "warmup_iters_per_model": warmup_iters,
            "resolution": f"{width}x{height}",
            "frames_per_camera_target": num_frames_per_cam,
            "total_frames_processed": stats.frames_processed,
            "frame_drops": frame_drops,
            "detector_errors": stats.detector_errors,
            "events_enqueued": stats.events_enqueued,
            "setup_duration_s": round(setup_s, 4),
            "processing_duration_s": round(processing_duration_s, 4),
            "teardown_duration_s": round(teardown_s, 4),
            "combined_fps": combined_fps,
            "video_decode_mean_ms": decode_summary["mean_latency_ms"],
            "per_camera": per_camera_report,
            "per_detector": per_detector_report,
            **gpu_mem,
            "cpu_rss_mb": _get_cpu_rss_mb(),
        }


def benchmark_sustained(
    model_key: str,
    model_path: Path,
    device: str,
    duration_seconds: float = 5.0,
    warmup_iters: int = 5,
    width: int = 640,
    height: int = 480,
    detector_factory: Optional[Callable[[str, Path, str], BaseDetector]] = None,
) -> Dict[str, Any]:
    """Run a sustained inference loop for `duration_seconds` to track memory and latency drift."""
    if duration_seconds <= 0.0:
        raise ValueError("duration_seconds must be > 0")

    factory = detector_factory or build_detector
    detector = factory(model_key, model_path, device)
    rng = np.random.default_rng(42)
    frame = FrameData(
        image=rng.integers(0, 255, (height, width, 3), dtype=np.uint8),
        camera_id="CAM-SUSTAINED",
        frame_number=0,
    )

    detector.load()
    try:
        for _ in range(warmup_iters):
            _cuda_sync(device)
            detector.predict(frame)
            _cuda_sync(device)
        _reset_cuda_peak_stats(device)

        cpu_start = _get_cpu_rss_mb()
        latencies_ms: List[float] = []
        errors = 0
        t_start = time.perf_counter()
        deadline = t_start + duration_seconds
        while time.perf_counter() < deadline:
            try:
                _cuda_sync(device)
                t0 = time.perf_counter()
                detector.predict(frame)
                _cuda_sync(device)
                latencies_ms.append((time.perf_counter() - t0) * 1000.0)
            except Exception:
                errors += 1
        elapsed = time.perf_counter() - t_start
        cpu_end = _get_cpu_rss_mb()
        gpu_mem = _get_cuda_memory_mb(device)

        split = max(1, len(latencies_ms) // 3)
        early = latencies_ms[:split]
        late = latencies_ms[-split:]
        early_mean = statistics.fmean(early) if early else 0.0
        late_mean = statistics.fmean(late) if late else 0.0
        early_p95 = _percentile(sorted(early), 95.0)
        late_p95 = _percentile(sorted(late), 95.0)

        return {
            "model_key": model_key,
            "device": device,
            "warmup_iters": warmup_iters,
            "target_duration_s": duration_seconds,
            "actual_duration_s": round(elapsed, 4),
            "frames_processed": len(latencies_ms),
            "errors": errors,
            **_summarize_latencies(latencies_ms, elapsed),
            "early_window": {"count": len(early), "mean_ms": round(early_mean, 3), "p95_ms": round(early_p95, 3)},
            "late_window": {"count": len(late), "mean_ms": round(late_mean, 3), "p95_ms": round(late_p95, 3)},
            "latency_drift_ms": round(late_mean - early_mean, 3),
            "cpu_rss_start_mb": cpu_start,
            "cpu_rss_end_mb": cpu_end,
            "cpu_memory_growth_mb": (
                round(cpu_end - cpu_start, 3) if cpu_start is not None and cpu_end is not None else None
            ),
            **gpu_mem,
        }
    finally:
        detector.unload()


def benchmark_synthetic_downstream(
    num_frames: int = 30,
    width: int = 640,
    height: int = 480,
) -> Dict[str, Any]:
    """
    Controlled benchmark of downstream processing (MultiCameraTracker ->
    EventRuleEngine -> EventBuilder -> SQLiteOutbox) using non-empty synthetic
    detections. Measures downstream CPU/SQLite cost only; NOT model accuracy.
    """
    if num_frames < 1:
        raise ValueError("num_frames must be >= 1")

    tracker = MultiCameraTracker()
    builder = EventBuilder(device=DeviceInfo(device_id="BUS-DOWNSTREAM", bus_id="BUS-DOWNSTREAM"))
    rule_engine = EventRuleEngine(
        event_builder=builder,
        traffic_config=TrafficBehaviorConfig(vehicle_count_window_seconds=2.0),
    )

    t0 = datetime(2026, 4, 1, 10, 0, 0, tzinfo=timezone.utc)
    tracker_ms: List[float] = []
    rules_ms: List[float] = []
    outbox_ms: List[float] = []
    events_enqueued = 0

    with tempfile.TemporaryDirectory() as tmp:
        with SQLiteOutbox(Path(tmp) / "downstream_bench.db") as outbox:
            t_total_start = time.perf_counter()
            for idx in range(num_frames):
                ts = t0 + timedelta(milliseconds=idx * 100)
                shift = (idx % 10) * 0.01
                raw_dets = [
                    Detection(2, "car", 0.90, BBox(0.10 + shift, 0.20, 0.25 + shift, 0.35), "CAM-FRONT", ts),
                    Detection(0, "pedestrian", 0.88, BBox(0.60, 0.40, 0.68, 0.65), "CAM-FRONT", ts),
                    Detection(3, "pothole", 0.92, BBox(0.30, 0.60, 0.55, 0.85), "CAM-FRONT", ts),
                ]

                t_a = time.perf_counter()
                tracked = tracker.update("CAM-FRONT", raw_dets)
                t_b = time.perf_counter()
                events = rule_engine.evaluate(
                    tracked,
                    frame_width=float(width),
                    frame_height=float(height),
                    camera_id="CAM-FRONT",
                    frame_time=ts,
                )
                t_c = time.perf_counter()
                for ev in events:
                    if outbox.enqueue(ev, validate=True):
                        events_enqueued += 1
                t_d = time.perf_counter()

                tracker_ms.append((t_b - t_a) * 1000.0)
                rules_ms.append((t_c - t_b) * 1000.0)
                outbox_ms.append((t_d - t_c) * 1000.0)
            total_s = time.perf_counter() - t_total_start

    return {
        "synthetic_detections": True,
        "frames_evaluated": num_frames,
        "events_enqueued": events_enqueued,
        "total_duration_s": round(total_s, 4),
        "downstream_fps": round(num_frames / total_s, 3) if total_s > 0 else 0.0,
        "tracker_mean_ms": round(statistics.fmean(tracker_ms), 4),
        "rules_and_builder_mean_ms": round(statistics.fmean(rules_ms), 4),
        "outbox_enqueue_mean_ms": round(statistics.fmean(outbox_ms), 4),
    }


def format_terminal_summary(report: Dict[str, Any]) -> str:
    """Format a concise human-readable summary of benchmark results."""
    env = report["environment"]
    lines = [
        "=== MargDarshak Edge AI Benchmark Summary ===",
        f"Timestamp : {env['timestamp_utc']}",
        f"Hardware  : CPUs={env['cpu_count']}, CUDA={env['cuda_available']} ({env['cuda_device_name']}, total_vram={env.get('cuda_device_total_memory_mb')}MB)",
        f"Libraries : torch={env['libraries']['torch']}, ultralytics={env['libraries']['ultralytics']}, cv2={env['libraries']['cv2']}",
    ]
    for item in report.get("single_model_benchmarks", []):
        s = item["summary"]
        run0 = item["runs"][0]
        vram = f", pytorch_peak_alloc={run0['pytorch_peak_allocated_mb']}MB" if run0.get("pytorch_peak_allocated_mb") is not None else ""
        lines.append(
            f"[{item['model_key']} | {item['device']}] load={s['model_load_time_ms']}ms, "
            f"cold={s.get('cold_start_latency_ms')}ms, mean={s['mean_latency_ms']}ms, p95={s['p95_latency_ms']}ms, fps={s['mean_fps']}{vram}"
        )
    if report.get("multi_camera_benchmark"):
        mc = report["multi_camera_benchmark"]
        lines.append(
            f"[multi-camera | {mc['device']}] frames={mc['total_frames_processed']}, "
            f"drops={mc['frame_drops']}, combined_fps={mc['combined_fps']}, "
            f"decode={mc['video_decode_mean_ms']}ms, pytorch_peak_alloc={mc.get('pytorch_peak_allocated_mb')}MB"
        )
    if report.get("sustained_benchmark"):
        sb = report["sustained_benchmark"]
        lines.append(
            f"[sustained | {sb['model_key']} | {sb['device']}] frames={sb['frames_processed']}, "
            f"fps={sb['fps']}, drift={sb['latency_drift_ms']}ms, cpu_growth={sb['cpu_memory_growth_mb']}MB"
        )
    if report.get("synthetic_downstream_benchmark"):
        ds = report["synthetic_downstream_benchmark"]
        lines.append(
            f"[downstream-synthetic] frames={ds['frames_evaluated']}, events={ds['events_enqueued']}, "
            f"fps={ds['downstream_fps']}, tracker={ds['tracker_mean_ms']}ms, rules={ds['rules_and_builder_mean_ms']}ms, outbox={ds['outbox_enqueue_mean_ms']}ms"
        )
    return "\n".join(lines)


def build_arg_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="MargDarshak Edge AI Performance Benchmark")
    parser.add_argument("--models", nargs="+", choices=("yolo11n", "rdd2022"), default=["yolo11n", "rdd2022"])
    parser.add_argument("--devices", nargs="+", choices=("cpu", "cuda"), default=["cpu"])
    parser.add_argument("--yolo-model", default=str(DEFAULT_YOLO11N_PATH))
    parser.add_argument("--rdd-model", default=str(DEFAULT_RDD2022_PATH))
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--iterations", type=int, default=30)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=480)
    parser.add_argument("--multi-camera", action="store_true", help="Run 2-camera synthetic video benchmark")
    parser.add_argument("--multi-camera-frames", type=int, default=20)
    parser.add_argument("--sustained-seconds", type=float, default=0.0, help="Run sustained benchmark for N seconds (>0)")
    parser.add_argument("--downstream-bench", action="store_true", help="Benchmark synthetic downstream Tracker->Rules->Outbox")
    parser.add_argument("--downstream-frames", type=int, default=30)
    parser.add_argument("--output-json", default=None, help="Optional path to write JSON benchmark report")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_arg_parser().parse_args(list(argv) if argv is not None else None)
    model_paths = {"yolo11n": Path(args.yolo_model), "rdd2022": Path(args.rdd_model)}

    report: Dict[str, Any] = {
        "environment": collect_environment_info(),
        "benchmark_config": {
            "models": list(args.models),
            "devices": list(args.devices),
            "warmup": args.warmup,
            "iterations": args.iterations,
            "repeats": args.repeats,
            "resolution": f"{args.width}x{args.height}",
            "multi_camera": args.multi_camera,
            "multi_camera_frames": args.multi_camera_frames,
            "sustained_seconds": args.sustained_seconds,
            "downstream_bench": args.downstream_bench,
            "downstream_frames": args.downstream_frames,
        },
        "disclaimer": "Synthetic frames/videos/detections measure throughput and resource behavior, not real-world CCTV detection accuracy.",
        "single_model_benchmarks": [],
        "multi_camera_benchmark": None,
        "sustained_benchmark": None,
        "synthetic_downstream_benchmark": None,
    }

    for dev in args.devices:
        for mk in args.models:
            report["single_model_benchmarks"].append(
                benchmark_single_model(
                    model_key=mk,
                    model_path=model_paths[mk],
                    device=dev,
                    warmup_iters=args.warmup,
                    measured_iters=args.iterations,
                    repeats=args.repeats,
                    width=args.width,
                    height=args.height,
                )
            )

    primary_dev = "cuda" if "cuda" in args.devices else args.devices[0]
    if args.multi_camera:
        report["multi_camera_benchmark"] = benchmark_multi_camera_pipeline(
            yolo_path=model_paths["yolo11n"],
            rdd_path=model_paths["rdd2022"],
            device=primary_dev,
            num_frames_per_cam=args.multi_camera_frames,
            warmup_iters=args.warmup,
            width=args.width,
            height=args.height,
        )

    if args.sustained_seconds > 0.0:
        report["sustained_benchmark"] = benchmark_sustained(
            model_key=args.models[0],
            model_path=model_paths[args.models[0]],
            device=primary_dev,
            duration_seconds=args.sustained_seconds,
            warmup_iters=args.warmup,
            width=args.width,
            height=args.height,
        )

    if args.downstream_bench:
        report["synthetic_downstream_benchmark"] = benchmark_synthetic_downstream(
            num_frames=args.downstream_frames,
            width=args.width,
            height=args.height,
        )

    print(format_terminal_summary(report))
    if args.output_json:
        out_path = Path(args.output_json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
        print(f"Wrote JSON report to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
