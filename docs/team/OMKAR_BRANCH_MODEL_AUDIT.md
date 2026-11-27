# `omkar` Branch Model Audit

- **Branch:** `omkar` @ `6b6ebadba924b8016cf714924cc6b01da0524e4d` (`accuracy improved`)
- **Parent Commit:** `eb5c3d1` (`feat(edge-ai): complete edge pipeline hardening and monitoring`)

## 1. Files Introduced by `6b6ebad`
- `edge-ai/scripts/train_indian_road_v2_max.py` (`920` lines)
- `docs/team/ROAD_DAMAGE_V2_MAX_TRAINING_REPORT.md` (`54` lines)
- `datasets/indian-road-v2/metadata/dataset_integrity_report.json`
- `datasets/indian-road-v2/metadata/review_audit_log.json`
- `datasets/indian-road-v2/metadata/review_decisions.json`

## 2. Audit Findings by Category
- **Pothole & Crack (`V2-MAX`):** `train_indian_road_v2_max.py` implements human-review box repair, full-corpus `dronefreak/RDD2022` Indian split (`5,334` train / `400` val / `300` test), `YOLOv8m @ 768px`, and validation-only threshold calibration (`0.18`). However, the trained `rdd2022-yolov8m-indian-v2.pt` checkpoint and image files are gitignored and **not present in `omkar`**, so the reported Tesla T4 metrics (`41.17%` Fast / `43.77%` TTA `3-Class mAP@0.50`) could not be independently re-executed in `omkar`.
- **Waterlogging:** Not present in `omkar` (exists in the separate `feature_jeet` worktree).
- **Human & Vehicle (`TrafficSafetyDetector` / `yolo11n.pt`):** Interface and mocked tests exist in `omkar`; `yolo11n.pt` weights are missing in `omkar`, and Indian-road accuracy is `NOT YET VALIDATED`.
