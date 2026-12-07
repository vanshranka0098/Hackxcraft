"""
MargDarshak — Phase 4: Detailed Error Analysis & Exp E vs Baseline Audit

Analyzes predictions of Baseline, Exp C, Exp D, and Exp E on the 200-image
Phase 3 independent Indian road test set (`datasets/indian-road-audit/phase3_validation/`).

Categorizes every prediction into:
  - tp (IoU >= 0.50, same class)
  - duplicate (IoU >= 0.50, same class, GT already matched)
  - class_confusion (IoU >= 0.50, different GT class)
  - poor_localization (0.10 <= IoU < 0.50 with any GT box)
  - background_fp (IoU < 0.10 with all GT boxes)
and categorizes missed GT boxes by relative area (small < 1%, medium 1-5%, large >= 5%).
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np
import torch
from ultralytics import YOLO

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from finetune_road_damage import CLASSES, CLASS_TO_ID, compute_iou  # noqa: E402


def draw_vis(img_bgr: np.ndarray, gt_objs: List[dict], preds: List[dict], header: str) -> np.ndarray:
    vis = img_bgr.copy()
    for g in gt_objs:
        x1, y1, x2, y2 = [int(round(v)) for v in g["xyxy"]]
        cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 200, 0), 2)
        cv2.putText(vis, f"GT:{g['class_name']}", (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 200, 0), 2)
    for p in preds:
        x1, y1, x2, y2 = [int(round(v)) for v in p["xyxy"]]
        cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 60, 255), 2)
        cv2.putText(vis, f"P:{p['class_name']} {p['conf']:.2f}", (x1, min(vis.shape[0] - 8, y2 + 16)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 60, 255), 2)
    cv2.putText(vis, header, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.60, (255, 255, 0), 2)
    return vis


def analyze_model(
    name: str,
    weights_path: Path,
    gt_by_img: Dict[str, List[dict]],
    imgs_dir: Path,
    conf_th: float = 0.25,
) -> dict:
    model = YOLO(str(weights_path))
    preds_by_img: Dict[str, List[dict]] = {}
    for fn in sorted(gt_by_img.keys()):
        img = cv2.imread(str(imgs_dir / fn))
        res = model.predict(img, conf=conf_th, iou=0.45, imgsz=640, device="cuda:0", verbose=False)[0]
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
        preds_by_img[fn] = sorted(plist, key=lambda x: x["conf"], reverse=True)
    del model
    torch.cuda.empty_cache()

    err_counts = Counter()
    per_class_err = {c: Counter() for c in CLASSES}
    fn_size_bins = Counter()
    matched_gt_keys = set()
    img_summaries = {}

    for fn, gt_objs in gt_by_img.items():
        img = cv2.imread(str(imgs_dir / fn))
        img_area = float(img.shape[0] * img.shape[1])
        preds = preds_by_img[fn]
        matched_gt = set()
        img_tags = Counter()

        for p in preds:
            cls = p["class_name"]
            # 1. Exact class match >= 0.50
            best_iou, best_gi = 0.0, -1
            for gi, g in enumerate(gt_objs):
                if gi in matched_gt or g["class_name"] != cls:
                    continue
                iou = compute_iou(p["xyxy"], g["xyxy"])
                if iou >= 0.50 and iou > best_iou:
                    best_iou, best_gi = iou, gi

            if best_gi >= 0:
                matched_gt.add(best_gi)
                matched_gt_keys.add((fn, best_gi))
                err_counts["tp"] += 1
                per_class_err[cls]["tp"] += 1
                img_tags["tp"] += 1
                continue

            # 2. Duplicate on already-matched same-class GT
            is_dup = any(
                gi in matched_gt and g["class_name"] == cls and compute_iou(p["xyxy"], g["xyxy"]) >= 0.50
                for gi, g in enumerate(gt_objs)
            )
            if is_dup:
                err_counts["duplicate_fp"] += 1
                per_class_err[cls]["duplicate_fp"] += 1
                img_tags["duplicate_fp"] += 1
                continue

            # 3. Class confusion (IoU >= 0.50 with different class)
            is_conf = any(
                g["class_name"] != cls and compute_iou(p["xyxy"], g["xyxy"]) >= 0.50
                for g in gt_objs
            )
            if is_conf:
                err_counts["class_confusion_fp"] += 1
                per_class_err[cls]["class_confusion_fp"] += 1
                img_tags["class_confusion_fp"] += 1
                continue

            # 4. Poor localization (0.10 <= IoU < 0.50 with any GT)
            max_any_iou = max((compute_iou(p["xyxy"], g["xyxy"]) for g in gt_objs), default=0.0)
            if max_any_iou >= 0.10:
                err_counts["poor_localization_fp"] += 1
                per_class_err[cls]["poor_localization_fp"] += 1
                img_tags["poor_localization_fp"] += 1
            else:
                err_counts["background_fp"] += 1
                per_class_err[cls]["background_fp"] += 1
                img_tags["background_fp"] += 1

        for gi, g in enumerate(gt_objs):
            if gi not in matched_gt:
                err_counts["fn"] += 1
                per_class_err[g["class_name"]]["fn"] += 1
                img_tags["fn"] += 1
                gx1, gy1, gx2, gy2 = g["xyxy"]
                rel = ((gx2 - gx1) * (gy2 - gy1)) / img_area
                if rel < 0.01:
                    fn_size_bins["small_<1%"] += 1
                elif rel < 0.05:
                    fn_size_bins["medium_1-5%"] += 1
                else:
                    fn_size_bins["large_>=5%"] += 1

        img_summaries[fn] = dict(img_tags)

    return {
        "error_breakdown": dict(err_counts),
        "per_class_errors": {c: dict(per_class_err[c]) for c in CLASSES},
        "fn_size_bins": dict(fn_size_bins),
        "matched_gt_keys": matched_gt_keys,
        "preds_by_img": preds_by_img,
        "img_summaries": img_summaries,
    }


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    audit_dir = root / "datasets" / "indian-road-audit"
    p3_dir = audit_dir / "phase3_validation"
    p3_imgs = p3_dir / "images"
    out_dir = audit_dir / "phase4_error_analysis"
    vis_dir = out_dir / "visuals"
    for sub in ("false_positives", "false_negatives", "poor_localization", "expE_gains", "expE_extra_fps"):
        (vis_dir / sub).mkdir(parents=True, exist_ok=True)

    gt_by_img = json.loads((p3_dir / "annotations.json").read_text(encoding="utf-8"))
    pretrained = root / "edge-ai" / "models" / "pretrained"
    models = {
        "baseline": pretrained / "rdd2022-yolov8s.pt",
        "exp_C": pretrained / "rdd2022-yolov8s-p2-C.pt",
        "exp_D": pretrained / "rdd2022-yolov8s-p2-D.pt",
        "exp_E": pretrained / "rdd2022-yolov8s-p2-E.pt",
    }

    analyses = {}
    for name, wpath in models.items():
        res = analyze_model(name, wpath, gt_by_img, p3_imgs, conf_th=0.25)
        analyses[name] = res
        print(f"=== {name} @ 0.25 ===")
        print("  breakdown:", res["error_breakdown"])
        print("  fn_size_bins:", res["fn_size_bins"])
        for c, d in res["per_class_errors"].items():
            if d:
                print(f"    {c:20s}: {d}")

    # Exp E vs Baseline head-to-head comparison
    b_hits = analyses["baseline"]["matched_gt_keys"]
    e_hits = analyses["exp_E"]["matched_gt_keys"]
    only_e = sorted(e_hits - b_hits)
    only_b = sorted(b_hits - e_hits)
    both = sorted(b_hits & e_hits)
    only_e_cls = Counter(gt_by_img[fn][gi]["class_name"] for fn, gi in only_e)
    only_b_cls = Counter(gt_by_img[fn][gi]["class_name"] for fn, gi in only_b)
    print(f"\nExp E vs Baseline GT hits: both={len(both)}, only_E={len(only_e)} {dict(only_e_cls)}, only_Baseline={len(only_b)} {dict(only_b_cls)}")

    # Save visual examples
    saved = Counter()
    for fn in sorted(gt_by_img.keys()):
        img = cv2.imread(str(p3_imgs / fn))
        gt_objs = gt_by_img[fn]
        e_sum = analyses["exp_E"]["img_summaries"][fn]
        b_sum = analyses["baseline"]["img_summaries"][fn]
        e_preds = analyses["exp_E"]["preds_by_img"][fn]
        b_preds = analyses["baseline"]["preds_by_img"][fn]

        if e_sum.get("background_fp", 0) > 0 and saved["fp"] < 10:
            cv2.imwrite(str(vis_dir / "false_positives" / fn), draw_vis(img, gt_objs, e_preds, f"ExpE BG_FP={e_sum['background_fp']}"))
            saved["fp"] += 1
        if e_sum.get("fn", 0) > 0 and e_sum.get("tp", 0) == 0 and saved["fn"] < 10:
            cv2.imwrite(str(vis_dir / "false_negatives" / fn), draw_vis(img, gt_objs, e_preds, f"ExpE FN={e_sum['fn']}"))
            saved["fn"] += 1
        if e_sum.get("poor_localization_fp", 0) > 0 and saved["poor"] < 10:
            cv2.imwrite(str(vis_dir / "poor_localization" / fn), draw_vis(img, gt_objs, e_preds, f"ExpE POOR_LOC={e_sum['poor_localization_fp']}"))
            saved["poor"] += 1
        if any(f == fn for f, _ in only_e) and saved["gains"] < 10:
            left = draw_vis(img, gt_objs, b_preds, f"Baseline TP={b_sum.get('tp',0)}")
            right = draw_vis(img, gt_objs, e_preds, f"ExpE TP={e_sum.get('tp',0)}")
            cv2.imwrite(str(vis_dir / "expE_gains" / fn), np.hstack([left, right]))
            saved["gains"] += 1
        if e_sum.get("background_fp", 0) > b_sum.get("background_fp", 0) and saved["efps"] < 10:
            left = draw_vis(img, gt_objs, b_preds, f"Baseline BG_FP={b_sum.get('background_fp',0)}")
            right = draw_vis(img, gt_objs, e_preds, f"ExpE BG_FP={e_sum.get('background_fp',0)}")
            cv2.imwrite(str(vis_dir / "expE_extra_fps" / fn), np.hstack([left, right]))
            saved["efps"] += 1

    print("Saved Phase 4 visuals:", dict(saved))

    # Persist JSON (without non-serializable sets)
    serializable = {
        "models": {
            k: {
                "error_breakdown": v["error_breakdown"],
                "per_class_errors": v["per_class_errors"],
                "fn_size_bins": v["fn_size_bins"],
            }
            for k, v in analyses.items()
        },
        "expE_vs_baseline": {
            "both_tp": len(both),
            "only_expE_tp": len(only_e),
            "only_expE_by_class": dict(only_e_cls),
            "only_baseline_tp": len(only_b),
            "only_baseline_by_class": dict(only_b_cls),
            "sample_only_expE_files": sorted({fn for fn, _ in only_e})[:10],
        },
        "saved_visuals": dict(saved),
    }
    (out_dir / "error_analysis.json").write_text(json.dumps(serializable, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
