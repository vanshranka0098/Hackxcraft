# MargDarshak Signboard Models (`models/`)

This directory is kept **standalone and separate** from `edge-ai/`, `backend/`, and `frontend/` so the trained signboard detector can be exported or integrated into the main MargDarshak project without coupling or modifying application code.

## Model Files
- `signboard_yolov8n_v2.pt` — Primary YOLOv8n model (`6.20 MB`), classes:
  - `0: normal_signboard`
  - `1: damaged_signboard`
- `best.pt` — Legacy v1 checkpoint (preserved untouched).
- `exported/signboard_yolov8n_v2.onnx` — Exported ONNX model (generated via `scripts/export_model.py`).
- `model_manifest.json` — Machine-readable metadata, SHA-256 checksums, and recommended inference settings (`imgsz=800`, `conf=0.20`, `iou=0.45`).

## Export for Main Project Integration
```bash
# Export to ONNX (recommended for edge / ONNX Runtime)
python scripts/export_model.py --weights models/signboard_yolov8n_v2.pt --format onnx --imgsz 800

# Optional: export to TorchScript
python scripts/export_model.py --weights models/signboard_yolov8n_v2.pt --format torchscript --imgsz 800
```

## Integrate into `edge-ai/` (Zero Code Changes Required)
`edge-ai/models/infrastructure/detector.py` (`InfrastructureSignboardDetector`) accepts either `.pt` or `.onnx` directly:
```python
from datetime import datetime, timezone
from models.infrastructure import InfrastructureSignboardDetector
from inference.base_detector import DetectorConfig

detector = InfrastructureSignboardDetector(
    model_path="models/exported/signboard_yolov8n_v2.onnx",
    config=DetectorConfig(conf_threshold=0.20, iou_threshold=0.45, imgsz=800),
)
detector.load()
detections = detector.predict(frame_bgr, camera_id="CAM-SIDE", timestamp=datetime.now(timezone.utc))
```
