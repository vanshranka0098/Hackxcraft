# Stage C — Training Report

## 1. Model Selection & Hardware
- **Selected Baseline Architecture:** `YOLOv8n` (`yolov8n.pt`, 3.01M parameters during training / 3.13M fused, 8.6 GFLOPs, `6.22 MB` final stripped `models/best.pt`).
- **Rationale:** Designed for edge deployment on bus-mounted compute (Jetson / Mini-PC) and trained on **NVIDIA GeForce RTX 3050 6GB Laptop GPU** (`CUDA: True`, PyTorch `2.14.0+cu130`, Ultralytics `8.4.218`).
- **Secondary Candidate (`yolov8s`) Note:** Not trained in this run due to `C:` drive reaching `0.00 GB` free during Epoch 17 of `yolov8n_baseline` (resolved by moving `runs/` to `J:\margdarshak_runs` and stripping optimizer state).

## 2. Hyperparameters & Reproducibility
- **Dataset Config:** `configs/dataset.yaml` (`train: 1,200`, `valid: 316`, `test: 172` — `test` untouched during training)
- **Command:** `python scripts/train.py --model yolov8n.pt --epochs 25 --imgsz 640 --batch 16 --patience 8 --workers 0 --name yolov8n_baseline`
- **Settings:** `imgsz=640`, `batch=16`, `seed=42`, `deterministic=True`, `amp=True`, `patience=8`, `workers=0` (required on Windows to avoid `WinError 1114` `shm.dll` DataLoader spawn failure).

## 3. Training Progression (`yolov8n_baseline`)
- **Best Checkpoint:** Epoch **16** (`best.pt` saved prior to `C:` disk full at Epoch 17 `last.pt` write)
  - Validation `Precision`: `0.8339`
  - Validation `Recall`: `0.7935`
  - Validation `mAP@50`: **`0.8573`**
  - Validation `mAP@50:95`: **`0.5972`**
- **Artifacts:**
  - Final inference weights (optimizer stripped): `models/best.pt` (`6.22 MB`)
  - Full training logs & curves: `J:\margdarshak_runs\signboard\yolov8n_baseline\` (`results.csv`, `weights/best.pt`)
