# Phase 1 — Failure Analysis of `models/best.pt` (v1)

## 1. Investigation Scope
Evaluated `models/best.pt` (`YOLOv8n`, Epoch 16, `6.22 MB`, `CUDA: True`) at `conf=0.25, iou=0.45, imgsz=640` across all `316` validation and `172` test images in `datasets/signboard_damage_yolo/`.

## 2. Quantitative Failure Breakdown
| Split | Class | TP | FP | FN | Cross-Class Confusion |
|---|---|---:|---:|---:|---|
| **Valid** | `normal_signboard` (`0`) | 123 | 40 | 35 | `1/1` (`100%`) of Roboflow `rf_` normal signs misclassified as `damaged` (`rf_valid_d1315.jpg`, conf `0.807`) |
| **Valid** | `damaged_signboard` (`1`) | 161 | 25 | 10 | `0` |
| **Test** | `normal_signboard` (`0`) | 73 | 10 | 13 | `2/2` (`100%`) of Roboflow `rf_` normal signs misclassified as `damaged` (`rf_test_d0216.jpg` conf `0.909`, `rf_test_d1014.jpg` conf `0.468`) |
| **Test** | `damaged_signboard` (`1`) | 87 | 14 | 4 | `0` |

## 3. Exact Root Causes Identified
1. **Severe Source / Scale Shortcut Bias (Primary Root Cause):**
   - In v1 `train` (`1,200` images), `99.2%` of `normal_signboard` (`595/600`) came from `missing_sign_dataset` (tiny `960x540` dashcam boxes, area `0.0001–0.0038`), while `100%` of `damaged_signboard` (`600/600`) came from `verified_signboard_dataset` (close-up `640x640` letterboxed boxes, area `0.08–0.75`).
   - Consequently, `models/best.pt` learned a spurious shortcut: *"large/close-up sign = damaged; tiny distant dashcam sign = normal"*.
   - **Evidence:** `100%` of close-up `rf_` normal signs in valid (`1/1`) and test (`2/2`) were misclassified as `damaged_signboard` (confidence up to `0.909`).
2. **Tiny-Object Missed Detections (False Negatives):**
   - All `13` missed `normal_signboard` in `test` were tiny `mts_` dashcam signs (`area = 0.0002–0.0038`, e.g., `mts_1246_frame_619.png`, `mts_1370_frame_143.png`).
3. **Box Localization / Split-Box Errors on Damaged Signs:**
   - All `4` missed `damaged_signboard` in `test` (`rf_test_d0244.jpg`, `rf_test_d0303.jpg`, `rf_test_d0585.jpg`, `rf_test_d1127.jpg`) actually had predictions (`conf = 0.39–0.78`), but failed the `IoU >= 0.45` match against ground truth.
