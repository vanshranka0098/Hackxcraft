"""Benchmark Sequential vs Parallel 3-model inference + accuracy regression + E2E outbox check."""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np
import psutil
import torch

ROOT = Path(__file__).resolve().parent
EDGE_AI_ROOT = ROOT.parent.parent
CONS_ROOT = EDGE_AI_ROOT / "experiments" / "team-model-consolidation"

for _p in (
    EDGE_AI_ROOT,
    EDGE_AI_ROOT / "event-generator",
    EDGE_AI_ROOT / "storage",
    CONS_ROOT / "code" / "waterlogging",
    ROOT,
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from builder import DeviceInfo, EventBuilder, LocationInfo  # noqa: E402
from classifier import WaterloggingClassifierDetector  # noqa: E402
from inference.base_detector import DetectorConfig  # noqa: E402
from inference.stream_manager import FrameData  # noqa: E402
from outbox import SQLiteOutbox  # noqa: E402
from parallel_runner import CombinedFrameOutput, ParallelEdgeRunner, SequentialEdgeRunner  # noqa: E402
from rules import EventRuleEngine  # noqa: E402
from tracking.tracker import MultiCameraTracker  # noqa: E402


def _load_mod(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


_rd_mod = _load_mod("bench_rd", EDGE_AI_ROOT / "models" / "road-defects" / "detector.py")
_ts_mod = _load_mod("bench_ts", EDGE_AI_ROOT / "models" / "traffic-safety" / "detector.py")
RoadDefectDetector = _rd_mod.RoadDefectDetector
TrafficSafetyDetector = _ts_mod.TrafficSafetyDetector

FEATURE_JEET = Path(r"C:\Users\jeetv\.gemini\antigravity\worktrees\MargDarshak\feature_jeet")
IRDID_IMGS = FEATURE_JEET / "datasets" / "waterlogging-eval" / "irdid_test" / "images"
PHASE3_IMGS = FEATURE_JEET / "datasets" / "indian-road-audit" / "phase3_validation" / "images"
OUT_JSON = ROOT / "seq_vs_parallel_results.json"


def summarize_latencies(latencies_ms: List[float], wall_total_s: float) -> Dict[str, Any]:
    arr = np.array(latencies_ms, dtype=np.float64)
    return {
        "frames": len(latencies_ms),
        "mean_ms": round(float(np.mean(arr)), 2),
        "p50_ms": round(float(np.percentile(arr, 50)), 2),
        "p95_ms": round(float(np.percentile(arr, 95)), 2),
        "p99_ms": round(float(np.percentile(arr, 99)), 2),
        "min_ms": round(float(np.min(arr)), 2),
        "max_ms": round(float(np.max(arr)), 2),
        "fps": round(len(latencies_ms) / wall_total_s, 2) if wall_total_s > 0 else 0.0,
    }


def load_frames(count_per_source: int = 15) -> List[FrameData]:
    paths = sorted(IRDID_IMGS.glob("*.*"))[:count_per_source] + sorted(PHASE3_IMGS.glob("*.*"))[:count_per_source]
    base_ts = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)
    frames: List[FrameData] = []
    for idx, p in enumerate(paths):
        img = cv2.imread(str(p))
        if img is not None:
            frames.append(
                FrameData(
                    camera_id="CAM-BENCH",
                    frame_number=idx + 1,
                    timestamp=base_ts + timedelta(milliseconds=100 * idx),
                    image=img,
                )
            )
    return frames


def compare_outputs(seq_outs: List[CombinedFrameOutput], par_outs: List[CombinedFrameOutput]) -> Dict[str, Any]:
    max_conf_diff = 0.0
    max_bbox_diff = 0.0
    mismatched_frames = 0
    total_dets_seq = 0
    total_dets_par = 0
    for s, p in zip(seq_outs, par_outs):
        if s.frame_id != p.frame_id or s.timestamp != p.timestamp:
            mismatched_frames += 1
            continue
        for mname in s.results_by_model:
            sd = s.results_by_model[mname].detections
            pd = p.results_by_model[mname].detections
            total_dets_seq += len(sd)
            total_dets_par += len(pd)
            if len(sd) != len(pd):
                mismatched_frames += 1
                continue
            for a, b in zip(sd, pd):
                if a.class_name != b.class_name or a.class_id != b.class_id:
                    mismatched_frames += 1
                max_conf_diff = max(max_conf_diff, abs(float(a.confidence) - float(b.confidence)))
                ab = [a.bounding_box.x1, a.bounding_box.y1, a.bounding_box.x2, a.bounding_box.y2]
                bb = [b.bounding_box.x1, b.bounding_box.y1, b.bounding_box.x2, b.bounding_box.y2]
                max_bbox_diff = max(max_bbox_diff, max(abs(x - y) for x, y in zip(ab, bb)))
    return {
        "frames_compared": len(seq_outs),
        "mismatched_frames": mismatched_frames,
        "total_detections_seq": total_dets_seq,
        "total_detections_par": total_dets_par,
        "max_abs_conf_diff": round(max_conf_diff, 6),
        "max_abs_bbox_diff": round(max_bbox_diff, 4),
        "exact_match": mismatched_frames == 0 and max_conf_diff < 1e-4 and max_bbox_diff < 1e-2,
    }


def main() -> None:
    proc = psutil.Process(os.getpid())
    frames = load_frames(15)

    detectors = {
        "waterlogging": WaterloggingClassifierDetector(
            model_path=CONS_ROOT / "models" / "waterlogging" / "waterlogging-cls-best.pt",
            config=DetectorConfig(conf_threshold=0.40, imgsz=224, device="cuda:0"),
        ),
        "road_defect": RoadDefectDetector(
            model_path=CONS_ROOT / "models" / "road-damage" / "rdd2022-yolov8s-p2-E.pt",
            config=DetectorConfig(conf_threshold=0.25, imgsz=640, device="cuda:0"),
        ),
        "traffic_safety": TrafficSafetyDetector(
            model_path=CONS_ROOT / "models" / "traffic-safety" / "yolo11n.pt",
            config=DetectorConfig(conf_threshold=0.25, imgsz=640, device="cuda:0"),
        ),
    }
    for det in detectors.values():
        det.load()

    # Warmup
    seq_runner = SequentialEdgeRunner(detectors)
    for f in frames[:5]:
        seq_runner.process_frame(f)
    torch.cuda.synchronize()

    # 1. Sequential Benchmark
    torch.cuda.reset_peak_memory_stats()
    seq_outs: List[CombinedFrameOutput] = []
    t0 = time.perf_counter()
    for f in frames:
        seq_outs.append(seq_runner.process_frame(f))
    torch.cuda.synchronize()
    seq_wall_s = time.perf_counter() - t0
    seq_stats = summarize_latencies([o.total_wall_ms for o in seq_outs], seq_wall_s)
    seq_stats["peak_alloc_mb"] = round(torch.cuda.max_memory_allocated() / (1024 ** 2), 2)
    seq_stats["peak_res_mb"] = round(torch.cuda.max_memory_reserved() / (1024 ** 2), 2)
    seq_stats["cpu_rss_mb"] = round(proc.memory_info().rss / (1024 ** 2), 2)
    seq_stats["per_model_mean_ms"] = {
        m: round(float(np.mean([o.results_by_model[m].inference_ms for o in seq_outs])), 2)
        for m in detectors
    }

    # 2. Parallel Benchmark (with CUDA streams)
    torch.cuda.reset_peak_memory_stats()
    with ParallelEdgeRunner(detectors, queue_maxsize=8, use_cuda_streams=True) as par_runner:
        # Warmup threads
        for f in frames[:3]:
            par_runner.process_frame(f)
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        t0 = time.perf_counter()
        par_outs = par_runner.process_batch(frames)
        torch.cuda.synchronize()
        par_wall_s = time.perf_counter() - t0
        w_metrics = par_runner.get_worker_metrics()

    par_stats = summarize_latencies([o.total_wall_ms for o in par_outs], par_wall_s)
    par_stats["peak_alloc_mb"] = round(torch.cuda.max_memory_allocated() / (1024 ** 2), 2)
    par_stats["peak_res_mb"] = round(torch.cuda.max_memory_reserved() / (1024 ** 2), 2)
    par_stats["cpu_rss_mb"] = round(proc.memory_info().rss / (1024 ** 2), 2)
    par_stats["per_model_mean_ms"] = {
        m: round(float(np.mean([o.results_by_model[m].inference_ms for o in par_outs])), 2)
        for m in detectors
    }
    par_stats["per_model_queue_wait_ms"] = {
        m: round(float(np.mean([o.results_by_model[m].queue_wait_ms for o in par_outs])), 2)
        for m in detectors
    }
    par_stats["dropped_frames"] = sum(len(o.dropped_models) for o in par_outs)
    par_stats["worker_failures"] = sum(m.failure_count for m in w_metrics.values())

    # 3. Accuracy Regression Check
    regression = compare_outputs(seq_outs, par_outs)

    # 4. E2E Integration: Tracker -> EventRuleEngine -> EventBuilder -> SQLiteOutbox
    tracker = MultiCameraTracker()
    builder = EventBuilder(
        device=DeviceInfo(device_id="EDGE-BENCH-01", bus_id="BUS-MH12-001")
    )
    rule_engine = EventRuleEngine(event_builder=builder)
    loc = LocationInfo(latitude=18.5204, longitude=73.8567, speed_kmh=24.0, heading_deg=90.0)
    with tempfile.TemporaryDirectory() as tmpdir:
        outbox = SQLiteOutbox(db_path=str(Path(tmpdir) / "bench_outbox.db"))
        try:
            events_created = 0
            for out in par_outs:
                tracked = tracker.update(out.camera_id, out.all_detections)
                events = rule_engine.evaluate(
                    detections=tracked,
                    location=loc,
                    camera_id=out.camera_id,
                    frame_time=out.timestamp,
                )
                for ev in events:
                    outbox.enqueue(ev)
                    events_created += 1
            pending_count = outbox.count_by_state().get("pending", 0)
        finally:
            outbox.close()

    payload = {
        "device": torch.cuda.get_device_name(0),
        "sequential": seq_stats,
        "parallel_cuda_streams": par_stats,
        "speedup_fps_ratio": round(par_stats["fps"] / seq_stats["fps"], 3) if seq_stats["fps"] > 0 else 0.0,
        "accuracy_regression": regression,
        "e2e_integration": {
            "frames_processed": len(par_outs),
            "events_created": events_created,
            "outbox_pending_count": pending_count,
        },
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("WROTE", OUT_JSON)
    print("SEQ:", json.dumps(seq_stats))
    print("PAR:", json.dumps(par_stats))
    print("REG:", json.dumps(regression))
    print("E2E:", json.dumps(payload["e2e_integration"]))


if __name__ == "__main__":
    main()
