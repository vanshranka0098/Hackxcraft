# MargDarshak — Final Project Model Improvement Report

## 1. Root Cause Resolved
- **Old `models/best.pt` (v1) Failure:** Trained on `99.2%` `mts_` tiny dashcam `normal_signboard` vs `100%` `rf_` close-up `damaged_signboard`, causing a scale/source shortcut that misclassified `100%` of close-up `rf_` normal signs as `damaged` and missed `56%` of street-view normal signs (`R=0.4194`).
- **Fix:** Added `Latzi/TrafficSigns-Raw` (`CC BY 4.0`) street-view photographs containing both `normal_signboard` and `damaged_signboard` in the same camera domain, deduplicated globally (263 near/flip duplicates removed), and split strictly by source/`component_id`/`video_id` into `configs/dataset_v2.yaml`.

## 2. Reproducible Commands & Artifacts
- **Dataset Config:** `configs/dataset_v2.yaml` (`J:\margdarshak_datasets\signboard_v2_yolo\`)
- **Train Command:** `python scripts/train.py --data configs/dataset_v2.yaml --model yolov8n.pt --epochs 25 --imgsz 640 --batch 16 --patience 8 --workers 0 --project J:\margdarshak_runs\v2_experiments --name yolov8n_v2`
- **Evaluate Command:** `python scripts/evaluate.py --weights models/signboard_yolov8n_v2.pt --data configs/dataset_v2.yaml --split test`
- **Winning Checkpoint:** `models/signboard_yolov8n_v2.pt` (`6.20 MB`; old `models/best.pt` preserved untouched)
- **Recommended Inference Settings:** `conf=0.25`, `iou=0.45`, `imgsz=640`
- **Live Inference Tool:** `launch_screen_detection.bat` or `python scripts/screen_live_detect.py --weights models/signboard_yolov8n_v2.pt --conf 0.25`

## 3. Remaining Limitations
1. Most `damaged_signboard` examples still originate from `verified_signboard_dataset` (`640x640` letterboxed) while `Latzi` contributed `15` unique damaged street-view images; collecting additional Indian dashcam damaged signboards will further improve local generalization.
2. Very small distant signs (`< 10x10` px at `640x640`) remain the primary source of missed detections (`FN`).
