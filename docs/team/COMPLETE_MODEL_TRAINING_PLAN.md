# Complete Model Training Plan (`RTX 3050 6GB`)

## 1. Hardware & Storage Baseline
- **Target GPU:** `NVIDIA GeForce RTX 3050 6GB Laptop GPU` (`6,143.5 MB` VRAM)
- **Disk Space:** `95.83 GB` free on `C:`

## 2. Recommended Next Training & Validation Actions
1. **Road Defect (`YOLOv8m @ 768px` V2-MAX on RTX 3050 6GB):**
   - Supply or re-run `edge-ai/scripts/train_indian_road_v2_max.py` after fetching `dronefreak/RDD2022` India split (`5,334` train / `400` val / `300` test).
   - **RTX 3050 6GB safe parameters:** `imgsz=768`, `batch=4` (or `batch=8` at `640px`), `amp=True`, `workers=0` (Windows-safe) to avoid 6 GB VRAM OOM (`Tesla T4` had `16 GB`).
   - Evaluate `rdd2022-yolov8m-indian-v2.pt` vs `rdd2022-yolov8s.pt` on the `300`-image unseen test split using identical `IoU >= 0.50` matching.
2. **Waterlogging (`EfficientNet-B0`):**
   - Merge `feature_jeet` waterlogging module (`edge-ai/models/waterlogging/`, `rules.py`, `main.py`, `demo_video.py`, tests) into `omkar` / `main` via PR, copy `waterlogging-cls-best.pt` to `edge-ai/models/pretrained/`, and validate on real Indian dashcam video.
   - To add localized puddle bounding boxes later, box-annotate `150–250` Indian street-level waterlogging frames instead of `256x256` close-ups.
3. **Human & Vehicle (`TrafficSafetyDetector` — `yolo11n.pt`):**
   - Curate `200–300` labelled Indian street frames (with `pedestrian`, `car`, `motorcycle`, `bus`, `truck` boxes) to establish baseline Indian-road Precision/Recall/mAP before deciding whether COCO `yolo11n.pt` needs Indian fine-tuning.
