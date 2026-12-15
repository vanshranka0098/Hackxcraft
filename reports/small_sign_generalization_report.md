# Part 1 — Small-Sign Generalization & False-Negative Analysis

## 1. False-Negative Analysis (`models/signboard_yolov8n_v2.pt` on `valid`, `251` images)
At baseline (`imgsz=640, conf=0.25`):
- **`normal_signboard` (`99` instances):** `TP=71`, `FP=21`, **`FN=28`** (`P=0.7717`, `R=0.7172`)
  - **By Object Size:** `tiny (<0.002)`: **16** (`57.1%`), `small (0.002–0.01)`: **7** (`25.0%`), `med (0.01–0.05)`: **3**, `large (>=0.05)`: **2**
  - **By Source:** `mts` (Indian dashcam): **17**, `latzi` (street-view): **10**, `rf`: **1**
- **`damaged_signboard` (`174` instances):** `TP=162`, `FP=18`, **`FN=12`** (`P=0.9000`, `R=0.9310`)
  - **By Object Size:** `large (>=0.05)`: **9** (IoU `< 0.45` partial/split box), `med (0.01–0.05)`: **3**
  - **By Source:** `rf`: **9**, `latzi`: **3**

### Root Cause of `latzi_2022-04-07T12.18.45.frame31.jpg` Miss in Paint
- On the **raw** image (`1024x768`, 3 small normal signs with heights `3.3%–9.3%`), `signboard_yolov8n_v2.pt` **detects 2 of 3 signs** (`0.681`, `0.594` at `imgsz=640`; **`0.807`, `0.648` at `imgsz=960`**).
- When displayed inside **Microsoft Paint (`1938x1038`)**, Paint's toolbars and white canvas border shrink the sign pixels below the `imgsz=640` feature-map threshold.

## 2. Image Size & Confidence Sweep on `valid` (`test` kept untouched)
| `imgsz` | `conf` | Normal P | Normal R | Normal FN | Damaged P | Damaged R | Damaged FN | Speed (ms/img) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 640 | 0.10 | 0.6667 | 0.7677 | 23 | 0.8462 | 0.9483 | 9 | 9.39 |
| 640 | 0.15 | 0.7157 | 0.7374 | 26 | 0.8594 | 0.9483 | 9 | 9.01 |
| 640 | 0.20 | 0.7526 | 0.7374 | 26 | 0.8763 | 0.9368 | 11 | 9.09 |
| 640 | 0.25 | 0.7717 | 0.7172 | 28 | 0.9000 | 0.9310 | 12 | 8.68 |
| 640 | 0.30 | 0.8046 | 0.7071 | 29 | 0.9045 | 0.9253 | 13 | 8.88 |
| 800 | 0.10 | 0.6639 | 0.8182 | 18 | 0.7581 | 0.9368 | 11 | 11.24 |
| 800 | 0.15 | 0.7431 | 0.8182 | 18 | 0.8069 | 0.9368 | 11 | 11.05 |
| **800** | **0.20** | **0.7767** | **0.8081** | **19** | **0.8446** | **0.9368** | **11** | **11.31** |
| 800 | 0.25 | 0.8021 | 0.7778 | 22 | 0.8785 | 0.9138 | 15 | 10.98 |
| 960 | 0.20 | 0.6937 | 0.7778 | 22 | 0.7708 | 0.8506 | 26 | 13.21 |

## 3. Tiled Inference Comparison (`2x2` overlapping tiles + full image, `imgsz=640, conf=0.20`)
- **Result:** `Normal P=0.5957, R=0.8485 (FN=15)` | **`Damaged P=0.1846, FP=733`** | **`43.15 ms/img`** (`4.7x` slower).
- **Decision:** **Rejected.** Cropped tile boundaries split intact signs/textures into `733` false `damaged_signboard` detections.

## 4. Recommended Inference Configuration
- **Recommended Small-Sign Setting:** **`imgsz=800, conf=0.20`** (boosts `normal_signboard` recall on `valid` from **`71.72%` → `80.81%`** (`+9.09%`) and `damaged_signboard` recall from **`93.10%` → `93.68%`**, while keeping `normal` precision slightly higher at `77.67%` and inference at `11.31 ms/img`).
- **Standard Balanced Setting:** `imgsz=800, conf=0.25` (`normal P=80.21%, R=77.78%`; `damaged P=87.85%, R=91.38%`).
- **No retraining required:** `models/signboard_yolov8n_v2.pt` is preserved unchanged.
