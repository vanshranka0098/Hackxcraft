# MargDarshak — Zebra Crossing Detection Model Handover

## Classes
The trained YOLOv8n model detects **2 classes**:
- `0`: `clear_zebra_crossing`
- `1`: `faded_zebra_crossing`

Dataset schema: `combined_dataset/data.yaml`

---

## Final Trained Model Checkpoint (Exp4)
- **Final Checkpoint:** `runs/detect/runs/train/zebra_crossing_exp4/weights/best.pt` (`6.21 MB`)
- **Verified Exp4 Metrics** (`exp4_verified_final_metrics.txt`, `combined_dataset/images/val`):
  - `IoU >= 0.25`: Precision `1.000`, Recall `85.7%`, F1 `0.923`
  - `IoU >= 0.50`: Precision `0.750`, Recall `75.0%`, F1 `0.750`
  - `IoU >= 0.75`: Precision `0.583`, Recall `63.6%`, F1 `0.609`

> **Script Path Compatibility Note:**
> - `test_exp4_live.py` loads the final **Exp4** checkpoint (`runs/detect/runs/train/zebra_crossing_exp4/weights/best.pt`).
> - `inference_tool.py`, `live_camera_inference.py`, and `run_live_camera.bat` reference `runs/train/zebra_crossing_exp2/weights/best.pt` (`6.21 MB`), which is also included so all existing scripts run without modification.

---

## Quick Start for Integration

### 1. Load the Final Exp4 Model in Python
```python
from ultralytics import YOLO

model = YOLO("annotation-studio/runs/detect/runs/train/zebra_crossing_exp4/weights/best.pt")
results = model.predict(source="path/to/image_or_video", conf=0.25, iou=0.45)

for r in results:
    for box in r.boxes:
        cls_id = int(box.cls[0])
        label = model.names[cls_id]  # 'clear_zebra_crossing' or 'faded_zebra_crossing'
        conf = float(box.conf[0])
        xyxy = box.xyxy[0].tolist()
        print(label, round(conf, 3), xyxy)
```

### 2. Run Provided Inference Scripts (from `annotation-studio/`)
- **Exp4 Live Camera (OBS Virtual Camera):** `python test_exp4_live.py`
- **GUI Image/Video Inference Tool:** `python inference_tool.py`
- **Live DroidCam Inference:** `python live_camera_inference.py` or `run_live_camera.bat`
- **Training Script:** `train_zebra.py`
