"""Select an inference confidence threshold from a labeled validation split."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import numpy as np


def _curve_rows(
    precision_curve: np.ndarray,
    recall_curve: np.ndarray,
    thresholds: list[float],
) -> list[dict[str, float]]:
    """Sample Ultralytics' 1,000-point confidence curves at requested thresholds."""
    precision_curve = np.asarray(precision_curve, dtype=float)
    recall_curve = np.asarray(recall_curve, dtype=float)
    if precision_curve.ndim == 1:
        precision_curve = precision_curve[None, :]
    if recall_curve.ndim == 1:
        recall_curve = recall_curve[None, :]
    rows: list[dict[str, float]] = []
    for threshold in thresholds:
        index = min(max(round(threshold * (precision_curve.shape[1] - 1)), 0), precision_curve.shape[1] - 1)
        precision = float(np.mean(precision_curve[:, index]))
        recall = float(np.mean(recall_curve[:, index]))
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        rows.append({
            "threshold": threshold,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        })
    return rows


def calibrate(args: argparse.Namespace) -> dict[str, Any]:
    try:
        from ultralytics import YOLO
    except ImportError as exc:
        raise RuntimeError("Install ultralytics and PyTorch first") from exc
    model_path = Path(args.model).resolve()
    data_path = Path(args.data).resolve()
    if not model_path.is_file():
        raise RuntimeError(f"Model not found: {model_path}")
    if not data_path.is_file():
        raise RuntimeError(f"Dataset YAML not found: {data_path}")
    thresholds = [round(value / 100, 2) for value in range(1, 100)]
    model = YOLO(str(model_path))
    result = model.val(
        data=str(data_path),
        split=args.split,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        workers=args.workers,
        conf=0.001,
        iou=args.iou,
        plots=False,
        verbose=False,
    )
    rows = _curve_rows(result.box.p_curve, result.box.r_curve, thresholds)
    best = max(rows, key=lambda row: (row["f1"], row["precision"], -row["threshold"]))
    report = {
        "model": str(model_path),
        "data": str(data_path),
        "split": args.split,
        "imgsz": args.imgsz,
        "iou": args.iou,
        "best": best,
        "thresholds": rows,
    }
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--split", choices=("train", "val", "test"), default="val")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--iou", type=float, default=0.7)
    parser.add_argument("--output", type=Path, default=Path("confidence_calibration.json"))
    args = parser.parse_args()
    try:
        report = calibrate(args)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1
    print(json.dumps(report["best"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
