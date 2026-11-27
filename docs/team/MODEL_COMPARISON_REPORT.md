# Model Comparison Report

Comparison of consolidated candidate checkpoints evaluated on identical held-out local datasets (`RTX 3050 6GB`).

## 1. Waterlogging Models (`irdid_test`, 142 Images)

| Model | Architecture | Input | Eval Mode | Precision | Recall | F1 | Accuracy | ROC-AUC | PR-AUC | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `waterlogging-cls-best.pt` | EfficientNet-B0 | 224x224 | Image cls (`0.40`) | **0.9643** | **0.9000** | **0.9310** | **0.9718** | **0.9920** | **0.9750** | **Selected** |
| `waterlogging-road-hazard-yolov8n.pt` | YOLOv8n | 960px | Image cls (`0.25`) | 0.1429 | 0.0667 | 0.0909 | 0.7183 | N/A | N/A | Rejected |

Note: Bounding-box mAP is not comparable on IRDID because IRDID provides image-level labels only.

## 2. Road Damage Models (`phase3_validation`, 200 Images / 316 GT Boxes @ `0.25` Conf, `0.50` IoU)

| Model | Architecture | TP | FP | FN | Precision | Recall | F1 | mAP@0.50 (present) | Peak VRAM | Decision |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `rdd2022-yolov8s-p2-E.pt` | YOLOv8s | **128** | 86 | **188** | 0.5981 | **0.4051** | **0.4830** | **0.3125** | 164.98 MB | **Selected** |
| `rdd2022-yolov8s.pt` | YOLOv8s | 103 | **52** | 213 | **0.6645** | 0.3259 | 0.4374 | 0.2708 | 136.33 MB | Baseline |
| `rdd2022-yolov8s-india-ft.pt` | YOLOv8s | 83 | 66 | 233 | 0.5570 | 0.2627 | 0.3570 | 0.2026 | 194.86 MB | Rejected |
| `rdd2022-yolov8m-indian-v2.pt` | YOLOv8m | — | — | — | — | — | — | — | — | **Missing** |

## 3. Traffic & Safety Model (`yolo11n.pt`)

- No alternative human/vehicle checkpoint exists in the repository.
- Selected as the active `TrafficSafetyDetector` checkpoint (`conf=0.25`, `imgsz=640`) with explicit caveat that Indian-road accuracy is unvalidated.
