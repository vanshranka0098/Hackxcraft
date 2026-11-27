import csv
import json
import sys
import time
from pathlib import Path
import cv2
import numpy as np
import torch

OMKAR_ROOT = Path(r"C:\Users\jeetv\.gemini\antigravity\worktrees\MargDarshak\omkar")
EDGE_AI_ROOT = OMKAR_ROOT / "edge-ai"
CONS_ROOT = EDGE_AI_ROOT / "experiments" / "team-model-consolidation"

for p in (EDGE_AI_ROOT, CONS_ROOT / "code" / "waterlogging", EDGE_AI_ROOT / "models" / "road-defects", EDGE_AI_ROOT / "models" / "traffic-safety"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from classifier import WaterloggingClassifierDetector
from inference.base_detector import DetectorConfig
from inference.stream_manager import FrameData
from datetime import datetime, timezone
import importlib.util

def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod

_ts_mod = _load("cons_ts", EDGE_AI_ROOT / "models" / "traffic-safety" / "detector.py")
_rd_mod = _load("cons_rd", EDGE_AI_ROOT / "models" / "road-defects" / "detector.py")
TrafficSafetyDetector = _ts_mod.TrafficSafetyDetector
RoadDefectDetector = _rd_mod.RoadDefectDetector

# 1. Reproducibility check of consolidated waterlogging-cls-best.pt on 142 IRDID test images
irdid_root = Path(r"C:\Users\jeetv\.gemini\antigravity\worktrees\MargDarshak\feature_jeet\datasets\waterlogging-eval\irdid_test")
wl_ckpt = CONS_ROOT / "models" / "waterlogging" / "waterlogging-cls-best.pt"
wl_det = WaterloggingClassifierDetector(
    model_path=wl_ckpt,
    config=DetectorConfig(conf_threshold=0.40, imgsz=224, device="auto"),
)
wl_det.load()

labels_map = {}
with open(irdid_root / "labels.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        labels_map[Path(row["image"].strip()).stem] = row["label"].strip()

tp = fp = tn = fn = 0
for ip in sorted((irdid_root / "images").glob("*.*")):
    gt_pos = labels_map[ip.stem.split("_")[0]] == "waterlogged_road"
    preds = wl_det.predict(cv2.imread(str(ip)), camera_id="CAM-REPRO")
    pred_pos = len(preds) > 0
    if gt_pos and pred_pos: tp += 1
    elif (not gt_pos) and pred_pos: fp += 1
    elif (not gt_pos) and (not pred_pos): tn += 1
    else: fn += 1

prec = tp / (tp + fp) if (tp + fp) else 0.0
rec = tp / (tp + fn) if (tp + fn) else 0.0
f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
repro = {"tp": tp, "fp": fp, "tn": tn, "fn": fn, "precision": round(prec, 4), "recall": round(rec, 4), "f1": round(f1, 4)}
print("WATERLOGGING_REPRO:", repro)
wl_det.unload()

# 2. Rigorous CUDA Benchmark (individual + simultaneous 3-model sequential)
device = "cuda" if torch.cuda.is_available() else "cpu"
frame_img = np.random.randint(0, 255, (480, 640, 3), dtype=np.uint8)
ts = datetime(2026, 11, 26, 14, 0, 0, tzinfo=timezone.utc)
frame_obj = FrameData(camera_id="CAM-BENCH", frame_number=0, timestamp=ts, image=frame_img)

def bench_single(name, det_obj, warmup=5, iters=20):
    if device == "cuda":
        torch.cuda.empty_cache()
        torch.cuda.reset_peak_memory_stats()
        torch.cuda.synchronize()
    t_load0 = time.perf_counter()
    det_obj.load()
    if device == "cuda":
        torch.cuda.synchronize()
    load_ms = (time.perf_counter() - t_load0) * 1000.0
    static_alloc = torch.cuda.memory_allocated() / (1024**2) if device == "cuda" else 0.0
    static_res = torch.cuda.memory_reserved() / (1024**2) if device == "cuda" else 0.0

    for _ in range(warmup):
        _ = det_obj.predict(frame_obj)
    if device == "cuda":
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()

    times = []
    for _ in range(iters):
        if device == "cuda":
            torch.cuda.synchronize()
        t0 = time.perf_counter()
        _ = det_obj.predict(frame_obj)
        if device == "cuda":
            torch.cuda.synchronize()
        times.append((time.perf_counter() - t0) * 1000.0)

    times_s = sorted(times)
    mean_ms = sum(times) / len(times)
    p50 = times_s[len(times_s) // 2]
    p95 = times_s[min(len(times_s) - 1, int(0.95 * len(times_s)))]
    peak_alloc = torch.cuda.max_memory_allocated() / (1024**2) if device == "cuda" else 0.0
    peak_res = torch.cuda.max_memory_reserved() / (1024**2) if device == "cuda" else 0.0
    det_obj.unload()
    res = {
        "model": name,
        "device": device,
        "load_ms": round(load_ms, 2),
        "static_alloc_mb": round(static_alloc, 2),
        "static_res_mb": round(static_res, 2),
        "mean_ms": round(mean_ms, 2),
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "fps": round(1000.0 / mean_ms, 2),
        "peak_alloc_mb": round(peak_alloc, 2),
        "peak_res_mb": round(peak_res, 2),
    }
    print("SINGLE_BENCH:", res)
    return res

indiv = [
    bench_single("yolo11n.pt", TrafficSafetyDetector(CONS_ROOT / "models/traffic-safety/yolo11n.pt", config=DetectorConfig(conf_threshold=0.65, imgsz=640, device=device))),
    bench_single("rdd2022-yolov8s.pt", RoadDefectDetector(CONS_ROOT / "models/road-damage/rdd2022-yolov8s.pt", config=DetectorConfig(conf_threshold=0.25, imgsz=640, device=device))),
    bench_single("rdd2022-yolov8s-p2-E.pt", RoadDefectDetector(CONS_ROOT / "models/road-damage/rdd2022-yolov8s-p2-E.pt", config=DetectorConfig(conf_threshold=0.25, imgsz=640, device=device))),
    bench_single("waterlogging-cls-best.pt", WaterloggingClassifierDetector(CONS_ROOT / "models/waterlogging/waterlogging-cls-best.pt", config=DetectorConfig(conf_threshold=0.40, imgsz=224, device=device))),
]

# Simultaneous 3-model sequential benchmark
if device == "cuda":
    torch.cuda.empty_cache()
    torch.cuda.reset_peak_memory_stats()
    torch.cuda.synchronize()

d_ts = TrafficSafetyDetector(CONS_ROOT / "models/traffic-safety/yolo11n.pt", config=DetectorConfig(conf_threshold=0.65, imgsz=640, device=device))
d_rd = RoadDefectDetector(CONS_ROOT / "models/road-damage/rdd2022-yolov8s.pt", config=DetectorConfig(conf_threshold=0.25, imgsz=640, device=device))
d_wl = WaterloggingClassifierDetector(CONS_ROOT / "models/waterlogging/waterlogging-cls-best.pt", config=DetectorConfig(conf_threshold=0.40, imgsz=224, device=device))
for d in (d_ts, d_rd, d_wl):
    d.load()
if device == "cuda":
    torch.cuda.synchronize()
sim_static_alloc = torch.cuda.memory_allocated() / (1024**2) if device == "cuda" else 0.0
sim_static_res = torch.cuda.memory_reserved() / (1024**2) if device == "cuda" else 0.0

for _ in range(5):
    for d in (d_ts, d_rd, d_wl):
        _ = d.predict(frame_obj)
if device == "cuda":
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()

seq_times = []
for _ in range(20):
    if device == "cuda":
        torch.cuda.synchronize()
    t0 = time.perf_counter()
    for d in (d_ts, d_rd, d_wl):
        _ = d.predict(frame_obj)
    if device == "cuda":
        torch.cuda.synchronize()
    seq_times.append((time.perf_counter() - t0) * 1000.0)

seq_s = sorted(seq_times)
seq_mean = sum(seq_times) / len(seq_times)
sim_res = {
    "models": ["yolo11n.pt", "rdd2022-yolov8s.pt", "waterlogging-cls-best.pt"],
    "device": device,
    "static_alloc_mb": round(sim_static_alloc, 2),
    "static_res_mb": round(sim_static_res, 2),
    "peak_alloc_mb": round(torch.cuda.max_memory_allocated() / (1024**2), 2) if device == "cuda" else 0.0,
    "peak_res_mb": round(torch.cuda.max_memory_reserved() / (1024**2), 2) if device == "cuda" else 0.0,
    "mean_ms": round(seq_mean, 2),
    "p50_ms": round(seq_s[len(seq_s) // 2], 2),
    "p95_ms": round(seq_s[min(len(seq_s) - 1, int(0.95 * len(seq_s)))], 2),
    "fps": round(1000.0 / seq_mean, 2),
}
for d in (d_ts, d_rd, d_wl):
    d.unload()

print("SIMULTANEOUS_3_MODEL_BENCH:", sim_res)
(CONS_ROOT / "evaluation" / "benchmark_results.json").write_text(
    json.dumps({"waterlogging_reproducibility": repro, "individual": indiv, "simultaneous_3_model": sim_res}, indent=2),
    encoding="utf-8",
)
