"""
MargDarshak — Phase 2: Fine-Tuning Optimization Experiments

Runs 3 independent, leak-free fine-tuning experiments on the exact same
111-image train / 39-image held-out val split created in `datasets/indian-road-audit/yolo_ft/`:
  - Exp A: Frozen backbone (freeze=10), lr0=1e-4, mosaic=0.0, erasing=0.0
  - Exp B: Frozen backbone (freeze=10), lr0=1e-4, mosaic=0.0, erasing=0.0 + train-only class-aware oversampling
  - Exp C: Partial freeze (freeze=6), lr0=5e-5, mosaic=0.0, erasing=0.0 + train-only class-aware oversampling

Never modifies `rdd2022-yolov8s.pt` or `rdd2022-yolov8s-india-ft.pt`.
Evaluates all models on the exact same 39 held-out val images.
"""

from __future__ import annotations

import json
import shutil
import sys
import time
from pathlib import Path
from typing import Dict, List

import torch
from ultralytics import YOLO

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from finetune_road_damage import CLASSES, THRESHOLDS, evaluate_model  # noqa: E402


def build_class_aware_train_yaml(yolo_dir: Path, gt_by_img: Dict[str, List[dict]]) -> Path:
    """Create a train-only oversampled manifest (`train_oversampled.txt`) without touching val."""
    train_img_dir = yolo_dir / "images" / "train"
    val_img_dir = yolo_dir / "images" / "val"
    train_imgs = sorted(train_img_dir.glob("*.jpg"))
    val_names = {p.name for p in val_img_dir.glob("*.jpg")}

    oversampled_paths: List[str] = []
    for p in train_imgs:
        assert p.name not in val_names, f"Leakage detected: {p.name} in val!"
        cats = {o["class_name"] for o in gt_by_img[p.name]}
        repeat = 1
        if "transverse_crack" in cats:
            repeat = 4
        elif "longitudinal_crack" in cats:
            repeat = 2
        for _ in range(repeat):
            oversampled_paths.append(p.resolve().as_posix())

    train_txt = yolo_dir / "train_oversampled.txt"
    train_txt.write_text("\n".join(oversampled_paths), encoding="utf-8")

    data_yaml = yolo_dir / "data_oversampled.yaml"
    data_yaml.write_text(
        f"path: {yolo_dir.resolve().as_posix()}\n"
        f"train: {train_txt.resolve().as_posix()}\n"
        "val: images/val\n"
        "names:\n"
        "  0: longitudinal_crack\n"
        "  1: transverse_crack\n"
        "  2: alligator_crack\n"
        "  3: pothole\n",
        encoding="utf-8",
    )
    print(f"Class-aware oversampled train entries: {len(train_imgs)} -> {len(oversampled_paths)}")
    return data_yaml


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    audit_dir = root / "datasets" / "indian-road-audit"
    yolo_dir = audit_dir / "yolo_ft"
    baseline_weights = root / "edge-ai" / "models" / "pretrained" / "rdd2022-yolov8s.pt"
    pretrained_dir = root / "edge-ai" / "models" / "pretrained"

    gt_by_img = json.loads((audit_dir / "annotations.json").read_text(encoding="utf-8"))
    val_files = sorted(p.name for p in (yolo_dir / "images" / "val").glob("*.jpg"))
    val_gt = {fn: gt_by_img[fn] for fn in val_files}

    std_yaml = yolo_dir / "data.yaml"
    ovr_yaml = build_class_aware_train_yaml(yolo_dir, gt_by_img)

    experiments = [
        {
            "name": "exp_a_frozen_lowlr",
            "ckpt_name": "rdd2022-yolov8s-phase2-expA.pt",
            "data": std_yaml,
            "freeze": 10,
            "lr0": 0.0001,
            "epochs": 30,
        },
        {
            "name": "exp_b_frozen_oversample",
            "ckpt_name": "rdd2022-yolov8s-phase2-expB.pt",
            "data": ovr_yaml,
            "freeze": 10,
            "lr0": 0.0001,
            "epochs": 30,
        },
        {
            "name": "exp_c_pfreeze_oversample",
            "ckpt_name": "rdd2022-yolov8s-phase2-expC.pt",
            "data": ovr_yaml,
            "freeze": 6,
            "lr0": 0.00005,
            "epochs": 30,
        },
    ]

    all_results = {
        "baseline": evaluate_model(baseline_weights, val_gt, audit_dir / "images"),
        "phase1_unfrozen": evaluate_model(pretrained_dir / "rdd2022-yolov8s-india-ft.pt", val_gt, audit_dir / "images"),
    }

    for exp in experiments:
        print(f"\n==================== Running {exp['name']} ====================")
        model = YOLO(str(baseline_weights))
        t0 = time.perf_counter()
        res = model.train(
            data=str(exp["data"]),
            epochs=exp["epochs"],
            patience=10,
            batch=8,
            imgsz=640,
            freeze=exp["freeze"],
            optimizer="AdamW",
            lr0=exp["lr0"],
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
            project=str(audit_dir / "runs"),
            name=exp["name"],
            exist_ok=True,
            verbose=False,
        )
        train_sec = time.perf_counter() - t0
        best_pt = Path(res.save_dir) / "weights" / "best.pt"
        out_pt = pretrained_dir / exp["ckpt_name"]
        shutil.copy2(best_pt, out_pt)
        del model
        torch.cuda.empty_cache()

        eval_res = evaluate_model(out_pt, val_gt, audit_dir / "images")
        eval_res["train_seconds"] = train_sec
        eval_res["freeze"] = exp["freeze"]
        eval_res["lr0"] = exp["lr0"]
        all_results[exp["name"]] = eval_res

        o25 = eval_res["sweep"]["0.25"]["overall"]
        o15 = eval_res["sweep"]["0.15"]["overall"]
        print(
            f"[{exp['name']}] train={train_sec:.1f}s | mAP50={eval_res['mAP50']:.4f} mAP50-95={eval_res['mAP50_95']:.4f} | "
            f"@0.25 P={o25['precision']:.4f} R={o25['recall']:.4f} F1={o25['f1']:.4f} | "
            f"@0.15 P={o15['precision']:.4f} R={o15['recall']:.4f} F1={o15['f1']:.4f}"
        )
        for c in CLASSES:
            m = eval_res["sweep"]["0.25"]["per_class"][c]
            print(f"  {c:20s}: P={m['precision']:.4f} R={m['recall']:.4f} AP@50={eval_res['per_class_ap50'][c]:.4f}")

    (audit_dir / "phase2_comparison.json").write_text(json.dumps(all_results, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
