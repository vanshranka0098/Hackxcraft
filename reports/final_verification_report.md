# MargDarshak — Final Verification Report

## 1. Summary of Changes
- **Model & Inference Settings (Part 1):** Preserved `models/best.pt` and `models/signboard_yolov8n_v2.pt` untouched. Validated `imgsz=800, conf=0.20` on `valid` (`251` images) as the optimal small-sign configuration without retraining.
- **OBS Studio 33.0.1 + Direct Capture Integration (Part 2):** Updated `scripts/screen_live_detect.py` and `launch_screen_detection.bat` with a `Mode` selector (`Direct Screen / Window` and `OBS Capture (Virtual Cam)`), `Size` (`640`/`800`/`960`), `Conf` (`0.20` default), and automatic OBS Virtual Camera reconnection.

## 2. Small-Sign Detection Results (Validation Split, `251` Images)
| Setting | Normal P | Normal R | Normal FN | Damaged P | Damaged R | Damaged FN | Speed (ms/img) |
|---|---:|---:|---:|---:|---:|---:|---:|
| Baseline (`imgsz=640, conf=0.25`) | 0.7717 | 0.7172 | 28 | 0.9000 | 0.9310 | 12 | 8.68 ms |
| **Recommended (`imgsz=800, conf=0.20`)** | **0.7767** | **0.8081** | **19** | **0.8446** | **0.9368** | **11** | **11.31 ms** |
| Tiled 2×2+Full (`imgsz=640, conf=0.20`) | 0.5957 | 0.8485 | 15 | 0.1846 | 0.9540 | 8 | 43.15 ms |

*(Independent `test` split remains untouched at `mAP@50 = 0.9133`, `normal R = 0.7226`, `damaged R = 0.9451`.)*

## 3. Verified Test Suite Results
- **GUI Lifecycle Tests (`tests/test_live_inference_tool.py`):** **4/4 PASS**
- **OBS Virtual Cam Mode (`Device 2`, `1280x720`):** Connect (`RUNNING`), Stop (`IDLE`), and Restart (`RUNNING`) **PASS**
- **Direct Window Capture (`Paint`, `rf_test_d0059.jpg`, `imgsz=800, conf=0.20`):** Verified end-to-end
- **`edge-ai` Unit Test Suite (`PYTHONPATH=edge-ai`):** **84/84 PASS**
- **Preserved Files:** `models/best.pt`, `models/signboard_yolov8n_v2.pt`, `MissingTSMini.zip`, `missing_sign_dataset/`, `verified_signboard_dataset/`, and `J:\margdarshak_datasets\signboard_v2_yolo\` all intact.
