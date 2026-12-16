"""Evaluate a pothole checkpoint and optionally export machine-readable metrics."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def evaluate(args: argparse.Namespace) -> dict[str, Any]:
    try:
        import torch
        from ultralytics import YOLO
    except ImportError as exc:
        raise RuntimeError("Install ultralytics and PyTorch first") from exc
    if args.device >= 0 and not torch.cuda.is_available():
        raise RuntimeError("CUDA is unavailable for the requested evaluation device")
    model_path = Path(args.model).resolve()
    if not model_path.is_file():
        raise RuntimeError(f"Model not found: {model_path}")
    model = YOLO(str(model_path))
    result = model.val(
        data=str(Path(args.data).resolve()),
        split=args.split,
        imgsz=args.imgsz,
        batch=args.batch,
        device=args.device,
        workers=args.workers,
        project=str(Path(args.project).resolve()),
        name=args.name,
        exist_ok=True,
        plots=True,
        verbose=True,
    )
    metrics = {
        "precision": float(result.box.mp),
        "recall": float(result.box.mr),
        "map50": float(result.box.map50),
        "map50_95": float(result.box.map),
        "model": str(model_path),
        "data": str(Path(args.data).resolve()),
        "split": args.split,
    }
    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, type=Path)
    parser.add_argument("--data", required=True, type=Path)
    parser.add_argument("--split", choices=("train", "val", "test"), default="val")
    parser.add_argument("--imgsz", type=int, default=960)
    parser.add_argument("--batch", type=int, default=4)
    parser.add_argument("--device", type=int, default=0)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--project", type=Path, default=Path(__file__).resolve().parent.parent / "runs" / "eval")
    parser.add_argument("--name", default="metrics")
    parser.add_argument("--output", type=Path, default=Path("metrics.json"))
    args = parser.parse_args()
    try:
        metrics = evaluate(args)
    except RuntimeError as exc:
        print(f"ERROR: {exc}")
        return 1
    print(json.dumps(metrics, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
