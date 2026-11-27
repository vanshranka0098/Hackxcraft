"""3x Repeated End-to-End Integrated EdgePipeline Benchmark (Sequential FP32 vs Parallel FP32).

Instantiates the production `EdgePipeline` from `edge-ai/main.py` with all three
consolidated FP32 models:
- Waterlogging: `waterlogging-cls-best.pt` (EfficientNet-B0, imgsz=224, conf=0.40)
- Road damage: `rdd2022-yolov8s-p2-E.pt` (YOLOv8s P2-E, imgsz=640, conf=0.25)
- Traffic/safety: `yolo11n.pt` (YOLO11n, imgsz=640, conf=0.25)

Runs 3 repetitions of each mode (Sequential FP32 vs Parallel FP32) with strict
`torch.cuda.synchronize()` around timed execution, and records latency (mean, P50,
P95, P99), FPS, GPU memory, dropped frames, worker queue wait, and events enqueued.
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import cv2
import numpy as np
import torch

EDGE_AI_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = EDGE_AI_ROOT.parent
for _p in (
    EDGE_AI_ROOT,
    EDGE_AI_ROOT / "event-generator",
    EDGE_AI_ROOT / "gps",
    EDGE_AI_ROOT / "storage",
    EDGE_AI_ROOT / "models" / "vigilant-alpr",
):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from inference.frame_router import FrameRouter  # noqa: E402
from inference.stream_manager import VideoStreamManager  # noqa: E402
from main import (  # noqa: E402
    DetectorModuleConfig,
    EdgePipeline,
    OutboxConfig,
    PipelineConfig,
)

WL_CKPT = (
    EDGE_AI_ROOT
    / "experiments"
    / "team-model-consolidation"
    / "models"
    / "waterlogging"
    / "waterlogging-cls-best.pt"
)
RD_CKPT = (
    EDGE_AI_ROOT
    / "experiments"
    / "team-model-consolidation"
    / "models"
    / "road-damage"
    / "rdd2022-yolov8s-p2-E.pt"
)
TS_CKPT = (
    EDGE_AI_ROOT
    / "experiments"
    / "team-model-consolidation"
    / "models"
    / "traffic-safety"
    / "yolo11n.pt"
)
OUT_JSON = Path(__file__).resolve().parent / "integrated_pipeline_benchmark.json"


class _PreloadedVideoCapture:
    """In-memory frame source so disk I/O does not confound pipeline timing."""

    def __init__(self, frames: List[np.ndarray]) -> None:
        self._frames = list(frames)
        self._idx = 0
        self._opened = True

    def isOpened(self) -> bool:
        return self._opened

    def read(self) -> Tuple[bool, Optional[np.ndarray]]:
        if not self._opened or self._idx >= len(self._frames):
            return False, None
        frame = self._frames[self._idx]
        self._idx += 1
        return True, frame

    def release(self) -> None:
        self._opened = False


def _load_benchmark_frames(n_frames: int) -> Tuple[List[np.ndarray], str]:
    """Load real road/waterlogging images if present, otherwise deterministic synthetic frames."""
    feature_jeet_datasets = REPO_ROOT.parent / "feature_jeet" / "datasets"
    image_paths: List[Path] = []
    if feature_jeet_datasets.is_dir():
        for ext in ("*.jpg", "*.jpeg", "*.png"):
            image_paths.extend(sorted(feature_jeet_datasets.rglob(ext)))
            if len(image_paths) >= n_frames:
                break

    frames: List[np.ndarray] = []
    for p in image_paths[:n_frames]:
        img = cv2.imread(str(p))
        if img is not None:
            frames.append(cv2.resize(img, (640, 480)))

    if frames:
        source_desc = f"real_dataset_images({len(frames)}_unique_resized_640x480)"
        while len(frames) < n_frames:
            frames.append(frames[len(frames) % len(image_paths[:n_frames])].copy())
        return frames[:n_frames], source_desc

    rng = np.random.default_rng(2026)
    frames = [
        rng.integers(0, 255, size=(480, 640, 3), dtype=np.uint8)
        for _ in range(n_frames)
    ]
    return frames, "synthetic_rng_640x480"


def _query_nvidia_smi_mem_mb() -> Optional[float]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.used",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        )
        first = out.strip().splitlines()[0].strip()
        return float(first)
    except Exception:
        return None


def _run_single_trial(
    parallel: bool,
    warmup_frames: List[np.ndarray],
    timed_frames: List[np.ndarray],
) -> Dict[str, Any]:
    all_frames = warmup_frames + timed_frames
    cap = _PreloadedVideoCapture(all_frames)
    stream = VideoStreamManager(
        source=0,
        camera_id="CAM-FRONT",
        capture_factory=lambda _src: cap,
    )

    with tempfile.TemporaryDirectory() as tmp_dir:
        db_path = Path(tmp_dir) / f"bench_{'par' if parallel else 'seq'}.db"
        cfg = PipelineConfig(
            device_id="BUS-BENCH-01",
            bus_id="BUS-BENCH",
            cameras=(),
            traffic_safety=DetectorModuleConfig(
                enabled=True,
                model_path=TS_CKPT,
                conf_threshold=0.25,
                imgsz=640,
                device="cuda:0",
            ),
            road_defect=DetectorModuleConfig(
                enabled=True,
                model_path=RD_CKPT,
                conf_threshold=0.25,
                imgsz=640,
                device="cuda:0",
            ),
            infrastructure=DetectorModuleConfig(enabled=False),
            waterlogging=DetectorModuleConfig(
                enabled=True,
                model_path=WL_CKPT,
                conf_threshold=0.40,
                imgsz=224,
                device="cuda:0",
            ),
            outbox=OutboxConfig(db_path=db_path),
            parallel_inference=parallel,
            parallel_queue_maxsize=8,
            parallel_backpressure="drop_oldest",
        )
        router = FrameRouter(
            routes={"CAM-FRONT": ("road_defect", "traffic_safety", "waterlogging")}
        )
        pipe = EdgePipeline(
            config=cfg,
            streams={"CAM-FRONT": stream},
            frame_router=router,
        )
        pipe.start()
        try:
            for _ in range(len(warmup_frames)):
                pipe.step()
            if torch.cuda.is_available():
                torch.cuda.synchronize()
                torch.cuda.reset_peak_memory_stats()

            latencies_ms: List[float] = []
            t_wall0 = time.perf_counter()
            for _ in range(len(timed_frames)):
                if torch.cuda.is_available():
                    torch.cuda.synchronize()
                f_t0 = time.perf_counter()
                processed = pipe.step()
                if torch.cuda.is_available():
                    torch.cuda.synchronize()
                f_t1 = time.perf_counter()
                if processed == 0:
                    break
                latencies_ms.append((f_t1 - f_t0) * 1000.0)
            total_wall_s = time.perf_counter() - t_wall0

            peak_torch_mb = (
                torch.cuda.max_memory_allocated() / (1024.0 * 1024.0)
                if torch.cuda.is_available()
                else 0.0
            )
            nvidia_smi_mb = _query_nvidia_smi_mem_mb()

            worker_summary: Dict[str, Any] = {}
            if pipe._parallel_runner is not None:
                for wname, wm in pipe._parallel_runner.get_worker_metrics().items():
                    cnt = max(wm.processed_count, 1)
                    worker_summary[wname] = {
                        "processed_count": wm.processed_count,
                        "failure_count": wm.failure_count,
                        "dropped_count": wm.dropped_count,
                        "mean_queue_wait_ms": round(wm.total_queue_wait_ms / cnt, 3),
                        "mean_inference_ms": round(wm.total_inference_ms / cnt, 3),
                    }

            arr = np.array(latencies_ms, dtype=np.float64)
            return {
                "parallel": parallel,
                "timed_frames": len(latencies_ms),
                "total_wall_s": round(total_wall_s, 4),
                "fps": round(len(latencies_ms) / total_wall_s, 2) if total_wall_s > 0 else 0.0,
                "mean_ms": round(float(np.mean(arr)), 2),
                "p50_ms": round(float(np.percentile(arr, 50)), 2),
                "p95_ms": round(float(np.percentile(arr, 95)), 2),
                "p99_ms": round(float(np.percentile(arr, 99)), 2),
                "peak_torch_mem_mb": round(peak_torch_mb, 1),
                "nvidia_smi_mem_used_mb": nvidia_smi_mb,
                "events_enqueued": pipe.stats.events_enqueued,
                "detector_errors": pipe.stats.detector_errors,
                "parallel_dropped_frames": pipe.stats.parallel_dropped_frames,
                "parallel_worker_failures": pipe.stats.parallel_worker_failures,
                "workers": worker_summary,
            }
        finally:
            pipe.stop()


def main() -> None:
    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required for integrated GPU benchmark")

    warmup_count = 10
    timed_count = 50
    all_frames, source_desc = _load_benchmark_frames(warmup_count + timed_count)
    warmup_frames = all_frames[:warmup_count]
    timed_frames = all_frames[warmup_count:]

    seq_runs: List[Dict[str, Any]] = []
    par_runs: List[Dict[str, Any]] = []

    for rep in range(1, 4):
        print(f"=== Repetition {rep}/3: Sequential FP32 ===")
        s_res = _run_single_trial(False, warmup_frames, timed_frames)
        seq_runs.append(s_res)
        print(f"  Seq Run {rep}: mean={s_res['mean_ms']}ms, P95={s_res['p95_ms']}ms, FPS={s_res['fps']}")

        print(f"=== Repetition {rep}/3: Parallel FP32 ===")
        p_res = _run_single_trial(True, warmup_frames, timed_frames)
        par_runs.append(p_res)
        print(f"  Par Run {rep}: mean={p_res['mean_ms']}ms, P95={p_res['p95_ms']}ms, FPS={p_res['fps']}")

    seq_means = [r["mean_ms"] for r in seq_runs]
    par_means = [r["mean_ms"] for r in par_runs]
    seq_fps = [r["fps"] for r in seq_runs]
    par_fps = [r["fps"] for r in par_runs]

    summary = {
        "device": torch.cuda.get_device_name(0),
        "frame_source": source_desc,
        "warmup_frames": warmup_count,
        "timed_frames_per_run": timed_count,
        "repetitions": 3,
        "sequential_fp32": {
            "runs": seq_runs,
            "mean_latency_ms": round(float(np.mean(seq_means)), 2),
            "std_latency_ms": round(float(np.std(seq_means)), 2),
            "mean_fps": round(float(np.mean(seq_fps)), 2),
        },
        "parallel_fp32": {
            "runs": par_runs,
            "mean_latency_ms": round(float(np.mean(par_means)), 2),
            "std_latency_ms": round(float(np.std(par_means)), 2),
            "mean_fps": round(float(np.mean(par_fps)), 2),
        },
        "speedup": round(float(np.mean(seq_means)) / float(np.mean(par_means)), 2),
    }

    OUT_JSON.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("\n=== Integrated EdgePipeline 3x Summary ===")
    print(json.dumps(
        {
            "seq_mean_ms": summary["sequential_fp32"]["mean_latency_ms"],
            "seq_mean_fps": summary["sequential_fp32"]["mean_fps"],
            "par_mean_ms": summary["parallel_fp32"]["mean_latency_ms"],
            "par_mean_fps": summary["parallel_fp32"]["mean_fps"],
            "speedup": summary["speedup"],
            "output_file": str(OUT_JSON),
        },
        indent=2,
    ))


if __name__ == "__main__":
    main()
