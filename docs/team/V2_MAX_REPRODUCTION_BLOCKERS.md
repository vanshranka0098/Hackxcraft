# V2-MAX Reproduction Blockers (`rdd2022-yolov8m-indian-v2.pt`)

## 1. Identified Blockers
- **Missing Checkpoint:** `edge-ai/models/pretrained/rdd2022-yolov8m-indian-v2.pt` (`YOLOv8m @ 768px`, trained on Tesla T4) is gitignored and **not present** in either `omkar` or `feature_jeet`.
- **Missing Dataset Corpus:** `datasets/indian-road-v2/` contains only metadata/review JSONs (`5,334` train, `400` val, `300` test); the `6,034` `dronefreak/RDD2022` India images are not on disk.

## 2. Exact Reproduction Procedure (RTX 3050 6GB Safe)
1. Ensure `~5–10 GB` free disk space (currently `95.83 GB` free on `C:`).
2. Download `dronefreak/RDD2022` (`CC BY-SA 4.0`) and `dronefreak/rdd2022-yolov8m` (`AGPL-3.0`) per `datasets/indian-road-v2/dataset_acquisition_plan.md`.
3. Run `edge-ai/scripts/train_indian_road_v2_max.py` with RTX 3050 6GB-safe settings (`batch=4`, `imgsz=768`, `amp=True`, `workers=0`) — `batch=16` at `768px` risks 6 GB VRAM OOM.
4. Alternatively, obtain the original `rdd2022-yolov8m-indian-v2.pt` file directly from Omkar to evaluate on the `300`-image test split without retraining.
