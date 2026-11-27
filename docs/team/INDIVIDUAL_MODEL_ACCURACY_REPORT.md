# Individual Model Accuracy Report

All measurements below were executed on `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (`6143.5 MB` VRAM) using `edge-ai/experiments/team-model-consolidation/evaluate_all_models.py` and saved to `edge-ai/experiments/team-model-consolidation/individual_accuracy_results.json`.

## 1. Waterlogging Models (IRDID Held-Out Test: 142 Images, 30 Pos / 112 Neg)

`irdid_test` contains image-level labels only; bounding-box mAP is **NOT EVALUABLE** on IRDID.

### 1.1 `waterlogging-cls-best.pt` (EfficientNet-B0, 224x224)

- **Classification Rating:** **A (Ready for Demo)**
- **ROC-AUC:** `0.9920` | **PR-AUC:** `0.9750`
- **Latency / Peak VRAM:** `32.69 ms/img` (including disk read loop) | `34.18 MB` allocated

| Threshold | TP | FP | TN | FN | Accuracy | Precision | Recall | Specificity | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `0.25` | 27 | 2 | 110 | 3 | 0.9648 | 0.9310 | 0.9000 | 0.9821 | 0.9153 |
| `0.35` | 27 | 1 | 111 | 3 | 0.9718 | 0.9643 | 0.9000 | 0.9911 | 0.9310 |
| `0.40` (selected) | 27 | 1 | 111 | 3 | 0.9718 | 0.9643 | 0.9000 | 0.9911 | 0.9310 |
| `0.50` | 24 | 1 | 111 | 6 | 0.9507 | 0.9600 | 0.8000 | 0.9911 | 0.8727 |

### 1.2 `waterlogging-road-hazard-yolov8n.pt` (YOLOv8n CMIRD, 960px, Class 2)

- **Classification Rating:** **C (Limited / Do Not Use for Primary Waterlogging)**
- **Latency / Peak VRAM:** `86.64 ms/img` | `78.02 MB` allocated
- Image-level evaluation only (class `2 = waterlogging`); bounding-box mAP is **NOT EVALUABLE** on IRDID.

| Threshold | TP | FP | TN | FN | Accuracy | Precision | Recall | Specificity | F1 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `0.25` | 2 | 12 | 100 | 28 | 0.7183 | 0.1429 | 0.0667 | 0.8929 | 0.0909 |
| `0.35` | 0 | 6 | 106 | 30 | 0.7465 | 0.0000 | 0.0000 | 0.9464 | 0.0000 |
| `0.45` | 0 | 1 | 111 | 30 | 0.7817 | 0.0000 | 0.0000 | 0.9911 | 0.0000 |

## 2. Road Damage Models (RDD2022 India Held-Out Phase 3: 200 Images, 316 GT Boxes)

Note: `phase3_validation` contains `114` `longitudinal_crack`, `0` `transverse_crack`, `104` `alligator_crack`, and `98` `pothole` ground-truth boxes. `mAP@0.50` is reported over present classes (`IoU >= 0.50`).

### 2.1 `rdd2022-yolov8s-p2-E.pt` (Selected Road Damage Model, YOLOv8s, 640px)

- **Classification Rating:** **B (Usable for Demo with Known Limitations)**
- **Throughput / Peak VRAM:** `12.70 FPS` (`78.74 ms/img` in dataset loop) | `164.98 MB` allocated
- **Overall @ `0.25`:** `TP=128`, `FP=86`, `FN=188`, `Precision=0.5981`, `Recall=0.4051`, `F1=0.4830`, `mAP@0.50=0.3125`
  - `longitudinal_crack` (`114` GT): `P=0.6333`, `R=0.3333`, `F1=0.4368`, `AP@0.50=0.2466`
  - `alligator_crack` (`104` GT): `P=0.5909`, `R=0.5000`, `F1=0.5417`, `AP@0.50=0.4246`
  - `pothole` (`98` GT): `P=0.5758`, `R=0.3878`, `F1=0.4634`, `AP@0.50=0.2664`

### 2.2 `rdd2022-yolov8s.pt` (Baseline, YOLOv8s, 640px)

- **Classification Rating:** **B** (superseded by `rdd2022-yolov8s-p2-E.pt`)
- **Throughput / Peak VRAM:** `12.34 FPS` | `136.33 MB` allocated
- **Overall @ `0.25`:** `TP=103`, `FP=52`, `FN=213`, `Precision=0.6645`, `Recall=0.3259`, `F1=0.4374`, `mAP@0.50=0.2708`

### 2.3 `rdd2022-yolov8s-india-ft.pt` (India-FT, YOLOv8s, 640px)

- **Classification Rating:** **C** (lower recall and mAP than baseline on Phase 3)
- **Throughput / Peak VRAM:** `12.74 FPS` | `194.86 MB` allocated
- **Overall @ `0.25`:** `TP=83`, `FP=66`, `FN=233`, `Precision=0.5570`, `Recall=0.2627`, `F1=0.3570`, `mAP@0.50=0.2026`

### 2.4 `rdd2022-yolov8m-indian-v2.pt` (V2-MAX)

- **Classification Rating:** **D (Blocked / Missing Checkpoint)**
- Checkpoint file is **MISSING** from both `omkar` and `feature_jeet` worktrees. Prior Colab Tesla T4 training report (`docs/team/ROAD_DAMAGE_V2_MAX_TRAINING_REPORT.md`) recorded `41.17%` Fast / `43.77%` TTA 3-Class `mAP@0.50` on `400` val / `300` test images (images absent on disk).

## 3. Human & Vehicle Detection (`yolo11n.pt`, 640px)

- **Classification Rating:** **C (Unvalidated on Indian Roads)**
- COCO-80 pretrained (`pedestrian`, `car`, `motorcycle`, `bus`, `truck`). Loads and runs cleanly in the 3-model pipeline, but **NO Indian-road labelled pedestrian/vehicle dataset exists locally**, so Indian-road detection accuracy is **NOT YET VALIDATED**.
