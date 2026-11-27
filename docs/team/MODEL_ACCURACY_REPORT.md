# Model Accuracy Report (`omkar` Audit)

All metrics below distinguish between **image-level classification** and **object-detection bounding-box mAP**. Unverified models are marked `NOT YET VALIDATED`.

## 1. Waterlogging Detection (Audited from `feature_jeet` — Not Yet Merged into `omkar`)
Evaluated on `142` untouched IRDID test images (`30` `waterlogged_road` positives, `112` negatives across 5 classes; **image-level classification**, NOT bounding-box mAP):

| Model | Threshold / `imgsz` | TP | FP | TN | FN | Precision | Recall | F1 | Accuracy | Latency / FPS |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline YOLO (`waterlogging-road-hazard-yolov8n.pt`) | `0.25` / `640` | 3 | 10 | 102 | 27 | 23.1% | 10.0% | 14.0% | 73.9% | `8.35 ms` / `119.76` |
| Fine-Tuned YOLO (`wl_mendeley_v1`) | `0.25` / `640` | 0 | 11 | 101 | 30 | 0.0% | 0.0% | 0.0% | 71.1% | `8.08 ms` / `123.71` |
| **`WaterloggingClassifierDetector` (`EfficientNet-B0`)** | **`0.40` / `224`** | **27** | **1** | **111** | **3** | **96.43%** | **90.00%** | **93.10%** | **97.18%** | **`7.89 ms` / `126.78`** |

- **Caveat:** `EfficientNet-B0` emits whole-frame `BBox(0.0, 0.0, 1.0, 1.0)` (frame-level presence, not puddle localization).

## 2. Pothole & Crack Detection (`RoadDefectDetector`)
- **Independently Verified (`200` unseen RDD2022 India images, `316` GT boxes, `IoU >= 0.50`):**
  - `rdd2022-yolov8s.pt` (baseline): `3-Class mAP@0.50=42.28%`, `4-Class=31.71%`, `mAP@0.50:0.95=18.70%`, `@0.25 P=66.45%, R=32.59%, F1=43.74%` (`13.8 ms` / `72.6 FPS`).
  - `rdd2022-yolov8s-p2-E.pt` (Phase 2 Exp E): `3-Class mAP@0.50=41.90%`, `@0.25 P=59.81%, R=40.51%, F1=48.30%` (`13.7 ms` / `72.8 FPS`).
- **Reported in `omkar` (`ROAD_DAMAGE_V2_MAX_TRAINING_REPORT.md`, `300` unseen test images, `408` GT boxes, Tesla T4 — NOT locally re-verified due to missing `.pt` and dataset images):**
  - `V2-MAX Fast (768px)`: `3-Class mAP@0.50=41.17%`, `4-Class=32.07%`, `@0.25 P=62.37%, R=42.65%, F1=50.66%` (`40.8 ms` / `24.5 FPS`).
  - `V2-MAX + Multi-Scale TTA (768px)`: `3-Class mAP@0.50=43.77%`, `4-Class=37.59%`, `@0.25 P=52.63%, R=46.57%, F1=49.41%` (`90.7 ms` / `11.0 FPS`).

## 3. Human & Vehicle Detection (`TrafficSafetyDetector` — `yolo11n.pt`)
- **Indian-Road Accuracy:** `NOT YET VALIDATED` (no labelled Indian-road pedestrian/vehicle ground-truth benchmark exists in the repository).
- **Synthetic CUDA Latency (`640x480`, RTX 3050 6GB):** `mean=9.227 ms`, `p95=11.891 ms`, `108.309 FPS`, `71.626 MB` peak allocated VRAM.
