# YOLOv8 Training Script for MARGDARSHAK Zebra Crossing Detection
# -------------------------------------------------------------
# This script trains a YOLOv8 model on the exported dataset.
# It does NOT modify or delete the original dataset.
#
# Before running: verify the data path and settings below.
# This is an initial experiment with a small dataset (83 images).
# Do not expect production-ready results without further data and tuning.

import os
import sys
from pathlib import Path

# =========================================================================
# USER CONFIGURATION — adjust these paths for your system
# =========================================================================

# Base folder for training outputs (inside your MARGDARSHAK project)
TRAINING_OUTPUT_DIR = Path(
    "/mnt/c/Users/vansh/Desktop/MARGDARSHAK Vansh/annotation-studio/runs/train/zebra_crossing_exp4"
)

# Path to dataset YAML (verify this exists!)
DATA_YAML = Path(
    "/mnt/c/Users/vansh/Downloads/Small data to train/dataset/data.yaml"
)

# Device: auto (uses CUDA if available, otherwise CPU)
DEVICE = "0"  # or "cpu" for CPU-only (ULTRALIGHT expects '0' not 'auto')

# Training parameters — adjusted for small dataset
DATA_CONFIG = dict(
    # Model: 'yolov8n.pt' = YOLOv8 nano, pretrained on COCO
    # Set persist=True to keep last.pt and more checkpoint files
    model_size="n",  # 'n'=nano, 's'=small, 'm'=medium, 'l'=large, 'x'=xlarge
    epochs=100,
    imgsz=640,
    batch=8,
    device=DEVICE,
    workers=4,
    # augmentation & regularization for small dataset
    close_mosaic=0,  # keep mosaic on for all epochs (small dataset benefit)
    resume=False,
    # transfer learning settings
    pretrained=True,  # load pretrained COCO weights
    # validation & tracking
    val=True,
    plots=True,  # generate training/validation plots
    save=True,
    # optimization
    optimizer="SGD",  # or "AdamW"
    # early stopping (patience epochs with no mAP improvement)
    patience=20,
    # dropout
    dropout=0.0,
    # weight decay
    weight_decay=0.0005,
    # momentum
    momentum=0.937,
    # warmup epochs
    warmup_epochs=3.0,
    # label smoothing
    label_smoothing=0.0,
)

# =========================================================================
# DO NOT MODIFY BELOW THIS LINE (unless you know what you're doing)
# =========================================================================

def main():
    print("=" * 60)
    print("YOLOv8 Training — MARGDARSHAK Zebra Crossing")
    print("=" * 60)

    # Verify data.yaml exists
    if not DATA_YAML.exists():
        print(f"\n❌ ERROR: data.yaml not found at: {DATA_YAML}")
        print("   Please verify the path in the script configuration.")
        sys.exit(1)

    if not DATA_YAML.is_file():
        print(f"\n❌ ERROR: data.yaml is not a file at: {DATA_YAML}")
        sys.exit(1)

    # Verify dataset structure (basic check)
    import yaml
    with open(DATA_YAML) as f:
        data = yaml.safe_load(f)

    nc = data.get("nc", "?")
    names = data.get("names", "?")
    print(f"📝 Dataset config: nc={nc}, names={names}")

    train_path = Path(data.get("train", ""))
    val_path = Path(data.get("val", ""))

    # Resolve relative to data.yaml location
    if not train_path.is_absolute():
        train_path = DATA_YAML.parent / train_path
    if not val_path.is_absolute():
        val_path = DATA_YAML.parent / val_path

    print(f"  train images: {train_path}")
    print(f"  val images:   {val_path}")

    if not train_path.exists():
        print(f"⚠️  WARNING: train images folder not found: {train_path}")
    if not val_path.exists():
        print(f"⚠️  WARNING: val images folder not found: {val_path}")

    # Create output directory
    TRAINING_OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"\n📁 Training outputs will be saved to: {TRAINING_OUTPUT_DIR}")

    # Install ultralytics if not available (comment out if already installed)
    try:
        from ultralytics import YOLO
        print("✅ ultralytics YOLOv8 is available")
    except ImportError:
        print("📦 Installing ultralytics...")
        import subprocess
        subprocess.check_call([sys.executable, "-m", "pip", "install", "--break-system-packages", "ultralytics"])
        from ultralytics import YOLO

    # Load model (pretrained on COCO if requested)
    model_path = f"yolov8{DATA_CONFIG['model_size']}.pt"
    print(f"🤖 Loading model: {model_path} (pretrained={DATA_CONFIG['pretrained']})")

    model = YOLO(model_path)

    # Overwrite model hyperparameters with our config
    # The 'overrides' dict lets us pass all training parameters at once
    overrides = dict(
        epochs=DATA_CONFIG["epochs"],
        imgsz=DATA_CONFIG["imgsz"],
        batch=DATA_CONFIG["batch"],
        device=DATA_CONFIG["device"],
        workers=DATA_CONFIG["workers"],
        close_mosaic=DATA_CONFIG["close_mosaic"],
        resume=DATA_CONFIG["resume"],
        save=DATA_CONFIG["save"],
        plots=DATA_CONFIG["plots"],
        optimizer=DATA_CONFIG["optimizer"],
        patience=DATA_CONFIG["patience"],
        dropout=DATA_CONFIG["dropout"],
        weight_decay=DATA_CONFIG["weight_decay"],
        momentum=DATA_CONFIG["momentum"],
        warmup_epochs=DATA_CONFIG["warmup_epochs"],
        label_smoothing=DATA_CONFIG["label_smoothing"],
        project=str(TRAINING_OUTPUT_DIR.parent),  # runs/ folder
        name="zebra_crossing_exp4",  # unique experiment name (changed from zebra_crossing_exp1)
        exist_ok=True,  # allow overwriting if experiment name exists
        data=str(DATA_YAML),  # <-- ADDED: dataset configuration path
    )

    print("\n🚀 Starting training...")
    print(f"   Parameters: epochs={DATA_CONFIG['epochs']}, imgsz={DATA_CONFIG['imgsz']}, batch={DATA_CONFIG['batch']}")
    print(f"   Device: {DATA_CONFIG['device']}")
    print(f"   Dataset: {data.get('train')}")
    print("-" * 60)

    # Run training
    results = model.train(**overrides)

    print("\n" + "=" * 60)
    print("✅ Training complete!")
    print(f"   Results saved to: {TRAINING_OUTPUT_DIR}")
    print("   You can launch inference/export with:")
    print(f"   yolo predict model={TRAINING_OUTPUT_DIR}/weights/best.pt source='path/to/image'")
    print("=" * 60)


if __name__ == "__main__":
    main()
