# MargDarshak — AI Model Deployment & Safety Guide (4-Model Scope)

This deployment includes **exactly four AI models**, all verified present in the repository and compatible with CPU inference (`device="cpu"` / `"auto"`).

## 1. Four-Model Inventory & Verified Specifications

| Model | Detector Class | Weight Path | Size | Verified Classes (`model.names`) | Task |
|---|---|---|---|---|---|
| **Pothole** | `RoadDefectDetector` (`edge-ai/models/road-defects/detector.py`) | `projects/pothole-computer-vision/best.pt` | 17.89 MB | `{0: 'pothole'}` | `detect` |
| **Footpath** | `FootpathDetector` (`edge-ai/models/footpath/detector.py`) | `edge-ai/models/pretrained/footpath-yolo11s-seg-v1.0.pt` | 19.56 MB | `{0: 'footpath', 1: 'footpath_damaged', 2: 'footpath_obstruction'}` | `segment` |
| **Zebra Crossing** | `ZebraCrossingDetector` (`edge-ai/main.py`) | `annotation-studio/models/zebra_crossing/best.pt` | 6.21 MB | `{0: 'clear_zebra_crossing', 1: 'faded_zebra_crossing'}` | `detect` |
| **Signboard** | `InfrastructureDetector` (`edge-ai/models/infrastructure/detector.py`) | `models/signboard_yolov8n_v2.pt` | 6.20 MB | `{0: 'normal_signboard', 1: 'damaged_signboard'}` | `detect` |

## 2. Weight Storage & RAM Requirements

- **Total Weight Size**: `49.86 MB` across all 4 `.pt` checkpoints (each is well under GitHub's 100 MB limit; `.gitignore` excludes `*.pt` by default except `annotation-studio/models/zebra_crossing/best.pt` and `projects/pothole-computer-vision/best.pt`).
- **Recommended Production Storage**: Store production weights in AWS S3, Cloudflare R2, Hugging Face Hub, or GitHub Releases and fetch during Python inference container provisioning via `MODEL_STORAGE_BASE_URL`.
- **Estimated Footprint (CPU inference)**:
  - Storage: ~50 MB for the 4 `.pt` weights + ~1.5 GB for Python ML dependencies (`torch`, `ultralytics`, `opencv-python`).
  - RAM: ~1.5–2.5 GB when running all 4 YOLO models concurrently in `edge-ai/main.py`.
  - **Hosting Note**: Keep `backend/` (~150 MB RAM, no `torch`/`ultralytics`) on Render/Railway, and run `edge-ai/` on a >=2 GB RAM Python/GPU host.

## 3. Signboard Class Map Note

`InfrastructureDetector` defaults `INFRASTRUCTURE_CLASS_MAP` to `{0: 'damaged_signboard', 1: 'broken_divider', 2: 'damaged_guardrail', 3: 'damaged_sign_pole'}`, whereas `models/signboard_yolov8n_v2.pt` outputs `{0: 'normal_signboard', 1: 'damaged_signboard'}`. When instantiating `InfrastructureDetector` directly with `signboard_yolov8n_v2.pt`, pass `class_map={0: 'normal_signboard', 1: 'damaged_signboard'}` (or use `edge-ai/main.py`, which configures signboard inference).

## 4. Independent Model Testing

```bash
PYTHONPATH=edge-ai python -m unittest edge-ai/tests/test_road_defect_detector.py -v
PYTHONPATH=edge-ai python -m unittest edge-ai/tests/test_footpath_detector.py -v
PYTHONPATH=edge-ai python -m unittest edge-ai/tests/test_infrastructure_detector.py -v
```
