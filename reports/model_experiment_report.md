# Phase 4 — Model Experiment Report

## 1. Controlled Experiments (`configs/dataset_v2.yaml`)
Both candidates were trained on `J:\margdarshak_datasets\signboard_v2_yolo\` (`train: 990`, `valid: 251`, `test: 159` untouched) on **NVIDIA GeForce RTX 3050 6GB Laptop GPU** (`epochs=25`, `imgsz=640`, `batch=16`, `patience=8`, `seed=42`, `workers=0`, `amp=True`).

| Model | Params | Size | Valid P | Valid R | Valid mAP@50 | Valid mAP@50:95 | Valid `damaged` R | Valid `damaged` mAP@50 | Inference ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **`yolov8n_v2`** | 3.13M | 6.20 MB | 0.873 | 0.768 | 0.847 | 0.617 | 0.869 | **0.936** | **3.3 ms** |
| **`yolov8s_v2`** | 11.13M | 21.47 MB | **0.879** | **0.832** | **0.864** | **0.634** | **0.897** | 0.929 | 4.9 ms |

## 2. Phase 5 — Confidence Threshold Sweep (`yolov8s_v2` on `valid`)
| Conf | Normal P | Normal R | Normal F1 | Damaged P | Damaged R | Damaged F1 |
|---:|---:|---:|---:|---:|---:|---:|
| 0.15 | 0.7788 | 0.8182 | 0.7980 | 0.8438 | 0.9310 | 0.8852 |
| 0.20 | 0.8081 | 0.8081 | 0.8081 | 0.8526 | 0.9310 | 0.8901 |
| **0.25** | 0.8316 | 0.7980 | 0.8144 | 0.8710 | **0.9310** | 0.9000 |
| 0.30 | 0.8462 | 0.7778 | 0.8105 | **0.9096** | 0.9253 | **0.9174** |
| 0.35 | 0.8636 | 0.7677 | 0.8128 | 0.9138 | 0.9138 | 0.9138 |
| 0.40 | 0.8929 | 0.7576 | 0.8197 | 0.9235 | 0.9023 | 0.9128 |

`conf=0.25` was selected as the default operating threshold to maximize `damaged_signboard` recall (`0.9310`) while maintaining high precision (`0.8710`).
