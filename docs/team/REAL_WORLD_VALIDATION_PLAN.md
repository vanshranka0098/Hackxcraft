# Real-World Validation Plan

## 1. Current Status
- **Real-world recorded road video validation:** **`PENDING`** (no real `.mp4`/`.avi` bus or dashcam footage exists in `omkar` or `feature_jeet`).
- **Live camera / RTSP / serial GPS hardware validation:** **`PENDING`**.

## 2. Pre-Flight Verification Command
```powershell
$env:PYTHONPATH="edge-ai"
python edge-ai/scripts/verify_deployment.py `
  --device auto `
  --traffic-model edge-ai/models/pretrained/yolo11n.pt `
  --road-model edge-ai/models/pretrained/rdd2022-yolov8s.pt
```

## 3. Recorded-Video Validation Procedure
1. Place the local checkpoints (`yolo11n.pt`, `rdd2022-yolov8s.pt`, and `waterlogging-cls-best.pt` if merged from `feature_jeet`) under `edge-ai/models/pretrained/`.
2. Run `field_validate.py` on a real recorded Indian dashcam/bus clip:
```powershell
$env:PYTHONPATH="edge-ai"
python edge-ai/scripts/field_validate.py `
  --video path/to/indian_bus_clip.mp4 `
  --camera-id CAM-FRONT `
  --traffic-model edge-ai/models/pretrained/yolo11n.pt `
  --road-model edge-ai/models/pretrained/rdd2022-yolov8s.pt `
  --device cuda `
  --conf-threshold 0.25 `
  --output-json ./field_validation_report.json
```
3. Manually inspect `measured_results`, false positives, missed detections (lighting, rain glare, motion blur, occlusion), and `acceptance_evaluation` before claiming real-world readiness.
4. For `WaterloggingClassifierDetector`, document explicitly that `BBox(0.0, 0.0, 1.0, 1.0)` indicates **frame-level waterlogging presence**, not localized puddle boundaries.
