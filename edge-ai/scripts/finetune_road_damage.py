"""
Reproducible Road-Damage Fine-Tuning & Held-Out Evaluation Pipeline.

Prepares a leak-free stratified train/val split from `datasets/indian-road-audit/`,
fine-tunes `edge-ai/models/pretrained/rdd2022-yolov8s.pt` on GPU without modifying
the frozen baseline weights, saves the candidate checkpoint separately, and
evaluates both models on the identical held-out validation images.
"""

from __future__ import annotations

import hashlib
import json
import random
import shutil
import statistics
import time
from collections import Counter
from pathlib import Path
from typing import Dict, List, Tuple

import cv2
import numpy as np
import torch
from ultralytics import YOLO

CLASSES = ["longitudinal_crack", "transverse_crack", "alligator_crack", "pothole"]
CLASS_TO_ID = {name: idx for idx, name in enumerate(CLASSES)}
THRESHOLDS = [0.15, 0.20, 0.25, 0.30, 0.40, 0.50]


def compute_iou(box_a: List[float], box_b: List[float]) -> float:
    ax1, ay1, ax2, ay2 = box_a
    bx1, by1, bx2, by2 = box_b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def compute_ap(recalls: np.ndarray, precisions: np.ndarray) -> float:
    mrec = np.concatenate(([0.0], recalls, [1.0]))
    mpre = np.concatenate(([1.0], precisions, [0.0]))
    for i in range(mpre.size - 1, 0, -1):
        mpre[i - 1] = np.maximum(mpre[i - 1], mpre[i])
    idx = np.where(mrec[1:] != mrec[:-1])[0]
    return float(np.sum((mrec[idx + 1] - mrec[idx]) * mpre[idx + 1]))


def stratified_split(
    gt_by_img: Dict[str, List[dict]], val_ratio: float = 0.25, seed: int = 42
) -> Tuple[List[str], List[str]]:
    """Split images into disjoint train/val sets preserving rare classes and negatives."""
    rng = random.Random(seed)
    assigned: Dict[str, str] = {}

    def _split_bucket(candidates: List[str]) -> None:
        pool = [fn for fn in candidates if fn not in assigned]
        rng.shuffle(pool)
        n_val = max(1, round(len(pool) * val_ratio)) if len(pool) >= 2 else 0
        for fn in pool[:n_val]:
            assigned[fn] = "val"
        for fn in pool[n_val:]:
            assigned[fn] = "train"

    # Rarest class first so transverse_crack is represented in both train and val
    for cls in ("transverse_crack", "pothole", "longitudinal_crack", "alligator_crack"):
        _split_bucket([fn for fn, objs in gt_by_img.items() if any(o["class_name"] == cls for o in objs)])
    # Negative (no-damage) images
    _split_bucket([fn for fn, objs in gt_by_img.items() if len(objs) == 0])

    train_files = sorted(fn for fn, sp in assigned.items() if sp == "train")
    val_files = sorted(fn for fn, sp in assigned.items() if sp == "val")
    assert set(train_files).isdisjoint(set(val_files)), "Train/val filename leakage!"
    assert len(train_files) + len(val_files) == len(gt_by_img)
    return train_files, val_files


def prepare_yolo_dataset(
    audit_dir: Path, gt_by_img: Dict[str, List[dict]], train_files: List[str], val_files: List[str]
) -> Path:
    yolo_dir = audit_dir / "yolo_ft"
    if yolo_dir.exists():
        shutil.rmtree(yolo_dir)

    for split, files in (("train", train_files), ("val", val_files)):
        img_out = yolo_dir / "images" / split
        lbl_out = yolo_dir / "labels" / split
        img_out.mkdir(parents=True, exist_ok=True)
        lbl_out.mkdir(parents=True, exist_ok=True)

        for fn in files:
            src_img = audit_dir / "images" / fn
            shutil.copy2(src_img, img_out / fn)
            img = cv2.imread(str(src_img))
            ih, iw = img.shape[:2]
            lines = []
            for obj in gt_by_img[fn]:
                cls_id = CLASS_TO_ID[obj["class_name"]]
                x1, y1, x2, y2 = obj["xyxy"]
                xc = ((x1 + x2) / 2.0) / iw
                yc = ((y1 + y2) / 2.0) / ih
                bw = (x2 - x1) / iw
                bh = (y2 - y1) / ih
                lines.append(f"{cls_id} {xc:.6f} {yc:.6f} {bw:.6f} {bh:.6f}")
            (lbl_out / f"{Path(fn).stem}.txt").write_text("\n".join(lines), encoding="utf-8")

    # Verify SHA-256 disjointness
    tr_hashes = {hashlib.sha256((yolo_dir / "images" / "train" / fn).read_bytes()).hexdigest() for fn in train_files}
    va_hashes = {hashlib.sha256((yolo_dir / "images" / "val" / fn).read_bytes()).hexdigest() for fn in val_files}
    assert tr_hashes.isdisjoint(va_hashes), "SHA-256 overlap between train and val!"

    data_yaml = yolo_dir / "data.yaml"
    data_yaml.write_text(
        f"path: {yolo_dir.resolve().as_posix()}\n"
        "train: images/train\n"
        "val: images/val\n"
        "names:\n"
        "  0: longitudinal_crack\n"
        "  1: transverse_crack\n"
        "  2: alligator_crack\n"
        "  3: pothole\n",
        encoding="utf-8",
    )
    return data_yaml


def evaluate_model(
    weights_path: Path, gt_subset: Dict[str, List[dict]], images_dir: Path
) -> dict:
    model = YOLO(str(weights_path))
    fnames = sorted(gt_subset.keys())

    # Warmup
    first = cv2.imread(str(images_dir / fnames[0]))
    for _ in range(5):
        model.predict(first, conf=0.05, iou=0.45, imgsz=640, device="cuda:0", verbose=False)
    torch.cuda.synchronize()
    torch.cuda.reset_peak_memory_stats()

    latencies: List[float] = []
    preds_by_img: Dict[str, List[dict]] = {}
    for fn in fnames:
        img = cv2.imread(str(images_dir / fn))
        torch.cuda.synchronize()
        ta = time.perf_counter()
        res = model.predict(img, conf=0.05, iou=0.45, imgsz=640, device="cuda:0", verbose=False)[0]
        torch.cuda.synchronize()
        latencies.append((time.perf_counter() - ta) * 1000.0)

        plist = []
        if res.boxes is not None and len(res.boxes) > 0:
            for box, cf, cl in zip(
                res.boxes.xyxy.cpu().tolist(),
                res.boxes.conf.cpu().tolist(),
                res.boxes.cls.cpu().tolist(),
            ):
                cname = str(model.names[int(cl)])
                if cname in CLASS_TO_ID:
                    plist.append({"class_name": cname, "conf": float(cf), "xyxy": [float(v) for v in box]})
        preds_by_img[fn] = plist

    vram_alloc = torch.cuda.max_memory_allocated() / (1024 * 1024)
    vram_res = torch.cuda.max_memory_reserved() / (1024 * 1024)
    avg_ms = statistics.mean(latencies)
    med_ms = statistics.median(latencies)

    # Evaluate threshold sweep & confusion matrix at 0.25
    sweep = {}
    cm_labels = CLASSES + ["background"]
    cm = {r: {c: 0 for c in cm_labels} for r in cm_labels}

    for th in THRESHOLDS:
        stats = {c: {"tp": 0, "fp": 0, "fn": 0} for c in CLASSES}
        for fn, gt_objs in gt_subset.items():
            preds = sorted([p for p in preds_by_img[fn] if p["conf"] >= th], key=lambda x: x["conf"], reverse=True)
            matched_gt = set()
            for p in preds:
                cls = p["class_name"]
                best_iou, best_gi = 0.0, -1
                for gi, g in enumerate(gt_objs):
                    if gi in matched_gt or g["class_name"] != cls:
                        continue
                    iou = compute_iou(p["xyxy"], g["xyxy"])
                    if iou >= 0.50 and iou > best_iou:
                        best_iou, best_gi = iou, gi
                if best_gi >= 0:
                    matched_gt.add(best_gi)
                    stats[cls]["tp"] += 1
                    if th == 0.25:
                        cm[cls][cls] += 1
                else:
                    stats[cls]["fp"] += 1
                    if th == 0.25:
                        # Check if FP overlaps a different-class GT box (class confusion) or background
                        best_other_iou, best_other_cls = 0.0, "background"
                        for gi, g in enumerate(gt_objs):
                            iou = compute_iou(p["xyxy"], g["xyxy"])
                            if iou >= 0.50 and iou > best_other_iou:
                                best_other_iou = iou
                                best_other_cls = g["class_name"]
                        cm[best_other_cls][cls] += 1
            for gi, g in enumerate(gt_objs):
                if gi not in matched_gt:
                    stats[g["class_name"]]["fn"] += 1
                    if th == 0.25:
                        cm[g["class_name"]]["background"] += 1

        def _prf(tp: int, fp: int, fn: int) -> dict:
            p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
            r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
            f1 = (2 * p * r / (p + r)) if (p + r) > 0 else 0.0
            return {"tp": tp, "fp": fp, "fn": fn, "precision": p, "recall": r, "f1": f1}

        tp_all = sum(v["tp"] for v in stats.values())
        fp_all = sum(v["fp"] for v in stats.values())
        fn_all = sum(v["fn"] for v in stats.values())
        sweep[str(th)] = {
            "overall": _prf(tp_all, fp_all, fn_all),
            "per_class": {c: _prf(stats[c]["tp"], stats[c]["fp"], stats[c]["fn"]) for c in CLASSES},
        }

    # mAP@0.50 and mAP@0.50:0.95
    iou_range = [0.50 + 0.05 * i for i in range(10)]
    ap_by_class_iou = {c: [] for c in CLASSES}
    for iou_th in iou_range:
        for cls in CLASSES:
            cls_preds = []
            gt_count = 0
            gt_matched = {}
            for fn, gt_objs in gt_subset.items():
                cls_gts = [g for g in gt_objs if g["class_name"] == cls]
                gt_count += len(cls_gts)
                gt_matched[fn] = [False] * len(cls_gts)
                for p in preds_by_img[fn]:
                    if p["class_name"] == cls:
                        cls_preds.append((fn, p["conf"], p["xyxy"]))
            if gt_count == 0:
                ap_by_class_iou[cls].append(0.0)
                continue
            cls_preds.sort(key=lambda x: x[1], reverse=True)
            tp = np.zeros(len(cls_preds), dtype=np.float64)
            fp = np.zeros(len(cls_preds), dtype=np.float64)
            for idx, (fn, _, pbox) in enumerate(cls_preds):
                cls_gts = [g for g in gt_subset[fn] if g["class_name"] == cls]
                best_iou, best_gi = 0.0, -1
                for gi, g in enumerate(cls_gts):
                    if gt_matched[fn][gi]:
                        continue
                    iou = compute_iou(pbox, g["xyxy"])
                    if iou >= iou_th and iou > best_iou:
                        best_iou, best_gi = iou, gi
                if best_gi >= 0:
                    gt_matched[fn][best_gi] = True
                    tp[idx] = 1.0
                else:
                    fp[idx] = 1.0
            tp_cum = np.cumsum(tp)
            fp_cum = np.cumsum(fp)
            ap_by_class_iou[cls].append(compute_ap(tp_cum / gt_count, tp_cum / np.maximum(tp_cum + fp_cum, 1e-12)))

    ap50 = {c: ap_by_class_iou[c][0] for c in CLASSES}
    ap50_95 = {c: float(np.mean(ap_by_class_iou[c])) for c in CLASSES}
    del model
    torch.cuda.empty_cache()

    return {
        "weights_mb": weights_path.stat().st_size / (1024 * 1024),
        "avg_ms": avg_ms,
        "med_ms": med_ms,
        "fps": 1000.0 / avg_ms,
        "vram_alloc_mb": vram_alloc,
        "vram_res_mb": vram_res,
        "sweep": sweep,
        "confusion_matrix_025": cm,
        "mAP50": float(np.mean(list(ap50.values()))),
        "mAP50_95": float(np.mean(list(ap50_95.values()))),
        "per_class_ap50": ap50,
        "per_class_ap50_95": ap50_95,
    }


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    audit_dir = root / "datasets" / "indian-road-audit"
    baseline_weights = root / "edge-ai" / "models" / "pretrained" / "rdd2022-yolov8s.pt"
    ft_weights = root / "edge-ai" / "models" / "pretrained" / "rdd2022-yolov8s-india-ft.pt"

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU required for fine-tuning.")

    gt_by_img = json.loads((audit_dir / "annotations.json").read_text(encoding="utf-8"))
    train_files, val_files = stratified_split(gt_by_img, val_ratio=0.25, seed=42)
    data_yaml = prepare_yolo_dataset(audit_dir, gt_by_img, train_files, val_files)

    train_cnt = Counter(o["class_name"] for fn in train_files for o in gt_by_img[fn])
    val_cnt = Counter(o["class_name"] for fn in val_files for o in gt_by_img[fn])
    print(f"Split: train={len(train_files)} imgs ({sum(train_cnt.values())} boxes: {dict(train_cnt)})")
    print(f"Split: val={len(val_files)} imgs ({sum(val_cnt.values())} boxes: {dict(val_cnt)})")

    # Fine-tune on train split only (never touching baseline_weights)
    run_dir = audit_dir / "runs"
    model = YOLO(str(baseline_weights))
    t0 = time.perf_counter()
    results = model.train(
        data=str(data_yaml),
        epochs=35,
        patience=12,
        batch=8,
        imgsz=640,
        optimizer="AdamW",
        lr0=0.0005,
        cos_lr=True,
        amp=True,
        workers=0,
        device=0,
        seed=42,
        deterministic=True,
        project=str(run_dir),
        name="rdd2022_india_ft",
        exist_ok=True,
        verbose=False,
    )
    train_sec = time.perf_counter() - t0
    best_pt = Path(results.save_dir) / "weights" / "best.pt"
    assert best_pt.exists(), f"Missing trained best.pt at {best_pt}"
    shutil.copy2(best_pt, ft_weights)
    print(f"Fine-tuning finished in {train_sec:.1f}s -> saved {ft_weights}")

    # Evaluate BOTH frozen baseline and fine-tuned checkpoint on the exact same held-out val split
    val_gt = {fn: gt_by_img[fn] for fn in val_files}
    baseline_res = evaluate_model(baseline_weights, val_gt, audit_dir / "images")
    ft_res = evaluate_model(ft_weights, val_gt, audit_dir / "images")

    summary = {
        "train_images": len(train_files),
        "val_images": len(val_files),
        "train_boxes": dict(train_cnt),
        "val_boxes": dict(val_cnt),
        "train_seconds": train_sec,
        "baseline": baseline_res,
        "finetuned": ft_res,
    }
    (audit_dir / "finetune_comparison.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")

    for label, res in (("FROZEN BASELINE", baseline_res), ("FINE-TUNED", ft_res)):
        o = res["sweep"]["0.25"]["overall"]
        print(
            f"\n=== {label} (held-out val={len(val_files)} imgs, {sum(val_cnt.values())} boxes) ===\n"
            f"conf=0.25 -> P={o['precision']:.4f} R={o['recall']:.4f} F1={o['f1']:.4f} (TP={o['tp']} FP={o['fp']} FN={o['fn']})\n"
            f"mAP@0.50={res['mAP50']:.4f} | mAP@0.50:0.95={res['mAP50_95']:.4f} | avg={res['avg_ms']:.1f}ms ({res['fps']:.1f} FPS)"
        )
        for c in CLASSES:
            m = res["sweep"]["0.25"]["per_class"][c]
            print(f"  {c:20s}: P={m['precision']:.4f} R={m['recall']:.4f} AP@50={res['per_class_ap50'][c]:.4f}")
        print("Confusion matrix (rows=GT, cols=Pred):", res["confusion_matrix_025"])


if __name__ == "__main__":
    main()
