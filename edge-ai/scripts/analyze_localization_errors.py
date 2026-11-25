"""
MargDarshak — Phase 5: Bounding-Box Localization & Annotation Quality Audit

Inspects all 64 Exp E poor-localization FPs (0.10 <= IoU < 0.50) and all 18
Exp E background FPs (IoU < 0.10) on the 200-image Phase 3 test set, plus
audits annotation quality across all 350 Indian road images (Phase 1/2 + Phase 3).
"""

from __future__ import annotations

import json
import math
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


def box_area(b: List[float]) -> float:
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def box_inter(a: List[float], b: List[float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    return max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)


def draw_pair(img: np.ndarray, gts: List[dict], preds: List[dict], title: str) -> np.ndarray:
    vis = img.copy()
    for g in gts:
        x1, y1, x2, y2 = [int(round(v)) for v in g["xyxy"]]
        cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 200, 0), 2)
        cv2.putText(vis, f"GT:{g['class_name']}", (x1, max(18, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 200, 0), 2)
    for p in preds:
        x1, y1, x2, y2 = [int(round(v)) for v in p["xyxy"]]
        cv2.rectangle(vis, (x1, y1), (x2, y2), (0, 60, 255), 2)
        cv2.putText(vis, f"P:{p['class_name']} {p['conf']:.2f}", (x1, min(vis.shape[0] - 8, y2 + 16)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 60, 255), 2)
    cv2.putText(vis, title, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.58, (255, 255, 0), 2)
    return vis


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    audit_dir = root / "datasets" / "indian-road-audit"
    p3_dir = audit_dir / "phase3_validation"
    p3_imgs = p3_dir / "images"
    out_dir = audit_dir / "phase5_localization_audit"
    vis_loc = out_dir / "visuals" / "localization"
    vis_bg = out_dir / "visuals" / "background_fps"
    for sub in ("oversized_loose", "undersized_partial", "shifted_offset"):
        (vis_loc / sub).mkdir(parents=True, exist_ok=True)
    vis_bg.mkdir(parents=True, exist_ok=True)

    gt_p3 = json.loads((p3_dir / "annotations.json").read_text(encoding="utf-8"))
    gt_p12 = json.loads((audit_dir / "annotations.json").read_text(encoding="utf-8"))

    # Run Exp E at conf=0.25 on Phase 3
    exp_e_path = root / "edge-ai" / "models" / "pretrained" / "rdd2022-yolov8s-p2-E.pt"
    model = YOLO(str(exp_e_path))
    preds_by_img: Dict[str, List[dict]] = {}
    for fn in sorted(gt_p3.keys()):
        img = cv2.imread(str(p3_imgs / fn))
        res = model.predict(img, conf=0.25, iou=0.45, imgsz=640, device="cuda:0", verbose=False)[0]
        plist = []
        if res.boxes is not None and len(res.boxes) > 0:
            for box, cf, cl in zip(res.boxes.xyxy.cpu().tolist(), res.boxes.conf.cpu().tolist(), res.boxes.cls.cpu().tolist()):
                cname = str(model.names[int(cl)])
                if cname in CLASS_TO_ID:
                    plist.append({"class_name": cname, "conf": float(cf), "xyxy": [float(v) for v in box]})
        preds_by_img[fn] = sorted(plist, key=lambda x: x["conf"], reverse=True)
    del model
    torch.cuda.empty_cache()

    loc_records = []
    bg_records = []
    loc_cats = Counter()
    loc_cls = Counter()
    questionable_gt_loc = 0

    for fn in sorted(gt_p3.keys()):
        img = cv2.imread(str(p3_imgs / fn))
        ih, iw = img.shape[:2]
        img_area = float(ih * iw)
        gt_objs = gt_p3[fn]
        matched_gt = set()

        for pi, p in enumerate(preds_by_img[fn]):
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
                continue

            is_dup = any(gi in matched_gt and g["class_name"] == cls and compute_iou(p["xyxy"], g["xyxy"]) >= 0.50 for gi, g in enumerate(gt_objs))
            is_conf = any(g["class_name"] != cls and compute_iou(p["xyxy"], g["xyxy"]) >= 0.50 for g in gt_objs)
            if is_dup or is_conf:
                continue

            # Find best-overlapping GT of any class
            best_any_iou, best_any_g = 0.0, None
            for g in gt_objs:
                iou = compute_iou(p["xyxy"], g["xyxy"])
                if iou > best_any_iou:
                    best_any_iou, best_any_g = iou, g

            if best_any_iou >= 0.10 and best_any_g is not None:
                pa = box_area(p["xyxy"])
                ga = box_area(best_any_g["xyxy"])
                inter = box_inter(p["xyxy"], best_any_g["xyxy"])
                area_ratio = pa / ga if ga > 0 else 0.0
                p_in_g = inter / pa if pa > 0 else 0.0
                g_in_p = inter / ga if ga > 0 else 0.0
                gt_rel = ga / img_area

                if area_ratio > 1.75 and g_in_p >= 0.65:
                    cat = "oversized_loose"
                elif area_ratio < 0.60 and p_in_g >= 0.65:
                    cat = "undersized_partial"
                else:
                    cat = "shifted_offset"

                gt_loose_flag = gt_rel >= 0.15
                if gt_loose_flag:
                    questionable_gt_loc += 1

                loc_cats[cat] += 1
                loc_cls[cls] += 1
                loc_records.append({
                    "file": fn,
                    "pred_class": cls,
                    "pred_conf": round(p["conf"], 4),
                    "gt_class": best_any_g["class_name"],
                    "same_class": cls == best_any_g["class_name"],
                    "iou": round(best_any_iou, 4),
                    "area_ratio_pred_over_gt": round(area_ratio, 3),
                    "gt_rel_area": round(gt_rel, 4),
                    "gt_oversized_flag": gt_loose_flag,
                    "category": cat,
                })
                if loc_cats[cat] <= 8:
                    cv2.imwrite(
                        str(vis_loc / cat / f"{Path(fn).stem}_{pi}.jpg"),
                        draw_pair(img, [best_any_g], [p], f"{cat} IoU={best_any_iou:.2f} ratio={area_ratio:.2f}"),
                    )
            else:
                bg_records.append({
                    "file": fn,
                    "pred_class": cls,
                    "pred_conf": round(p["conf"], 4),
                    "xyxy": [round(v, 1) for v in p["xyxy"]],
                    "has_gt_in_img": len(gt_objs) > 0,
                    "gt_classes_in_img": [g["class_name"] for g in gt_objs],
                })
                cv2.imwrite(
                    str(vis_bg / f"{Path(fn).stem}_{pi}_{cls}.jpg"),
                    draw_pair(img, gt_objs, [p], f"BG_FP {cls} conf={p['conf']:.2f}"),
                )

    # Annotation quality audit across ALL 350 images (150 Phase1/2 + 200 Phase3)
    ann_issues = Counter()
    total_boxes = 0
    for subset_name, gt_map, img_root in (
        ("phase1_2_150", gt_p12, audit_dir / "images"),
        ("phase3_200", gt_p3, p3_imgs),
    ):
        for fn, objs in gt_map.items():
            img = cv2.imread(str(img_root / fn))
            ia = float(img.shape[0] * img.shape[1])
            for i, g in enumerate(objs):
                total_boxes += 1
                rel = box_area(g["xyxy"]) / ia
                if rel >= 0.20:
                    ann_issues["gt_very_large_>=20%"] += 1
                elif rel < 0.001:
                    ann_issues["gt_tiny_<0.1%"] += 1
                for j in range(i + 1, len(objs)):
                    iou_gg = compute_iou(g["xyxy"], objs[j]["xyxy"])
                    if iou_gg >= 0.50:
                        if g["class_name"] == objs[j]["class_name"]:
                            ann_issues["gt_same_class_overlap_>=0.50"] += 1
                        else:
                            ann_issues["gt_cross_class_overlap_>=0.50"] += 1

    print(f"Poor-localization FPs analyzed: {len(loc_records)} | categories={dict(loc_cats)} | by_class={dict(loc_cls)}")
    print(f"Questionable oversized GT (>=15% img area) in loc errors: {questionable_gt_loc}")
    print(f"Same-class loc errors: {sum(1 for r in loc_records if r['same_class'])}/{len(loc_records)}")
    print(f"Background FPs analyzed: {len(bg_records)} | by_class={dict(Counter(r['pred_class'] for r in bg_records))}")
    print(f"Annotation quality (350 imgs, {total_boxes} GT boxes): {dict(ann_issues)}")

    payload = {
        "localization_count": len(loc_records),
        "localization_categories": dict(loc_cats),
        "localization_by_class": dict(loc_cls),
        "same_class_loc_count": sum(1 for r in loc_records if r["same_class"]),
        "questionable_gt_oversized_count": questionable_gt_loc,
        "localization_records": loc_records,
        "background_fp_count": len(bg_records),
        "background_fp_by_class": dict(Counter(r["pred_class"] for r in bg_records)),
        "background_fp_records": bg_records,
        "annotation_quality_350_imgs": {
            "total_images": len(gt_p12) + len(gt_p3),
            "total_gt_boxes": total_boxes,
            "issues": dict(ann_issues),
        },
    }
    (out_dir / "localization_audit.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
