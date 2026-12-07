# Consolidated Edge AI Readiness (`omkar` Worktree)

- **Branch / Commit:** `omkar` @ `6b6ebadba924b8016cf714924cc6b01da0524e4d`
- **Automated Tests (`omkar`):** `test_consolidation_reproducibility.py` + existing suite (see latest test run).
- **Consolidated Models Available in `edge-ai/experiments/team-model-consolidation/models/`:**
  - Waterlogging: `waterlogging-cls-best.pt` (`EfficientNet-B0`, `F1=0.9310` on IRDID `142` test, frame-level presence) + `waterlogging-road-hazard-yolov8n.pt` (fallback).
  - Road Damage: `rdd2022-yolov8s.pt`, `rdd2022-yolov8s-p2-E.pt`, `rdd2022-yolov8s-india-ft.pt` (`rdd2022-yolov8m-indian-v2.pt` `MISSING`).
  - Human & Vehicle: `yolo11n.pt` (Indian-road accuracy `NOT YET VALIDATED`).
- **Simultaneous 3-Model Sequential Performance (`RTX 3050 6GB`):** `11.60 FPS` (`86.22 ms` mean), `168.95 MB` peak allocated / `194.00 MB` peak reserved VRAM.
- **Remaining Integration Tasks:** Merge `feature_jeet` waterlogging + `demo_video.py` into `omkar`/`main` via PR, supply `rdd2022-yolov8m-indian-v2.pt`, run real recorded road-video validation, and implement `POST /api/v1/events/batch` in `backend/`.
