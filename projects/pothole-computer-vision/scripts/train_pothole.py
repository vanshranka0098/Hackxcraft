"""Train a high-accuracy pothole detector on an NVIDIA GPU."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path
from typing import Any

from validate_dataset import DatasetError, validate_dataset

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_WEIGHTS = PROJECT_ROOT / "best.pt"


class TrainingError(RuntimeError):
    """Raised when the training environment or run is invalid."""


def cuda_device_count() -> int:
    try:
        import torch
    except ImportError as exc:
        raise TrainingError("PyTorch is not installed") from exc
    if not torch.cuda.is_available():
        raise TrainingError(
            "CUDA is unavailable. Install a CUDA PyTorch build (see README GPU setup) "
            "and verify `python -m torch.utils.collect_env`."
        )
    return torch.cuda.device_count()


def train(args: argparse.Namespace) -> dict[str, Any]:
    if args.epochs <= 0:
        raise TrainingError("epochs must be positive")
    if args.batch <= 0:
        raise TrainingError("batch must be positive")
    if not args.allow_cpu:
        devices = cuda_device_count()
        if args.device < 0 or args.device >= devices:
            raise TrainingError(
                f"CUDA device {args.device} is unavailable; detected {devices} CUDA device(s)"
            )
    try:
        import torch
        from ultralytics import YOLO
    except ImportError as exc:
        raise TrainingError("Install ultralytics and its dependencies first") from exc

    data_summary = validate_dataset(args.data)
    model_path = Path(args.model).resolve()
    if not model_path.is_file():
        raise TrainingError(f"Model weights not found: {model_path}")
    project = Path(args.project).resolve()
    project.mkdir(parents=True, exist_ok=True)
    print("Dataset summary:")
    print(json.dumps(data_summary, indent=2))
    print(f"GPU: {torch.cuda.get_device_name(args.device) if args.device >= 0 else 'CPU'}")
    print(f"Training {args.epochs} epochs with {model_path.name}")

    model = YOLO(str(model_path))
    train_result = model.train(
        data=str(Path(args.data).resolve()), epochs=args.epochs, imgsz=args.imgsz,
        batch=args.batch, device=args.device, workers=args.workers, project=str(project),
        name=args.name, exist_ok=args.exist_ok, pretrained=True, optimizer=args.optimizer,
        seed=args.seed, deterministic=True, patience=args.epochs, cos_lr=True,
        close_mosaic=5, amp=True, cache=args.cache, val=True, plots=True, save=True,
        lr0=args.lr0,
        hsv_h=0.015, hsv_s=0.5, hsv_v=0.35, degrees=0.0, translate=0.1,
        scale=0.35, shear=0.0, perspective=0.0, flipud=0.0, fliplr=0.5,
        mosaic=1.0, mixup=0.05, copy_paste=0.0, erasing=0.0, verbose=True,
    )
    trainer = model.trainer
    save_dir = Path(trainer.save_dir)
    best_weights = save_dir / "weights" / "best.pt"
    last_weights = save_dir / "weights" / "last.pt"
    if not best_weights.is_file():
        raise TrainingError(f"Training finished but best weights were not found: {best_weights}")

    metrics = getattr(trainer, "metrics", {}) or {}
    if not isinstance(metrics, dict):
        metrics = getattr(train_result, "results_dict", {}) or {}
    numeric_metrics = {
        key: float(value) for key, value in metrics.items() if isinstance(value, (int, float))
    }
    summary = {
        "model": str(model_path), "data": str(Path(args.data).resolve()),
        "device": args.device,
        "gpu": torch.cuda.get_device_name(args.device) if args.device >= 0 else "CPU",
        "epochs": args.epochs, "imgsz": args.imgsz, "batch": args.batch,
        "save_dir": str(save_dir), "best_weights": str(best_weights),
        "last_weights": str(last_weights),
        "metrics": numeric_metrics,
    }
    candidate_map50 = numeric_metrics.get("metrics/mAP50(B)")
    baseline_map50: float | None = None
    if args.baseline_metrics:
        try:
            baseline = json.loads(Path(args.baseline_metrics).resolve().read_text(encoding="utf-8"))
            baseline_map50 = float(baseline["map50"])
        except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
            raise TrainingError(f"Could not read baseline metrics: {exc}") from exc
    deployment_allowed = True
    if candidate_map50 is None:
        deployment_allowed = False
        summary["deployment_skipped_reason"] = "Candidate mAP50 was not reported"
    elif args.minimum_map50 is not None and candidate_map50 < args.minimum_map50:
        deployment_allowed = False
        summary["deployment_skipped_reason"] = (
            f"Candidate mAP50 {candidate_map50:.4f} is below required {args.minimum_map50:.4f}"
        )
    elif baseline_map50 is not None and candidate_map50 <= baseline_map50:
        deployment_allowed = False
        summary["deployment_skipped_reason"] = (
            f"Candidate mAP50 {candidate_map50:.4f} did not improve on baseline {baseline_map50:.4f}"
        )
    summary["baseline_map50"] = baseline_map50
    summary["deployment_allowed"] = deployment_allowed
    (save_dir / "training_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    if args.deploy_best and deployment_allowed:
        deployment = Path(args.deploy_best).resolve()
        deployment.parent.mkdir(parents=True, exist_ok=True)
        if deployment.exists():
            backup = deployment.with_name(f"{deployment.stem}.previous{deployment.suffix}")
            shutil.copy2(deployment, backup)
        shutil.copy2(best_weights, deployment)
        summary["deployed_model"] = str(deployment)
    elif args.deploy_best:
        summary["deployment_skipped"] = True
    (save_dir / "training_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return summary


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data",
        type=Path,
        default=PROJECT_ROOT / "data" / "potholes_compact" / "data.yaml",
        help="YOLO dataset YAML (defaults to data/potholes_compact/data.yaml)",
    )
    parser.add_argument("--model", type=Path, default=DEFAULT_WEIGHTS, help="Starting checkpoint")
    parser.add_argument("--epochs", type=int, default=10)
    parser.add_argument("--imgsz", type=int, default=960)
    parser.add_argument("--batch", type=int, default=4, help="Start at 4 for a 6GB RTX 3050")
    parser.add_argument("--device", type=int, default=0, help="CUDA device index")
    parser.add_argument(
        "--workers", type=int, default=0,
        help="DataLoader workers; 0 reduces host RAM usage on 6GB laptops",
    )
    parser.add_argument("--project", type=Path, default=PROJECT_ROOT / "runs")
    parser.add_argument("--name", default="pothole_rtx3050_10ep")
    parser.add_argument("--optimizer", default="AdamW")
    parser.add_argument(
        "--lr0", type=float, default=0.001,
        help="Initial learning rate (0.001 is conservative for small-dataset fine-tuning)",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--cache", action="store_true", help="Cache images in RAM")
    parser.add_argument("--exist-ok", action="store_true")
    parser.add_argument("--deploy-best", type=Path, default=DEFAULT_WEIGHTS, help="Deploy best.pt here")
    parser.add_argument("--no-deploy", action="store_true", help="Do not replace the app model")
    parser.add_argument(
        "--baseline-metrics", type=Path,
        help="JSON metrics from evaluate_model.py; deploy only if candidate mAP50 improves",
    )
    parser.add_argument(
        "--minimum-map50", type=float,
        help="Reject deployment when candidate validation mAP50 is below this value",
    )
    parser.add_argument("--allow-cpu", action="store_true", help="Allow a diagnostic CPU run")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.no_deploy:
        args.deploy_best = None
    try:
        summary = train(args)
    except (TrainingError, DatasetError, ValueError, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


