"""Train a YOLOv8 signboard damage detection model on MargDarshak dataset."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch
from ultralytics import YOLO


def train_model(
    data_yaml: Path,
    model_weights: str,
    epochs: int,
    imgsz: int,
    batch: int,
    seed: int,
    patience: int,
    project: Path,
    name: str,
    workers: int,
) -> Path:
    """Train YOLOv8 on train/val splits and return path to best.pt."""
    if not data_yaml.is_file():
        raise FileNotFoundError(f"Dataset YAML not found: {data_yaml}")

    device = 0 if torch.cuda.is_available() else "cpu"
    resolved_batch = batch if device != "cpu" else min(batch, 8)

    model = YOLO(model_weights)
    results = model.train(
        data=str(data_yaml.resolve()),
        epochs=epochs,
        imgsz=imgsz,
        batch=resolved_batch,
        device=device,
        seed=seed,
        deterministic=True,
        patience=patience,
        workers=workers,
        project=str(project.resolve()),
        name=name,
        exist_ok=True,
        save=True,
        plots=True,
        amp=True if device != "cpu" else False,
        verbose=True,
    )

    run_dir = Path(results.save_dir)
    best_pt = run_dir / "weights" / "best.pt"
    summary = {
        "model_weights": model_weights,
        "device": str(device),
        "epochs": epochs,
        "imgsz": imgsz,
        "batch": resolved_batch,
        "seed": seed,
        "patience": patience,
        "run_dir": str(run_dir),
        "best_pt": str(best_pt),
        "results_dict": {k: float(v) for k, v in getattr(results, "results_dict", {}).items()},
    }
    (run_dir / "train_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return best_pt


def main() -> None:
    parser = argparse.ArgumentParser(description="Train YOLOv8 signboard detector.")
    parser.add_argument("--data", type=Path, default=Path("configs/dataset.yaml"))
    parser.add_argument("--model", type=str, default="yolov8n.pt")
    parser.add_argument("--epochs", type=int, default=25)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--patience", type=int, default=8)
    parser.add_argument("--workers", type=int, default=0)
    parser.add_argument("--project", type=Path, default=Path("runs/signboard"))
    parser.add_argument("--name", type=str, default="yolov8n_baseline")
    args = parser.parse_args()

    best_pt = train_model(
        data_yaml=args.data,
        model_weights=args.model,
        epochs=args.epochs,
        imgsz=args.imgsz,
        batch=args.batch,
        seed=args.seed,
        patience=args.patience,
        project=args.project,
        name=args.name,
        workers=args.workers,
    )
    print(f"Training complete. Best weights: {best_pt}")


if __name__ == "__main__":
    main()
