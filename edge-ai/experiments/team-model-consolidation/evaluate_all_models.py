"""Evaluate all consolidated Edge AI models on held-out local test sets (read-only)."""
from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path
from typing import Any

import cv2
import numpy as np
import torch
from ultralytics import YOLO

ROOT = Path(__file__).resolve().parent
EDGE_AI_ROOT = ROOT.parent.parent
CONSOLIDATION_CODE = ROOT / "code" / "waterlogging"
for _p in (EDGE_AI_ROOT, CONSOLIDATION_CODE):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from classifier import WaterloggingClassifierDetector  # noqa: E402
from inference.base_detector import DetectorConfig  # noqa: E402

FEATURE_JEET_ROOT = Path(
    r"C:\Users\jeetv\.gemini\antigravity\worktrees\MargDarshak\feature_jeet"
)
IRDID_TEST_DIR = FEATURE_JEET_ROOT / "datasets" / "waterlogging-eval" / "irdid_test"
PHASE3_DIR = FEATURE_JEET_ROOT / "datasets" / "indian-road-audit" / "phase3_validation"
OUT_JSON = ROOT / "individual_accuracy_results.json"


def compute_roc_auc(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Compute exact ROC-AUC via rank / trapezoidal integration."""
    pos = int(np.sum(y_true == 1))
    neg = int(np.sum(y_true == 0))
    if pos == 0 or neg == 0:
        return 0.0
    order = np.argsort(-y_score, kind="mergesort")
    y_sorted = y_true[order]
    tps = np.cumsum(y_sorted == 1)
    fps = np.cumsum(y_sorted == 0)
    tpr = np.concatenate(([0.0], tps / pos))
    fpr = np.concatenate(([0.0], fps / neg))
    return float(np.trapezoid(tpr, fpr))


def compute_pr_auc(y_true: np.ndarray, y_score: np.ndarray) -> float:
    """Compute Average Precision (area under precision-recall curve)."""
    pos = int(np.sum(y_true == 1))
    if pos == 0:
        return 0.0
    order = np.argsort(-y_score, kind="mergesort")
    y_sorted = y_true[order]
    tps = np.cumsum(y_sorted == 1)
    fps = np.cumsum(y_sorted == 0)
    prec = tps / np.maximum(tps + fps, 1)
    rec = tps / pos
    # Step-wise AP (COCO/VOC continuous interpolation)
    mrec = np.concatenate(([0.0], rec, [1.0]))
    mpre = np.concatenate(([1.0], prec, [0.0]))
    for i in range(mpre.size - 1, 0, -1):
        mpre[i - 1] = max(mpre[i - 1], mpre[i])
    idx = np.where(mrec[1:] != mrec[:-1])[0]
    return float(np.sum((mrec[idx + 1] - mrec[idx]) * mpre[idx + 1]))


def cls_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    spec = tn / (tn + fp) if (tn + fp) else 0.0
    acc = (tp + tn) / len(y_true) if len(y_true) else 0.0
    f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0
    return {
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "accuracy": round(acc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "specificity": round(spec, 4),
        "f1": round(f1, 4),
    }


def evaluate_waterlogging() -> dict[str, Any]:
    labels_map: dict[str, str] = {}
    with (IRDID_TEST_DIR / "labels.csv").open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            labels_map[Path(row["image"].strip()).stem] = row["label"].strip()

    rows: list[tuple[Path, int]] = []
    for ip in sorted((IRDID_TEST_DIR / "images").glob("*.*")):
        gt_pos = 1 if labels_map[ip.stem.split("_")[0]] == "waterlogged_road" else 0
        rows.append((ip, gt_pos))

    y_true = np.array([r[1] for r in rows], dtype=np.int32)

    # 1. EfficientNet-B0
    eff_ckpt = ROOT / "models" / "waterlogging" / "waterlogging-cls-best.pt"
    eff = WaterloggingClassifierDetector(
        model_path=eff_ckpt,
        config=DetectorConfig(conf_threshold=0.0, imgsz=224, device="cuda:0"),
    )
    eff.load()
    # Warmup
    first_img = cv2.imread(str(rows[0][0]))
    eff.predict(first_img, camera_id="CAM-EVAL")
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()
    probs: list[float] = []
    t0 = time.perf_counter()
    for img_path, _ in rows:
        img = cv2.imread(str(img_path))
        preds = eff.predict(img, camera_id="CAM-EVAL")
        probs.append(float(preds[0].confidence) if preds else 0.0)
    torch.cuda.synchronize()
    eff_ms = (time.perf_counter() - t0) * 1000.0 / len(rows)
    eff_vram = torch.cuda.max_memory_allocated() / (1024 ** 2)
    probs_arr = np.array(probs, dtype=np.float64)

    eff_thresholds = {}
    for th in (0.25, 0.35, 0.40, 0.50):
        eff_thresholds[f"{th:.2f}"] = cls_metrics(y_true, (probs_arr >= th).astype(np.int32))

    eff_res = {
        "checkpoint": str(eff_ckpt),
        "dataset": str(IRDID_TEST_DIR),
        "num_images": len(rows),
        "positives": int(np.sum(y_true == 1)),
        "negatives": int(np.sum(y_true == 0)),
        "roc_auc": round(compute_roc_auc(y_true, probs_arr), 4),
        "pr_auc": round(compute_pr_auc(y_true, probs_arr), 4),
        "avg_latency_ms": round(eff_ms, 2),
        "peak_vram_mb": round(eff_vram, 2),
        "thresholds": eff_thresholds,
    }
    del eff
    torch.cuda.empty_cache()

    # 2. YOLOv8n waterlogging-road-hazard (class 2 = waterlogging)
    yolo_ckpt = ROOT / "models" / "waterlogging" / "waterlogging-road-hazard-yolov8n.pt"
    yolo = YOLO(str(yolo_ckpt))
    yolo.to("cuda:0")
    torch.cuda.reset_peak_memory_stats()
    max_wl_confs: list[float] = []
    t0 = time.perf_counter()
    for img_path, _ in rows:
        img = cv2.imread(str(img_path))
        res = yolo.predict(img, imgsz=960, conf=0.10, device="cuda:0", verbose=False)[0]
        wl_confs = [float(b.conf.item()) for b in res.boxes if int(b.cls.item()) == 2]
        max_wl_confs.append(max(wl_confs) if wl_confs else 0.0)
    yolo_ms = (time.perf_counter() - t0) * 1000.0 / len(rows)
    yolo_vram = torch.cuda.max_memory_allocated() / (1024 ** 2)
    yolo_arr = np.array(max_wl_confs, dtype=np.float64)

    yolo_thresholds = {}
    for th in (0.25, 0.35, 0.45):
        yolo_thresholds[f"{th:.2f}"] = cls_metrics(y_true, (yolo_arr >= th).astype(np.int32))

    yolo_res = {
        "checkpoint": str(yolo_ckpt),
        "dataset": str(IRDID_TEST_DIR),
        "num_images": len(rows),
        "note": "Image-level classification only; bounding-box mAP NOT EVALUABLE (no bbox GT in IRDID)",
        "avg_latency_ms": round(yolo_ms, 2),
        "peak_vram_mb": round(yolo_vram, 2),
        "thresholds": yolo_thresholds,
    }
    del yolo
    torch.cuda.empty_cache()

    return {"efficientnet_b0": eff_res, "yolov8n_cmird": yolo_res}


def box_iou(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Compute IoU between [N, 4] and [M, 4] xyxy arrays."""
    x1 = np.maximum(a[:, None, 0], b[None, :, 0])
    y1 = np.maximum(a[:, None, 1], b[None, :, 1])
    x2 = np.minimum(a[:, None, 2], b[None, :, 2])
    y2 = np.minimum(a[:, None, 3], b[None, :, 3])
    inter = np.maximum(0.0, x2 - x1) * np.maximum(0.0, y2 - y1)
    area_a = (a[:, 2] - a[:, 0]) * (a[:, 3] - a[:, 1])
    area_b = (b[:, 2] - b[:, 0]) * (b[:, 3] - b[:, 1])
    union = area_a[:, None] + area_b[None, :] - inter
    return np.where(union > 0, inter / union, 0.0)


def evaluate_road_damage_model(ckpt_path: Path, annotations: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    classes = ["longitudinal_crack", "transverse_crack", "alligator_crack", "pothole"]
    model = YOLO(str(ckpt_path))
    model.to("cuda:0")
    img_dir = PHASE3_DIR / "images"

    # Warmup
    first_img = cv2.imread(str(img_dir / next(iter(annotations))))
    for _ in range(5):
        model.predict(first_img, imgsz=640, conf=0.05, device="cuda:0", verbose=False)
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()

    all_preds: dict[str, list[tuple[str, float, np.ndarray]]] = {}
    t0 = time.perf_counter()
    for fname in annotations:
        img = cv2.imread(str(img_dir / fname))
        res = model.predict(img, imgsz=640, conf=0.05, iou=0.45, device="cuda:0", verbose=False)[0]
        preds: list[tuple[str, float, np.ndarray]] = []
        for b in res.boxes:
            cls_id = int(b.cls.item())
            cls_name = model.names.get(cls_id, str(cls_id))
            preds.append((cls_name, float(b.conf.item()), b.xyxy[0].cpu().numpy()))
        all_preds[fname] = preds
    torch.cuda.synchronize()
    avg_ms = (time.perf_counter() - t0) * 1000.0 / len(annotations)
    peak_vram = torch.cuda.max_memory_allocated() / (1024 ** 2)

    def metrics_at(conf_th: float) -> dict[str, Any]:
        per_cls: dict[str, Any] = {}
        tot_tp = tot_fp = tot_fn = 0
        aps: list[float] = []
        for cname in classes:
            gt_by_img: dict[str, np.ndarray] = {}
            npos = 0
            for fname, objs in annotations.items():
                boxes = [o["xyxy"] for o in objs if o["class_name"] == cname]
                if boxes:
                    gt_by_img[fname] = np.array(boxes, dtype=np.float32)
                    npos += len(boxes)

            # Gather predictions >= conf_th sorted by confidence desc
            c_preds: list[tuple[str, float, np.ndarray]] = []
            for fname, plist in all_preds.items():
                for pcls, pconf, pbox in plist:
                    if pcls == cname and pconf >= conf_th:
                        c_preds.append((fname, pconf, pbox))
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
            prec = tp / (tp + fp) if (tp + fp) else 0.0
            rec = tp / (tp + fn) if (tp + fn) else 0.0
            f1 = 2 * prec * rec / (prec + rec) if (prec + rec) else 0.0

            ap50 = 0.0
            if npos > 0 and len(c_preds) > 0:
                cum_tp = np.cumsum(tp_arr)
                cum_fp = np.cumsum(fp_arr)
                rec_curve = cum_tp / npos
                prec_curve = cum_tp / np.maximum(cum_tp + cum_fp, 1e-9)
                mrec = np.concatenate(([0.0], rec_curve, [1.0]))
                mpre = np.concatenate(([0.0], prec_curve, [0.0]))
                for i in range(mpre.size - 1, 0, -1):
                    mpre[i - 1] = max(mpre[i - 1], mpre[i])
                idx_r = np.where(mrec[1:] != mrec[:-1])[0]
                ap50 = float(np.sum((mrec[idx_r + 1] - mrec[idx_r]) * mpre[idx_r + 1]))

            if npos > 0:
                aps.append(ap50)
            tot_tp += tp
            tot_fp += fp
            tot_fn += fn
            per_cls[cname] = {
                "gt_count": npos,
                "tp": tp,
                "fp": fp,
                "fn": fn,
                "precision": round(prec, 4),
                "recall": round(rec, 4),
                "f1": round(f1, 4),
                "ap50": round(ap50, 4),
            }

        ov_p = tot_tp / (tot_tp + tot_fp) if (tot_tp + tot_fp) else 0.0
        ov_r = tot_tp / (tot_tp + tot_fn) if (tot_tp + tot_fn) else 0.0
        ov_f1 = 2 * ov_p * ov_r / (ov_p + ov_r) if (ov_p + ov_r) else 0.0
        map50 = sum(aps) / len(aps) if aps else 0.0
        return {
            "overall": {
                "tp": tot_tp,
                "fp": tot_fp,
                "fn": tot_fn,
                "precision": round(ov_p, 4),
                "recall": round(ov_r, 4),
                "f1": round(ov_f1, 4),
                "map50_present_classes": round(map50, 4),
            },
            "per_class": per_cls,
        }

    thresholds = {f"{th:.2f}": metrics_at(th) for th in (0.15, 0.20, 0.25, 0.35)}
    del model
    torch.cuda.empty_cache()
    return {
        "checkpoint": str(ckpt_path),
        "dataset": str(PHASE3_DIR),
        "num_images": len(annotations),
        "total_gt_boxes": sum(len(v) for v in annotations.values()),
        "avg_latency_ms": round(avg_ms, 2),
        "fps": round(1000.0 / avg_ms, 2) if avg_ms > 0 else 0.0,
        "peak_vram_mb": round(peak_vram, 2),
        "thresholds": thresholds,
    }


def main() -> None:
    wl = evaluate_waterlogging()
    with (PHASE3_DIR / "annotations.json").open("r", encoding="utf-8") as f:
        annotations = json.load(f)

    rd = {}
    for name, fname in (
        ("rdd2022_baseline", "rdd2022-yolov8s.pt"),
        ("rdd2022_p2_E", "rdd2022-yolov8s-p2-E.pt"),
        ("rdd2022_india_ft", "rdd2022-yolov8s-india-ft.pt"),
    ):
        rd[name] = evaluate_road_damage_model(ROOT / "models" / "road-damage" / fname, annotations)

    payload = {
        "device": torch.cuda.get_device_name(0),
        "waterlogging": wl,
        "road_damage": rd,
    }
    OUT_JSON.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print("WROTE", OUT_JSON)
    print("EFF:", json.dumps(wl["efficientnet_b0"]["thresholds"]["0.40"]), "ROC:", wl["efficientnet_b0"]["roc_auc"], "PR:", wl["efficientnet_b0"]["pr_auc"])
    print("WL_YOLO:", json.dumps(wl["yolov8n_cmird"]["thresholds"]["0.25"]))
    for k, v in rd.items():
        print(k, "@0.25:", json.dumps(v["thresholds"]["0.25"]["overall"]), "fps:", v["fps"])


if __name__ == "__main__":
    main()
