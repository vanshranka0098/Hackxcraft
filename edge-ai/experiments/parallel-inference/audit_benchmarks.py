"""Independent Edge AI Benchmark Audit: timing discrepancy, GPU concurrency, memory, 3x runs, FP32 vs FP16."""
from __future__ import annotations

import csv
import hashlib
import importlib.util
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np
import psutil
import torch
from torch.profiler import ProfilerActivity, profile

ROOT = Path(__file__).resolve().parent
EDGE_AI_ROOT = ROOT.parent.parent
CONS_ROOT = EDGE_AI_ROOT / "experiments" / "team-model-consolidation"
OPT_ROOT = EDGE_AI_ROOT / "experiments" / "performance-optimization"

for _p in (EDGE_AI_ROOT, CONS_ROOT, CONS_ROOT / "code" / "waterlogging", ROOT, OPT_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from classifier import WaterloggingClassifierDetector  # noqa: E402
from common.bbox import BBox  # noqa: E402
from common.types import Detection  # noqa: E402
from evaluate_all_models import box_iou, cls_metrics, compute_pr_auc, compute_roc_auc  # noqa: E402
from inference.base_detector import DetectorConfig  # noqa: E402
from inference.stream_manager import FrameData  # noqa: E402
from parallel_runner import ParallelEdgeRunner, SequentialEdgeRunner  # noqa: E402


def _load_mod(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


_rd_mod = _load_mod("audit_rd", EDGE_AI_ROOT / "models" / "road-defects" / "detector.py")
_ts_mod = _load_mod("audit_ts", EDGE_AI_ROOT / "models" / "traffic-safety" / "detector.py")
RoadDefectDetector = _rd_mod.RoadDefectDetector
TrafficSafetyDetector = _ts_mod.TrafficSafetyDetector

FEATURE_JEET = Path(r"C:\Users\jeetv\.gemini\antigravity\worktrees\MargDarshak\feature_jeet")
IRDID_DIR = FEATURE_JEET / "datasets" / "waterlogging-eval" / "irdid_test"
PHASE3_DIR = FEATURE_JEET / "datasets" / "indian-road-audit" / "phase3_validation"
OUT_JSON = ROOT / "audit_results.json"


def nvidia_smi_stats() -> Dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=memory.used,memory.total,utilization.gpu,clocks.gr,power.draw",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=5,
        ).strip()
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        return {
            "vram_used_mb": float(parts[0]),
            "vram_total_mb": float(parts[1]),
            "gpu_util_pct": float(parts[2]),
            "sm_clock_mhz": float(parts[3]),
            "power_w": float(parts[4]),
        }
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


class FP16YOLOAdapter:
    def __init__(self, base_detector: Any, imgsz: int = 640, half: bool = True) -> None:
        self.base = base_detector
        self.imgsz = imgsz
        self.half = half

    def predict(self, image: Any, camera_id: str = "CAM-AUDIT") -> List[Detection]:
        res = self.base._model.predict(
            image,
            imgsz=self.imgsz,
            conf=self.base.config.conf_threshold,
            iou=self.base.config.iou_threshold,
            half=self.half,
            device="cuda:0",
            verbose=False,
        )[0]
        ts = datetime.now(timezone.utc)
        dets: List[Detection] = []
        h, w = image.shape[:2]
        for b in res.boxes:
            cid = int(b.cls.item())
            cname = self.base.class_map.get(cid)
            if cname is None:
                continue
            x1, y1, x2, y2 = [float(v) for v in b.xyxy[0].tolist()]
            dets.append(
                Detection(
                    class_id=cid,
                    class_name=cname,
                    confidence=float(b.conf.item()),
                    bounding_box=BBox(
                        max(0.0, x1 / w),
                        max(0.0, y1 / h),
                        min(1.0, x2 / w),
                        min(1.0, y2 / h),
                    ),
                    camera_id=camera_id,
                    timestamp=ts,
                )
            )
        return dets


class FP16WaterloggingAdapter:
    def __init__(self, base_detector: WaterloggingClassifierDetector) -> None:
        self.base = base_detector

    def predict(self, image: Any, camera_id: str = "CAM-AUDIT") -> List[Detection]:
        with torch.autocast(device_type="cuda", dtype=torch.float16):
            return self.base.predict(image, camera_id=camera_id)


def load_real_frames(count_per_source: int = 15) -> List[FrameData]:
    paths = sorted((IRDID_DIR / "images").glob("*.*"))[:count_per_source] + sorted(
        (PHASE3_DIR / "images").glob("*.*")
    )[:count_per_source]
    base_ts = datetime(2026, 11, 26, 12, 0, 0, tzinfo=timezone.utc)
    frames: List[FrameData] = []
    for idx, p in enumerate(paths):
        img = cv2.imread(str(p))
        if img is not None:
            frames.append(
                FrameData(
                    camera_id="CAM-AUDIT",
                    frame_number=idx + 1,
                    timestamp=base_ts + timedelta(milliseconds=100 * idx),
                    image=img,
                )
            )
    return frames


def summarize_lats(lats: List[float], wall_s: float) -> Dict[str, Any]:
    arr = np.array(lats, dtype=np.float64)
    return {
        "mean_ms": round(float(np.mean(arr)), 2),
        "p50_ms": round(float(np.percentile(arr, 50)), 2),
        "p95_ms": round(float(np.percentile(arr, 95)), 2),
        "p99_ms": round(float(np.percentile(arr, 99)), 2),
        "fps": round(len(lats) / wall_s, 2) if wall_s > 0 else 0.0,
    }


def investigate_discrepancy(real_frames: List[FrameData]) -> Dict[str, Any]:
    """Compare consolidation script config (random noise, baseline rd, device='cuda') vs latest config."""
    np.random.seed(42)
    rand_img = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
    rand_frame = FrameData(
        camera_id="CAM-BENCH",
        frame_number=0,
        timestamp=datetime(2026, 11, 26, 14, 0, 0, tzinfo=timezone.utc),
        image=rand_img,
    )

    def _run_seq_case(rd_ckpt: Path, ts_conf: float, dev: str, frames: List[FrameData], repeats_if_one: int = 1) -> Dict[str, Any]:
        d_ts = TrafficSafetyDetector(CONS_ROOT / "models/traffic-safety/yolo11n.pt", config=DetectorConfig(conf_threshold=ts_conf, imgsz=640, device=dev))
        d_rd = RoadDefectDetector(rd_ckpt, config=DetectorConfig(conf_threshold=0.25, imgsz=640, device=dev))
        d_wl = WaterloggingClassifierDetector(CONS_ROOT / "models/waterlogging/waterlogging-cls-best.pt", config=DetectorConfig(conf_threshold=0.40, imgsz=224, device=dev))
        for d in (d_ts, d_rd, d_wl):
            d.load()
        for _ in range(5):
            for d in (d_ts, d_rd, d_wl):
                d.predict(frames[0])
        torch.cuda.synchronize()
        lats = []
        per_m = {"ts": [], "rd": [], "wl": []}
        seq_list = frames * repeats_if_one
        t_all0 = time.perf_counter()
        for fr in seq_list:
            torch.cuda.synchronize()
            tf0 = time.perf_counter()
            for key, d in (("ts", d_ts), ("rd", d_rd), ("wl", d_wl)):
                tm0 = time.perf_counter()
                d.predict(fr)
                torch.cuda.synchronize()
                per_m[key].append((time.perf_counter() - tm0) * 1000.0)
            lats.append((time.perf_counter() - tf0) * 1000.0)
        wall_s = time.perf_counter() - t_all0
        for d in (d_ts, d_rd, d_wl):
            d.unload()
        torch.cuda.empty_cache()
        res = summarize_lats(lats, wall_s)
        res["per_model_mean_ms"] = {k: round(float(np.mean(v)), 2) for k, v in per_m.items()}
        return res

    return {
        "consolidation_exact_random480_baseline_cuda": _run_seq_case(
            CONS_ROOT / "models/road-damage/rdd2022-yolov8s.pt", 0.65, "cuda", [rand_frame], 20
        ),
        "consolidation_models_real30_cuda0": _run_seq_case(
            CONS_ROOT / "models/road-damage/rdd2022-yolov8s.pt", 0.65, "cuda:0", real_frames, 1
        ),
        "latest_models_real30_cuda0": _run_seq_case(
            CONS_ROOT / "models/road-damage/rdd2022-yolov8s-p2-E.pt", 0.25, "cuda:0", real_frames, 1
        ),
    }


def profile_concurrency(detectors: Dict[str, Any], frames: List[FrameData]) -> Dict[str, Any]:
    """Use torch.profiler to check CUDA kernel overlap in parallel vs sequential."""
    seq = SequentialEdgeRunner(detectors)
    for f in frames[:3]:
        seq.process_frame(f)
    torch.cuda.synchronize()

    with profile(activities=[ProfilerActivity.CPU, ProfilerActivity.CUDA]) as prof_seq:
        for f in frames[:5]:
            seq.process_frame(f)
        torch.cuda.synchronize()

    with ParallelEdgeRunner(detectors, queue_maxsize=8, use_cuda_streams=True) as par:
        for f in frames[:3]:
            par.process_frame(f)
        torch.cuda.synchronize()
        with profile(activities=[ProfilerActivity.CPU, ProfilerActivity.CUDA]) as prof_par:
            for f in frames[:5]:
                par.process_frame(f)
            torch.cuda.synchronize()

    def _cuda_totals(p: Any) -> Dict[str, Any]:
        evts = p.key_averages()
        total_cuda_us = sum(getattr(e, "device_time_total", 0.0) for e in evts)
        total_cpu_us = sum(getattr(e, "cpu_time_total", 0.0) for e in evts)
        return {
            "total_cuda_kernel_ms": round(total_cuda_us / 1000.0, 2),
            "total_cpu_ms": round(total_cpu_us / 1000.0, 2),
        }

    return {
        "sequential_5frames": _cuda_totals(prof_seq),
        "parallel_5frames": _cuda_totals(prof_par),
    }


def run_4_modes_3x(real_frames: List[FrameData]) -> Dict[str, Any]:
    idle_smi = nvidia_smi_stats()
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()

    wl = WaterloggingClassifierDetector(
        CONS_ROOT / "models/waterlogging/waterlogging-cls-best.pt",
        config=DetectorConfig(conf_threshold=0.40, imgsz=224, device="cuda:0"),
    )
    rd = RoadDefectDetector(
        CONS_ROOT / "models/road-damage/rdd2022-yolov8s-p2-E.pt",
        config=DetectorConfig(conf_threshold=0.25, imgsz=640, device="cuda:0"),
    )
    ts = TrafficSafetyDetector(
        CONS_ROOT / "models/traffic-safety/yolo11n.pt",
        config=DetectorConfig(conf_threshold=0.25, imgsz=640, device="cuda:0"),
    )
    for d in (wl, rd, ts):
        d.load()
    torch.cuda.synchronize()

    loaded_mem = {
        "pytorch_allocated_mb": round(torch.cuda.memory_allocated() / (1024 ** 2), 2),
        "pytorch_reserved_mb": round(torch.cuda.memory_reserved() / (1024 ** 2), 2),
        "nvidia_smi": nvidia_smi_stats(),
    }

    fp32_dets = {"waterlogging": wl, "road_defect": rd, "traffic_safety": ts}
    fp16_dets = {
        "waterlogging": FP16WaterloggingAdapter(wl),
        "road_defect": FP16YOLOAdapter(rd, imgsz=640, half=True),
        "traffic_safety": FP16YOLOAdapter(ts, imgsz=640, half=True),
    }

    concurrency_prof = profile_concurrency(fp32_dets, real_frames)

    modes: Dict[str, List[Dict[str, Any]]] = {
        "seq_fp32": [],
        "par_fp32": [],
        "seq_fp16": [],
        "par_fp16": [],
    }

    for run_idx in range(3):
        for mode_name, det_map, is_par in (
            ("seq_fp32", fp32_dets, False),
            ("par_fp32", fp32_dets, True),
            ("seq_fp16", fp16_dets, False),
            ("par_fp16", fp16_dets, True),
        ):
            torch.cuda.reset_peak_memory_stats()
            if not is_par:
                runner = SequentialEdgeRunner(det_map)
                for f in real_frames[:5]:
                    runner.process_frame(f)
                torch.cuda.synchronize()
                torch.cuda.reset_peak_memory_stats()
                t0 = time.perf_counter()
                outs = []
                for f in real_frames:
                    torch.cuda.synchronize()
                    outs.append(runner.process_frame(f))
                torch.cuda.synchronize()
                wall_s = time.perf_counter() - t0
                dropped = 0
                failures = sum(1 for o in outs for r in o.results_by_model.values() if r.error)
            else:
                with ParallelEdgeRunner(det_map, queue_maxsize=8, use_cuda_streams=True) as runner:
                    for f in real_frames[:5]:
                        runner.process_frame(f)
                    torch.cuda.synchronize()
                    torch.cuda.reset_peak_memory_stats()
                    t0 = time.perf_counter()
                    outs = runner.process_batch(real_frames)
                    torch.cuda.synchronize()
                    wall_s = time.perf_counter() - t0
                    wm = runner.get_worker_metrics()
                    dropped = sum(m.dropped_count for m in wm.values())
                    failures = sum(m.failure_count for m in wm.values())

            smi_after = nvidia_smi_stats()
            s = summarize_lats([o.total_wall_ms for o in outs], wall_s)
            s.update(
                {
                    "run": run_idx + 1,
                    "pytorch_peak_alloc_mb": round(torch.cuda.max_memory_allocated() / (1024 ** 2), 2),
                    "pytorch_peak_res_mb": round(torch.cuda.max_memory_reserved() / (1024 ** 2), 2),
                    "nvidia_smi_vram_used_mb": smi_after.get("vram_used_mb"),
                    "nvidia_smi_gpu_util_pct": smi_after.get("gpu_util_pct"),
                    "dropped_frames": dropped,
                    "worker_failures": failures,
                }
            )
            modes[mode_name].append(s)

    # Compare FP32 Seq vs Par and FP32 vs FP16 per-model on the 30 frames
    seq32 = SequentialEdgeRunner(fp32_dets)
    seq16 = SequentialEdgeRunner(fp16_dets)
    with ParallelEdgeRunner(fp32_dets, queue_maxsize=8, use_cuda_streams=True) as par32:
        o_s32 = [seq32.process_frame(f) for f in real_frames]
        o_p32 = par32.process_batch(real_frames)
    o_s16 = [seq16.process_frame(f) for f in real_frames]

    def _diff_summary(a_list: List[Any], b_list: List[Any]) -> Dict[str, Any]:
        per_m: Dict[str, Any] = {}
        for m in ("waterlogging", "road_defect", "traffic_safety"):
            count_mismatch = 0
            cls_mismatch = 0
            max_conf = 0.0
            max_box = 0.0
            tot_a = 0
            tot_b = 0
            for a, b in zip(a_list, b_list):
                da = a.results_by_model[m].detections
                db = b.results_by_model[m].detections
                tot_a += len(da)
                tot_b += len(db)
                if len(da) != len(db):
                    count_mismatch += 1
                    continue
                for x, y in zip(da, db):
                    if x.class_id != y.class_id or x.class_name != y.class_name:
                        cls_mismatch += 1
                    max_conf = max(max_conf, abs(float(x.confidence) - float(y.confidence)))
                    xb = [x.bounding_box.x1, x.bounding_box.y1, x.bounding_box.x2, x.bounding_box.y2]
                    yb = [y.bounding_box.x1, y.bounding_box.y1, y.bounding_box.x2, y.bounding_box.y2]
                    max_box = max(max_box, max(abs(u - v) for u, v in zip(xb, yb)))
            per_m[m] = {
                "tot_a": tot_a,
                "tot_b": tot_b,
                "count_mismatch_frames": count_mismatch,
                "cls_mismatch": cls_mismatch,
                "max_conf_diff": round(max_conf, 6),
                "max_bbox_diff": round(max_box, 5),
            }
        return per_m

    for d in (wl, rd, ts):
        d.unload()

    return {
        "idle_nvidia_smi": idle_smi,
        "loaded_3models_memory": loaded_mem,
        "concurrency_profiler": concurrency_prof,
        "repeated_runs": modes,
        "per_model_seq_vs_par_fp32": _diff_summary(o_s32, o_p32),
        "per_model_fp32_vs_fp16": _diff_summary(o_s32, o_s16),
    }


def sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    real_frames = load_real_frames(15)
    ckpts = {
        "waterlogging-cls-best.pt": CONS_ROOT / "models/waterlogging/waterlogging-cls-best.pt",
        "waterlogging-road-hazard-yolov8n.pt": CONS_ROOT / "models/waterlogging/waterlogging-road-hazard-yolov8n.pt",
        "rdd2022-yolov8s.pt": CONS_ROOT / "models/road-damage/rdd2022-yolov8s.pt",
        "rdd2022-yolov8s-p2-E.pt": CONS_ROOT / "models/road-damage/rdd2022-yolov8s-p2-E.pt",
        "rdd2022-yolov8s-india-ft.pt": CONS_ROOT / "models/road-damage/rdd2022-yolov8s-india-ft.pt",
        "yolo11n.pt": CONS_ROOT / "models/traffic-safety/yolo11n.pt",
    }
    payload = {
        "environment": {
            "python": sys.version.split()[0],
            "torch": torch.__version__,
            "cuda_device": torch.cuda.get_device_name(0),
            "vram_total_mb": round(torch.cuda.get_device_properties(0).total_memory / (1024 ** 2), 2),
        },
        "checkpoint_sha256": {k: sha256_of(v) for k, v in ckpts.items()},
        "timing_discrepancy": investigate_discrepancy(real_frames),
        "audit": run_4_modes_3x(real_frames),
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("WROTE", OUT_JSON)
    print("DISCREPANCY:", json.dumps(payload["timing_discrepancy"]))
    print("LOADED_MEM:", json.dumps(payload["audit"]["loaded_3models_memory"]))
    print("PROF:", json.dumps(payload["audit"]["concurrency_profiler"]))
    print("SEQ_VS_PAR:", json.dumps(payload["audit"]["per_model_seq_vs_par_fp32"]))
    print("FP32_VS_FP16:", json.dumps(payload["audit"]["per_model_fp32_vs_fp16"]))
    for m, runs in payload["audit"]["repeated_runs"].items():
        print(m, json.dumps(runs))


if __name__ == "__main__":
    main()
