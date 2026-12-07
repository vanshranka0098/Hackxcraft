"""RTX 3050 6GB optimization experiments: FP32 vs FP16, 640 vs 480, accuracy trade-offs."""
from __future__ import annotations

import csv
import importlib.util
import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import cv2
import numpy as np
import torch
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parent
EDGE_AI_ROOT = ROOT.parent.parent
CONS_ROOT = EDGE_AI_ROOT / "experiments" / "team-model-consolidation"
PAR_ROOT = EDGE_AI_ROOT / "experiments" / "parallel-inference"

for _p in (EDGE_AI_ROOT, CONS_ROOT, CONS_ROOT / "code" / "waterlogging", PAR_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from classifier import WaterloggingClassifierDetector  # noqa: E402
from common.bbox import BBox  # noqa: E402
from common.types import Detection  # noqa: E402
from evaluate_all_models import box_iou, cls_metrics, compute_pr_auc, compute_roc_auc  # noqa: E402
from inference.base_detector import DetectorConfig  # noqa: E402
from inference.stream_manager import FrameData  # noqa: E402
from parallel_runner import ParallelEdgeRunner  # noqa: E402


def _load_mod(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    assert spec.loader is not None
    spec.loader.exec_module(mod)
    return mod


_rd_mod = _load_mod("opt_rd", EDGE_AI_ROOT / "models" / "road-defects" / "detector.py")
_ts_mod = _load_mod("opt_ts", EDGE_AI_ROOT / "models" / "traffic-safety" / "detector.py")
RoadDefectDetector = _rd_mod.RoadDefectDetector
TrafficSafetyDetector = _ts_mod.TrafficSafetyDetector

FEATURE_JEET = Path(r"C:\Users\jeetv\.gemini\antigravity\worktrees\MargDarshak\feature_jeet")
IRDID_DIR = FEATURE_JEET / "datasets" / "waterlogging-eval" / "irdid_test"
PHASE3_DIR = FEATURE_JEET / "datasets" / "indian-road-audit" / "phase3_validation"
OUT_JSON = ROOT / "optimization_results.json"


class HalfYOLOAdapter:
    """Wraps a loaded RoadDefectDetector or TrafficSafetyDetector to run with half=True."""

    def __init__(self, base_detector: Any, imgsz: int = 640, half: bool = True) -> None:
        self.base = base_detector
        self.imgsz = imgsz
        self.half = half

    def predict(self, image: Any, camera_id: str = "CAM-OPT") -> List[Any]:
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


class AutocastWaterloggingAdapter:
    """Wraps WaterloggingClassifierDetector with torch.autocast('cuda', float16)."""

    def __init__(self, base_detector: WaterloggingClassifierDetector, use_fp16: bool = True) -> None:
        self.base = base_detector
        self.use_fp16 = use_fp16

    def predict(self, image: Any, camera_id: str = "CAM-OPT") -> List[Any]:
        if not self.use_fp16:
            return self.base.predict(image, camera_id=camera_id)
        with torch.autocast(device_type="cuda", dtype=torch.float16):
            return self.base.predict(image, camera_id=camera_id)


def load_bench_frames(count_per_source: int = 15) -> List[FrameData]:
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
                    camera_id="CAM-OPT",
                    frame_number=idx + 1,
                    timestamp=base_ts + timedelta(milliseconds=100 * idx),
                    image=img,
                )
            )
    return frames


def bench_parallel_config(detectors: Dict[str, Any], frames: List[FrameData]) -> Dict[str, Any]:
    torch.cuda.reset_peak_memory_stats()
    with ParallelEdgeRunner(detectors, queue_maxsize=8, use_cuda_streams=True) as runner:
        for f in frames[:5]:
            runner.process_frame(f)
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        t0 = time.perf_counter()
        outs = runner.process_batch(frames)
        torch.cuda.synchronize()
        wall_s = time.perf_counter() - t0
    lats = np.array([o.total_wall_ms for o in outs], dtype=np.float64)
    return {
        "mean_ms": round(float(np.mean(lats)), 2),
        "p50_ms": round(float(np.percentile(lats, 50)), 2),
        "p95_ms": round(float(np.percentile(lats, 95)), 2),
        "p99_ms": round(float(np.percentile(lats, 99)), 2),
        "fps": round(len(frames) / wall_s, 2),
        "peak_alloc_mb": round(torch.cuda.max_memory_allocated() / (1024 ** 2), 2),
        "peak_res_mb": round(torch.cuda.max_memory_reserved() / (1024 ** 2), 2),
    }


def eval_wl_fp16() -> Dict[str, Any]:
    labels_map: Dict[str, str] = {}
    with (IRDID_DIR / "labels.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            labels_map[Path(row["image"].strip()).stem] = row["label"].strip()
    rows = [
        (ip, 1 if labels_map[ip.stem.split("_")[0]] == "waterlogged_road" else 0)
        for ip in sorted((IRDID_DIR / "images").glob("*.*"))
    ]
    y_true = np.array([r[1] for r in rows], dtype=np.int32)
    eff = WaterloggingClassifierDetector(
        model_path=CONS_ROOT / "models" / "waterlogging" / "waterlogging-cls-best.pt",
        config=DetectorConfig(conf_threshold=0.0, imgsz=224, device="cuda:0"),
    )
    eff.load()
    probs: List[float] = []
    with torch.autocast(device_type="cuda", dtype=torch.float16):
        for ip, _ in rows:
            preds = eff.predict(cv2.imread(str(ip)), camera_id="CAM-OPT")
            probs.append(float(preds[0].confidence) if preds else 0.0)
    probs_arr = np.array(probs, dtype=np.float64)
    m = cls_metrics(y_true, (probs_arr >= 0.40).astype(np.int32))
    m["roc_auc"] = round(compute_roc_auc(y_true, probs_arr), 4)
    m["pr_auc"] = round(compute_pr_auc(y_true, probs_arr), 4)
    del eff
    torch.cuda.empty_cache()
    return m


def eval_rd_p2e(imgsz: int, half: bool) -> Dict[str, Any]:
    with (PHASE3_DIR / "annotations.json").open("r", encoding="utf-8") as f:
        annotations = json.load(f)
    classes = ["longitudinal_crack", "transverse_crack", "alligator_crack", "pothole"]
    model = YOLO(str(CONS_ROOT / "models" / "road-damage" / "rdd2022-yolov8s-p2-E.pt"))
    model.to("cuda:0")
    img_dir = PHASE3_DIR / "images"
    first_img = cv2.imread(str(img_dir / next(iter(annotations))))
    for _ in range(3):
        model.predict(first_img, imgsz=imgsz, conf=0.25, half=half, device="cuda:0", verbose=False)
    torch.cuda.synchronize()

    all_preds: Dict[str, List[Any]] = {}
    for fname in annotations:
        img = cv2.imread(str(img_dir / fname))
        res = model.predict(img, imgsz=imgsz, conf=0.25, iou=0.45, half=half, device="cuda:0", verbose=False)[0]
        preds = []
        for b in res.boxes:
            cid = int(b.cls.item())
            preds.append((model.names.get(cid, str(cid)), float(b.conf.item()), b.xyxy[0].cpu().numpy()))
        all_preds[fname] = preds

    tot_tp = tot_fp = tot_fn = 0
    aps: List[float] = []
    for cname in classes:
        gt_by_img = {}
        npos = 0
        for fname, objs in annotations.items():
            boxes = [o["xyxy"] for o in objs if o["class_name"] == cname]
            if boxes:
                gt_by_img[fname] = np.array(boxes, dtype=np.float32)
                npos += len(boxes)
        c_preds = [(fn, pc, pb) for fn, pl in all_preds.items() for pcls, pc, pb in pl if pcls == cname]
        c_preds.sort(key=lambda x: -x[1])
        matched = {fn: np.zeros(len(b), dtype=bool) for fn, b in gt_by_img.items()}
        tp_arr = np.zeros(len(c_preds), dtype=np.float64)
        fp_arr = np.zeros(len(c_preds), dtype=np.float64)
        for idx, (fname, _, pbox) in enumerate(c_preds):
            if fname not in gt_by_img:
                fp_arr[idx] = 1.0
                continue
            ious = box_iou(pbox[None, :], gt_by_img[fname])[0]
            best_i = int(np.argmax(ious))
            if ious[best_i] >= 0.50 and not matched[fname][best_i]:
                matched[fname][best_i] = True
                tp_arr[idx] = 1.0
            else:
                fp_arr[idx] = 1.0
        tp = int(np.sum(tp_arr))
        fp = int(np.sum(fp_arr))
        fn = npos - tp
        tot_tp += tp
        tot_fp += fp
        tot_fn += fn
        ap50 = 0.0
        if npos > 0 and len(c_preds) > 0:
            cum_tp = np.cumsum(tp_arr)
            cum_fp = np.cumsum(fp_arr)
            rec_c = cum_tp / npos
            prec_c = cum_tp / np.maximum(cum_tp + cum_fp, 1e-9)
            mrec = np.concatenate(([0.0], rec_c, [1.0]))
            mpre = np.concatenate(([0.0], prec_c, [0.0]))
            for i in range(mpre.size - 1, 0, -1):
                mpre[i - 1] = max(mpre[i - 1], mpre[i])
            idx_r = np.where(mrec[1:] != mrec[:-1])[0]
            ap50 = float(np.sum((mrec[idx_r + 1] - mrec[idx_r]) * mpre[idx_r + 1]))
        if npos > 0:
            aps.append(ap50)

    prec = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) else 0.0
    rec = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    del model
    torch.cuda.empty_cache()
    return {
        "imgsz": imgsz,
        "half": half,
        "tp": tot_tp,
        "fp": tot_fp,
        "fn": tot_fn,
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "map50_present_classes": round(sum(aps) / len(aps), 4) if aps else 0.0,
    }


def main() -> None:
    frames = load_bench_frames(15)
    wl_base = WaterloggingClassifierDetector(
        model_path=CONS_ROOT / "models" / "waterlogging" / "waterlogging-cls-best.pt",
        config=DetectorConfig(conf_threshold=0.40, imgsz=224, device="cuda:0"),
    )
    rd_base = RoadDefectDetector(
        model_path=CONS_ROOT / "models" / "road-damage" / "rdd2022-yolov8s-p2-E.pt",
        config=DetectorConfig(conf_threshold=0.25, imgsz=640, device="cuda:0"),
    )
    ts_base = TrafficSafetyDetector(
        model_path=CONS_ROOT / "models" / "traffic-safety" / "yolo11n.pt",
        config=DetectorConfig(conf_threshold=0.25, imgsz=640, device="cuda:0"),
    )
    for d in (wl_base, rd_base, ts_base):
        d.load()

    configs = {
        "fp32_640": bench_parallel_config(
            {"waterlogging": wl_base, "road_defect": rd_base, "traffic_safety": ts_base},
            frames,
        ),
        "fp16_640": bench_parallel_config(
            {
                "waterlogging": AutocastWaterloggingAdapter(wl_base, use_fp16=True),
                "road_defect": HalfYOLOAdapter(rd_base, imgsz=640, half=True),
                "traffic_safety": HalfYOLOAdapter(ts_base, imgsz=640, half=True),
            },
            frames,
        ),
        "fp16_480": bench_parallel_config(
            {
                "waterlogging": AutocastWaterloggingAdapter(wl_base, use_fp16=True),
                "road_defect": HalfYOLOAdapter(rd_base, imgsz=480, half=True),
                "traffic_safety": HalfYOLOAdapter(ts_base, imgsz=480, half=True),
            },
            frames,
        ),
    }

    del wl_base, rd_base, ts_base
    torch.cuda.empty_cache()

    acc_tradeoffs = {
        "waterlogging_fp16_irdid": eval_wl_fp16(),
        "road_damage_p2e_fp32_640": eval_rd_p2e(640, False),
        "road_damage_p2e_fp16_640": eval_rd_p2e(640, True),
        "road_damage_p2e_fp16_480": eval_rd_p2e(480, True),
    }

    payload = {
        "device": torch.cuda.get_device_name(0),
        "parallel_configs": configs,
        "accuracy_tradeoffs": acc_tradeoffs,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("WROTE", OUT_JSON)
    print("CONFIGS:", json.dumps(configs))
    print("TRADEOFFS:", json.dumps(acc_tradeoffs))


if __name__ == "__main__":
    main()
