# Phase 6 — Final Independent Model Evaluation (`test` split)

Evaluated on the **untouched v2 test split** (`159` images, `184` instances: `93` `normal_signboard`, `91` `damaged_signboard` across `verified_signboard_dataset`, `Latzi/TrafficSigns-Raw`, and `missing_sign_dataset`).

## 1. Quantitative Comparison (Ultralytics `evaluate.py`)
| Model | Overall P | Overall R | Overall F1 | Overall mAP@50 | Overall mAP@50:95 | Normal R | Normal mAP@50 | Damaged P | Damaged R | Damaged F1 | Damaged mAP@50 | Damaged mAP@50:95 | Inference ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `models/best.pt` (old v1) | 0.8457 | 0.6558 | 0.7387 | 0.7246 | 0.5271 | 0.4194 | 0.5134 | 0.8712 | 0.8922 | 0.8816 | 0.9359 | 0.7302 | 8.66 ms |
| **`models/signboard_yolov8n_v2.pt`** | **0.9354** | 0.8338 | **0.8817** | **0.9133** | 0.7019 | 0.7226 | 0.8684 | **0.9136** | **0.9451** | **0.9290** | **0.9582** | 0.8054 | **4.75 ms** |
| `yolov8s_v2` | 0.9299 | **0.8379** | 0.8815 | 0.9126 | **0.7107** | **0.7527** | **0.8767** | 0.9121 | 0.9231 | 0.9176 | 0.9485 | **0.8141** | 9.27 ms |

## 2. Box-Level Match at `conf=0.25, iou=0.45`
- **`old_v1_best`:** Normal `TP=41, FP=14, FN=52 (R=0.4409)` | Damaged `TP=87, FP=17, FN=4 (R=0.9560)`
- **`yolov8n_v2`:** Normal `TP=74, FP=11, FN=19 (R=0.7957)` | Damaged `TP=89, FP=11, FN=2 (R=0.9780)`

## 3. Winning Model Selection
Selected **`models/signboard_yolov8n_v2.pt`** (`6.20 MB`, `4.75 ms` GPU inference) over `yolov8s_v2` because it achieved the highest `damaged_signboard` recall (`0.9451` / `0.9780` at `conf=0.25`), highest `damaged_signboard` precision (`0.9136`), highest `damaged_signboard` F1 (`0.9290`), and highest `damaged_signboard` mAP@50 (`0.9582`) while being **3.5x smaller** and **2x faster** for edge deployment.

## 4. Visual Evaluation Gallery
Side-by-side comparison images (`OLD best.pt` vs `NEW signboard_yolov8n_v2`) saved in `J:\margdarshak_runs\v2_eval\gallery\` (`9` test images across `latzi_`, `rf_test_`, and `mts_`).
