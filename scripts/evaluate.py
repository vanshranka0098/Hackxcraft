"""Evaluate a trained YOLOv8 signboard model on validation or untouched test split."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from ultralytics import YOLO


def evaluate_model(
    weights: Path,
    data_yaml: Path,
    split: str,
    imgsz: int,
    batch: int,
    out_dir: Path,
    name: str,
) -> dict:
    """Run Ultralytics validation on `split` and persist metrics JSON."""
    if not weights.is_file():
        raise FileNotFoundError(f"Weights not found: {weights}")
    device = 0 if torch.cuda.is_available() else "cpu"
    model = YOLO(str(weights))
    metrics = model.val(
        data=str(data_yaml.resolve()),
        split=split,
        imgsz=imgsz,
        batch=batch,
        device=device,
        project=str(out_dir.resolve()),
        name=name,
        exist_ok=True,
        plots=True,
    )

    p = float(metrics.box.mp)
    r = float(metrics.box.mr)
    f1 = (2.0 * p * r / (p + r)) if (p + r) > 0 else 0.0
    per_class = {}
    for cid, cname in model.names.items():
        cp, cr, cap50, cap = metrics.box.class_result(cid)
        cf1 = (2.0 * cp * cr / (cp + cr)) if (cp + cr) > 0 else 0.0
        per_class[cname] = {
            "precision": round(float(cp), 4),
            "recall": round(float(cr), 4),
            "f1": round(float(cf1), 4),
            "mAP50": round(float(cap50), 4),
            "mAP50_95": round(float(cap), 4),
        }

    report = {
        "weights": str(weights),
        "weights_size_mb": round(weights.stat().st_size / (1024 * 1024), 2),
        "split": split,
        "overall": {
            "precision": round(p, 4),
            "recall": round(r, 4),
            "f1": round(f1, 4),
            "mAP50": round(float(metrics.box.map50), 4),
            "mAP50_95": round(float(metrics.box.map), 4),
        },
        "per_class": per_class,
        "speed_ms": {k: round(float(v), 2) for k, v in metrics.speed.items()},
        "save_dir": str(metrics.save_dir),
    }
    save_path = Path(metrics.save_dir) / f"eval_{split}_metrics.json"
    save_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate YOLOv8 signboard detector.")
    parser.add_argument("--weights", type=Path, default=Path("models/best.pt"))
    parser.add_argument("--data", type=Path, default=Path("configs/dataset.yaml"))
    parser.add_argument("--split", type=str, default="test", choices=("val", "test"))
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--out-dir", type=Path, default=Path("runs/eval"))
    parser.add_argument("--name", type=str, default="final_test")
    args = parser.parse_args()

    res = evaluate_model(
        weights=args.weights,
        data_yaml=args.data,
        split=args.split,
        imgsz=args.imgsz,
        batch=args.batch,
        out_dir=args.out_dir,
        name=args.name,
    )
    print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
