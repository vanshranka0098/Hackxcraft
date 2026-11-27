"""
MargDarshak — Phase 2 Controlled Ablation Pipeline (Experiments A-D, then E)

Preserves all existing artifacts (`rdd2022-yolov8s.pt`, `rdd2022-yolov8s-india-ft.pt`,
and previous `runs/`). Stores all Phase 2 runs under `datasets/indian-road-audit/phase2_runs/`
and checkpoints under `edge-ai/models/pretrained/rdd2022-yolov8s-p2-*.pt`.
"""

from __future__ import annotations

import hashlib
import json
import shutil
import statistics
import sys
import time
from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np
import torch
from ultralytics import YOLO

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from finetune_road_damage import CLASSES, CLASS_TO_ID, compute_ap, compute_iou  # noqa: E402

P2_THRESHOLDS = [0.10, 0.15, 0.20, 0.25, 0.30]


def evaluate_p2(weights_path: Path, gt_subset: Dict[str, List[dict]], images_dir: Path) -> dict:
    model = YOLO(str(weights_path))
    fnames = sorted(gt_subset.keys())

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

    sweep = {}
    cm_labels = CLASSES + ["background"]
    cm = {r: {c: 0 for c in cm_labels} for r in cm_labels}
    tp_confs: List[float] = []
    fp_confs: List[float] = []

    for th in P2_THRESHOLDS:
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
                    if th == 0.10:
                        tp_confs.append(p["conf"])
                    if th == 0.25:
                        cm[cls][cls] += 1
                else:
                    stats[cls]["fp"] += 1
                    if th == 0.10:
                        fp_confs.append(p["conf"])
                    if th == 0.25:
                        best_other_cls = "background"
                        best_other_iou = 0.0
                        for g in gt_objs:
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
        sweep[f"{th:.2f}"] = {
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
        "conf_dist_010": {
            "tp_mean": statistics.mean(tp_confs) if tp_confs else 0.0,
            "tp_median": statistics.median(tp_confs) if tp_confs else 0.0,
            "fp_mean": statistics.mean(fp_confs) if fp_confs else 0.0,
            "fp_median": statistics.median(fp_confs) if fp_confs else 0.0,
        },
        "mAP50": float(np.mean(list(ap50.values()))),
        "mAP50_95": float(np.mean(list(ap50_95.values()))),
        "per_class_ap50": ap50,
        "per_class_ap50_95": ap50_95,
    }


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    audit_dir = root / "datasets" / "indian-road-audit"
    yolo_dir = audit_dir / "yolo_ft"
    p2_runs = audit_dir / "phase2_runs"
    p2_runs.mkdir(parents=True, exist_ok=True)
    pretrained_dir = root / "edge-ai" / "models" / "pretrained"
    baseline_weights = pretrained_dir / "rdd2022-yolov8s.pt"

    train_files = sorted(p.name for p in (yolo_dir / "images" / "train").glob("*.jpg"))
    val_files = sorted(p.name for p in (yolo_dir / "images" / "val").glob("*.jpg"))
    assert len(train_files) == 111 and len(val_files) == 39
    assert set(train_files).isdisjoint(set(val_files))
    tr_sha = {hashlib.sha256((yolo_dir / "images" / "train" / fn).read_bytes()).hexdigest() for fn in train_files}
    va_sha = {hashlib.sha256((yolo_dir / "images" / "val" / fn).read_bytes()).hexdigest() for fn in val_files}
    assert tr_sha.isdisjoint(va_sha), "SHA-256 leakage!"
    print(f"Verified split: train={len(train_files)}, val={len(val_files)}, 0 filename & 0 SHA-256 overlap.")

    gt_by_img = json.loads((audit_dir / "annotations.json").read_text(encoding="utf-8"))
    val_gt = {fn: gt_by_img[fn] for fn in val_files}

    std_yaml = yolo_dir / "data.yaml"
    ovr_yaml = yolo_dir / "data_oversampled.yaml"

    # Controlled A, B, C, D ablations (each isolates one factor)
    ablation_configs = [
        {
            "key": "exp_A_low_lr",
            "ckpt": "rdd2022-yolov8s-p2-A.pt",
            "data": std_yaml,
            "freeze": 0,
            "lr0": 0.0001,
            "mosaic": 1.0,
            "erasing": 0.4,
            "hsv_s": 0.7,
            "hsv_v": 0.4,
            "scale": 0.5,
        },
        {
            "key": "exp_B_frozen_backbone",
            "ckpt": "rdd2022-yolov8s-p2-B.pt",
            "data": std_yaml,
            "freeze": 10,
            "lr0": 0.0001,
            "mosaic": 1.0,
            "erasing": 0.4,
            "hsv_s": 0.7,
            "hsv_v": 0.4,
            "scale": 0.5,
        },
        {
            "key": "exp_C_class_aware_sampling",
            "ckpt": "rdd2022-yolov8s-p2-C.pt",
            "data": ovr_yaml,
            "freeze": 10,
            "lr0": 0.0001,
            "mosaic": 1.0,
            "erasing": 0.4,
            "hsv_s": 0.7,
            "hsv_v": 0.4,
            "scale": 0.5,
        },
        {
            "key": "exp_D_gentle_aug",
            "ckpt": "rdd2022-yolov8s-p2-D.pt",
            "data": std_yaml,
            "freeze": 10,
            "lr0": 0.0001,
            "mosaic": 0.0,
            "erasing": 0.0,
            "hsv_s": 0.3,
            "hsv_v": 0.2,
            "scale": 0.2,
        },
    ]

    results_all = {
        "baseline": evaluate_p2(baseline_weights, val_gt, audit_dir / "images"),
        "phase1": evaluate_p2(pretrained_dir / "rdd2022-yolov8s-india-ft.pt", val_gt, audit_dir / "images"),
    }

    for cfg in ablation_configs:
        print(f"\n>>> Running {cfg['key']} <<<")
        model = YOLO(str(baseline_weights))
        t0 = time.perf_counter()
        res = model.train(
            data=str(cfg["data"]),
            epochs=30,
            patience=10,
            batch=8,
            imgsz=640,
            freeze=cfg["freeze"],
            optimizer="AdamW",
            lr0=cfg["lr0"],
            lrf=0.1,
            warmup_epochs=1.0,
            weight_decay=0.001,
            cos_lr=True,
            mosaic=cfg["mosaic"],
            erasing=cfg["erasing"],
            hsv_h=0.01,
            hsv_s=cfg["hsv_s"],
            hsv_v=cfg["hsv_v"],
            scale=cfg["scale"],
            fliplr=0.5,
            amp=True,
            workers=0,
            device=0,
            seed=42,
            deterministic=True,
            project=str(p2_runs),
            name=cfg["key"],
            exist_ok=True,
            verbose=False,
        )
        train_sec = time.perf_counter() - t0
        out_pt = pretrained_dir / cfg["ckpt"]
        shutil.copy2(Path(res.save_dir) / "weights" / "best.pt", out_pt)
        del model
        torch.cuda.empty_cache()

        ev = evaluate_p2(out_pt, val_gt, audit_dir / "images")
        ev["train_seconds"] = train_sec
        results_all[cfg["key"]] = ev
        o25 = ev["sweep"]["0.25"]["overall"]
        print(f"[{cfg['key']}] mAP50={ev['mAP50']:.4f} mAP50-95={ev['mAP50_95']:.4f} | @0.25 P={o25['precision']:.4f} R={o25['recall']:.4f} F1={o25['f1']:.4f}")

    # Experiment E: combine only the winning factors from A-D:
    # Check if oversampling (C) beat B, otherwise use std_yaml; use freeze=6 + lr0=8e-5 + gentle aug (mosaic=0, erasing=0)
    use_ovr = results_all["exp_C_class_aware_sampling"]["mAP50"] > results_all["exp_B_frozen_backbone"]["mAP50"]
    e_data = ovr_yaml if use_ovr else std_yaml
    print(f"\n>>> Running exp_E_best_combined (use_oversampling={use_ovr}) <<<")
    model_e = YOLO(str(baseline_weights))
    t0 = time.perf_counter()
    res_e = model_e.train(
        data=str(e_data),
        epochs=30,
        patience=10,
        batch=8,
        imgsz=640,
        freeze=8,
        optimizer="AdamW",
        lr0=0.00008,
        lrf=0.1,
        warmup_epochs=1.0,
        weight_decay=0.001,
        cos_lr=True,
        mosaic=0.0,
        erasing=0.0,
        hsv_h=0.01,
        hsv_s=0.3,
        hsv_v=0.2,
        scale=0.2,
        fliplr=0.5,
        amp=True,
        workers=0,
        device=0,
        seed=42,
        deterministic=True,
        project=str(p2_runs),
        name="exp_E_best_combined",
        exist_ok=True,
        verbose=False,
    )
    train_sec_e = time.perf_counter() - t0
    out_pt_e = pretrained_dir / "rdd2022-yolov8s-p2-E.pt"
    shutil.copy2(Path(res_e.save_dir) / "weights" / "best.pt", out_pt_e)
    del model_e
    torch.cuda.empty_cache()

    ev_e = evaluate_p2(out_pt_e, val_gt, audit_dir / "images")
    ev_e["train_seconds"] = train_sec_e
    ev_e["used_oversampling"] = use_ovr
    results_all["exp_E_best_combined"] = ev_e

    (p2_runs / "phase2_ablation_results.json").write_text(json.dumps(results_all, indent=2), encoding="utf-8")

    print("\n================ PHASE 2 SUMMARY ================")
    for name, d in results_all.items():
        o25 = d["sweep"]["0.25"]["overall"]
        o20 = d["sweep"]["0.20"]["overall"]
        print(
            f"{name:28s} | mAP50={d['mAP50']:.4f} mAP50-95={d['mAP50_95']:.4f} | "
            f"@0.25 P={o25['precision']:.3f} R={o25['recall']:.3f} F1={o25['f1']:.3f} | "
            f"@0.20 F1={o20['f1']:.3f} | {d['avg_ms']:.1f}ms ({d['fps']:.1f} FPS)"
        )


if __name__ == "__main__":
    main()
