r"""
MargDarshak — Confidence Threshold Calibration Sweep for `FootpathDetector`.

Runs `FootpathDetector` once at a low floor (`conf=0.05`) on the held-out
validation split (`images/val` + `labels/val`), then sweeps confidence
thresholds from `0.10` to `0.70` to compute:
  - TP, FP, FN (at Box IoU >= 0.50)
  - Precision, Recall, F1
  - False Positives on pure negative (no-footpath) images

Recommends MargDarshak's two-tier operating thresholds:
  1. Detector/Tracking threshold (`DetectorConfig.conf_threshold`): Max-F1 point
  2. Event-Emission threshold (`ClassRuleConfig.min_confidence`): High-Precision point (P >= 0.75)

Usage:
    D:\margdarshak_venv\Scripts\python edge-ai/scripts/calibrate_footpath_threshold.py ^
        --weights edge-ai/models/pretrained/footpath-yolo11s-seg-v0.1.pt ^
        --dataset-dir D:\margdarshak_data\indian-footpath-seg ^
        --split val
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

import cv2

EDGE_AI_DIR = Path(__file__).resolve().parents[1]
if str(EDGE_AI_DIR) not in sys.path:
    sys.path.insert(0, str(EDGE_AI_DIR))

from inference.base_detector import DetectorConfig  # noqa: E402
from models.footpath.detector import FOOTPATH_CLASS_MAP, FootpathDetector  # noqa: E402

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}
THRESHOLDS: Tuple[float, ...] = (0.10, 0.15, 0.20, 0.25, 0.30, 0.35, 0.40, 0.45, 0.50, 0.60, 0.70)


def compute_iou(a: Tuple[float, float, float, float], b: Tuple[float, float, float, float]) -> float:
    ix1, iy1 = max(a[0], b[0]), max(a[1], b[1])
    ix2, iy2 = min(a[2], b[2]), min(a[3], b[3])
    inter = max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    if inter <= 0.0:
        return 0.0
    area_a = max(0.0, a[2] - a[0]) * max(0.0, a[3] - a[1])
    area_b = max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])
    union = area_a + area_b - inter
    return inter / union if union > 0.0 else 0.0


def load_gt_boxes(label_path: Path) -> List[Tuple[str, Tuple[float, float, float, float]]]:
    """Load normalized GT bounding boxes from a YOLO-Seg or YOLO-Det `.txt` file."""
    boxes: List[Tuple[str, Tuple[float, float, float, float]]] = []
    if not label_path.is_file():
        return boxes
    for line in label_path.read_text(encoding="utf-8").splitlines():
        parts = line.strip().split()
        if len(parts) < 5:
            continue
        cls_id = int(float(parts[0]))
        cls_name = FOOTPATH_CLASS_MAP.get(cls_id)
        if cls_name is None:
            continue
        coords = [float(v) for v in parts[1:]]
        if len(coords) == 4:
            xc, yc, bw, bh = coords
            box = (xc - bw / 2.0, yc - bh / 2.0, xc + bw / 2.0, yc + bh / 2.0)
        elif len(coords) >= 6 and len(coords) % 2 == 0:
            xs = coords[0::2]
            ys = coords[1::2]
            box = (min(xs), min(ys), max(xs), max(ys))
        else:
            continue
        boxes.append((cls_name, box))
    return boxes


def evaluate_threshold(
    gt_by_img: Dict[str, List[Tuple[str, Tuple[float, float, float, float]]]],
    preds_by_img: Dict[str, List[Tuple[str, float, Tuple[float, float, float, float]]]],
    threshold: float,
    iou_match: float = 0.50,
) -> dict:
    tp = fp = fn = fp_on_neg = 0
    neg_imgs = 0
    for name, gt_list in gt_by_img.items():
        if not gt_list:
            neg_imgs += 1
        preds = sorted(
            [p for p in preds_by_img[name] if p[1] >= threshold],
            key=lambda x: x[1],
            reverse=True,
        )
        matched = set()
        for p_cls, _, p_box in preds:
            best_iou, best_gi = 0.0, -1
            for gi, (g_cls, g_box) in enumerate(gt_list):
                if gi in matched or g_cls != p_cls:
                    continue
                iou = compute_iou(p_box, g_box)
                if iou >= iou_match and iou > best_iou:
                    best_iou, best_gi = iou, gi
            if best_gi >= 0:
                matched.add(best_gi)
                tp += 1
            else:
                fp += 1
                if not gt_list:
                    fp_on_neg += 1
        fn += len(gt_list) - len(matched)

    p = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    r = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2.0 * p * r / (p + r)) if (p + r) > 0 else 0.0
    return {
        "conf": threshold,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(p, 4),
        "recall": round(r, 4),
        "f1": round(f1, 4),
        "fp_on_neg_imgs": fp_on_neg,
        "neg_imgs": neg_imgs,
    }


def main(argv: Optional[Sequence[str]] = None) -> None:
    parser = argparse.ArgumentParser(description="Calibrate FootpathDetector confidence thresholds on val split.")
    parser.add_argument(
        "--weights",
        type=Path,
        default=Path("edge-ai/models/pretrained/footpath-yolo11s-seg-v0.1.pt"),
    )
    parser.add_argument(
        "--dataset-dir",
        type=Path,
        default=Path(r"D:\margdarshak_data\indian-footpath-seg"),
    )
    parser.add_argument("--split", choices=("val", "test"), default="val")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--limit", type=int, default=0, help="0 = all images in split.")
    parser.add_argument("--device", type=str, default="auto")
    parser.add_argument("--out-json", type=Path, default=None)
    args = parser.parse_args(argv)

    img_dir = args.dataset_dir / "images" / args.split
    lbl_dir = args.dataset_dir / "labels" / args.split
    if not img_dir.is_dir():
        raise FileNotFoundError(f"Split images directory not found: {img_dir}")

    images = sorted(p for p in img_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS)
    if args.limit > 0:
        images = images[: args.limit]

    device = args.device
    if device == "auto":
        try:
            import torch
            device = "cuda:0" if torch.cuda.is_available() else "cpu"
        except ImportError:
            device = "cpu"

    detector = FootpathDetector(
        model_path=args.weights,
        config=DetectorConfig(conf_threshold=0.05, iou_threshold=0.45, imgsz=args.imgsz, device=device),
        include_polygons=False,
    )
    detector.load()

    gt_by_img: Dict[str, List[Tuple[str, Tuple[float, float, float, float]]]] = {}
    preds_by_img: Dict[str, List[Tuple[str, float, Tuple[float, float, float, float]]]] = {}

    for idx, img_path in enumerate(images, start=1):
        frame = cv2.imread(str(img_path))
        if frame is None:
            continue
        gt_by_img[img_path.name] = load_gt_boxes(lbl_dir / f"{img_path.stem}.txt")
        dets = detector.predict(frame, camera_id="CAM-FRONT", timestamp=datetime.now(timezone.utc))
        preds_by_img[img_path.name] = [
            (d.class_name, d.confidence, (d.bounding_box.x1, d.bounding_box.y1, d.bounding_box.x2, d.bounding_box.y2))
            for d in dets
        ]
        if idx % 50 == 0 or idx == len(images):
            print(f"  Evaluated {idx}/{len(images)} images...")

    detector.unload()

    rows = [evaluate_threshold(gt_by_img, preds_by_img, th) for th in THRESHOLDS]
    best_f1 = max(rows, key=lambda r: r["f1"])
    high_prec_candidates = [r for r in rows if r["precision"] >= 0.75]
    best_high_p = max(high_prec_candidates, key=lambda r: r["recall"]) if high_prec_candidates else max(rows, key=lambda r: r["precision"])

    print(f"\n=== Threshold Calibration Sweep ({args.split}, {len(gt_by_img)} images, IoU>=0.50) ===")
    print(f"{'Conf':>6} | {'TP':>4} | {'FP':>4} | {'FN':>4} | {'Prec':>6} | {'Rec':>6} | {'F1':>6} | {'FP(neg)':>7}")
    print("-" * 64)
    for r in rows:
        print(
            f"{r['conf']:6.2f} | {r['tp']:4d} | {r['fp']:4d} | {r['fn']:4d} | "
            f"{r['precision']:6.3f} | {r['recall']:6.3f} | {r['f1']:6.3f} | {r['fp_on_neg_imgs']:7d}"
        )

    print("\n=== Recommended MargDarshak Two-Tier Operating Points ===")
    print(
        f"1. Detector / Tracking (Max F1)     -> conf = {best_f1['conf']:.2f} "
        f"(F1={best_f1['f1']:.3f}, P={best_f1['precision']:.3f}, R={best_f1['recall']:.3f})"
    )
    print(
        f"2. Event Rule Alert (Precision>=75%)-> conf = {best_high_p['conf']:.2f} "
        f"(P={best_high_p['precision']:.3f}, R={best_high_p['recall']:.3f}, FP_on_neg={best_high_p['fp_on_neg_imgs']})"
    )

    if args.out_json is not None:
        args.out_json.parent.mkdir(parents=True, exist_ok=True)
        args.out_json.write_text(
            json.dumps(
                {
                    "split": args.split,
                    "images": len(gt_by_img),
                    "sweep": rows,
                    "recommended_detector_conf": best_f1["conf"],
                    "recommended_alert_conf": best_high_p["conf"],
                },
                indent=2,
            ),
            encoding="utf-8",
        )


if __name__ == "__main__":
    main()
