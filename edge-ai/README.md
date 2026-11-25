# MargDarshak Edge AI (`edge-ai/`)

On-bus computer vision and event-generation pipeline for MargDarshak:

```text
Camera / Video (VideoStreamManager + FrameRouter)
   │
   ▼  FrameData (BGR ndarray, camera_id, frame_number, UTC timestamp)
Detectors (TrafficSafetyDetector / RoadDefectDetector / InfrastructureDetector / ONNXDetector)
   │
   ▼  List[Detection] (normalized BBox, class_name, confidence)
Multi-Camera ByteTracker (MultiCameraTracker + KalmanBoxTracker)
   │
   ▼  Tracked List[Detection] (assigned track_id)
EventRuleEngine + EventBuilder + EventEnvelopeSchema / validate_event (API Contract v1.0.0)
   │
   ▼  Validated event JSON envelopes (optional GPS + on-demand Vigilant ALPR)
SQLiteOutbox (`events_outbox` WAL queue: pending / in_flight / acknowledged / retry / dead_letter)
```

---

## 1. Architecture & Component Responsibilities

| Component | Module | Responsibility |
|---|---|---|
| **Geometry & Types** | `common/bbox.py`, `common/types.py` | `BBox` coordinates/IoU math and `Detection` value objects. |
| **Video / Camera Stream** | `inference/stream_manager.py`, `inference/frame_router.py` | OpenCV capture lifecycle, frame skipping, UTC timestamps, and camera-to-module routing (`DEFAULT_CAMERA_ROUTES`). |
| **Detectors** | `inference/base_detector.py`, `yolo_detector.py`, `onnx_detector.py`, `models/*` | Unified `BaseDetector` interface (`load`, `predict`, `unload`), YOLO & ONNX backends, class mapping. |
| **Tracking** | `tracking/tracker.py`, `tracking/kalman.py` | Per-camera `ByteTracker` with Kalman constant-velocity prediction and 2-stage IoU assignment. |
| **Event Generation** | `event-generator/rules.py`, `builder.py`, `validator.py` | Confidence gating, per-class cooldowns, API Contract v1.0.0 JSON formatting, Pydantic validation (`EventEnvelopeSchema`, `validate_event`). |
| **GPS Ingestion** | `gps/nmea_parser.py`, `gps/reader.py` | NMEA parsing from serial or mock GPS files; degrades gracefully when unavailable. |
| **Vigilant ALPR** | `models/vigilant-alpr/controller.py`, `ocr.py` | Bounded frame ring buffer + on-demand plate/OCR triggered strictly on `incident.candidate`. |
| **Durable Outbox** | `storage/outbox.py`, `storage/migrations.py` | Local SQLite WAL queue (`pending`, `in_flight`, `acknowledged`, `retry`, `dead_letter`). |
| **Pipeline Runner** | `main.py` | `EdgePipeline` orchestrator, `PipelineConfig`, structured logging, failure isolation, and CLI. |

---

## 2. Installation & Dependencies

Run from the repository root with `PYTHONPATH=edge-ai`:

- Python `3.11+` (verified on Python `3.14.0`)
- Core packages: `numpy`, `opencv-python`, `pydantic`, `scipy`, `ultralytics`, `torch`, `torchvision`
- Optional: `onnxruntime` (for `--backend onnx` or `.onnx` weights), `pyserial` (for serial GPS), `easyocr` (for ALPR OCR)

> **Note:** Pretrained `.pt` / `.onnx` model weights under `edge-ai/models/pretrained/` are gitignored and must be placed locally before running real inference.

---

## 3. Running the Pipeline (CLI)

### Video-File Execution
```powershell
$env:PYTHONPATH="edge-ai"
python edge-ai/main.py `
  --video path/to/road_clip.mp4 `
  --camera-id CAM-FRONT `
  --traffic-model edge-ai/models/pretrained/yolo11n.pt `
  --road-model edge-ai/models/pretrained/rdd2022-yolov8s.pt `
  --backend auto `
  --device auto `
  --outbox-db ./edge_storage.db
```

### Live-Camera Execution
```powershell
$env:PYTHONPATH="edge-ai"
python edge-ai/main.py `
  --camera 0 `
  --camera-id CAM-FRONT `
  --traffic-model edge-ai/models/pretrained/yolo11n.pt `
  --device auto `
  --max-cycles 100
```

### CLI Argument Reference

| Flag | Default | Description |
|---|---|---|
| `--video` | `None` | Local video file path (mutually exclusive with `--camera`; one of `--video` or `--camera` is required). |
| `--camera` | `None` | Live OpenCV camera index (`>= 0`, mutually exclusive with `--video`). |
| `--camera-id` | `CAM-FRONT` | Logical camera identifier attached to `FrameData` and events. Single-camera CLI runs route this camera to all configured CLI detectors. |
| `--frame-skip` | `0` | Number of frames skipped between processed reads (`>= 0`). |
| `--traffic-model` | `None` | Path to traffic & safety weights (`.pt` or `.onnx`). |
| `--road-model` | `None` | Path to road-damage weights (`.pt` or `.onnx`). |
| `--backend` | `auto` | Detector backend (`auto`, `yolo`, `onnx`). `auto` selects `onnx` for `.onnx` files, else `yolo`. |
| `--device` | `auto` | Execution device (`auto`, `cpu`, `cuda`, `cuda:0`). |
| `--conf-threshold` | `None` | Optional confidence override in `[0.0, 1.0]` applied to enabled CLI detectors and CLI `EventRuleEngine` rules. |
| `--gps-file` | `None` | Optional mock NMEA GPS log file. |
| `--outbox-db` | `./edge_storage.db` | SQLite outbox database path. |
| `--max-cycles` | `None` | Stop after N polling cycles (`>= 1`, `None` runs until streams end). |
| `--device-id` / `--bus-id` | `BUS-001-EDGE-01` / `BUS-001` | Edge device and vehicle identifiers. |
| `--log-level` | `INFO` | Python logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`). |

---

## 4. Python API Usage

Run with `PYTHONPATH=edge-ai` (or `sys.path.insert(0, "edge-ai")`):

```python
from main import CameraConfig, DetectorModuleConfig, EdgePipeline, OutboxConfig, PipelineConfig

config = PipelineConfig(
    device_id="BUS-101-EDGE-01",
    bus_id="BUS-101",
    cameras=(CameraConfig(camera_id="CAM-FRONT", source="road.mp4"),),
    traffic_safety=DetectorModuleConfig(
        enabled=True,
        model_path="edge-ai/models/pretrained/yolo11n.pt",
        device="auto",
    ),
    road_defect=DetectorModuleConfig(
        enabled=True,
        model_path="edge-ai/models/pretrained/rdd2022-yolov8s.pt",
        conf_threshold=0.25,
        device="auto",
    ),
    infrastructure=DetectorModuleConfig(enabled=False),
    outbox=OutboxConfig(db_path="./edge_storage.db"),
)

pipeline = EdgePipeline(config=config)
stats = pipeline.run()
```

In Python API mode, `FrameRouter` uses `DEFAULT_CAMERA_ROUTES` (`CAM-FRONT -> traffic_safety, road_defect, infrastructure`; `CAM-REAR -> traffic_safety`; `CAM-SIDE -> infrastructure`) unless a custom `FrameRouter` is passed to `EdgePipeline(...)`.

---

## 5. Testing

Run targeted pipeline tests or the full Edge AI test suite (uses mocks; no physical camera or GPU required):

```powershell
$env:PYTHONPATH="edge-ai"
python -m unittest edge-ai/tests/test_main_pipeline.py -v
python -m unittest discover -s edge-ai/tests -v
```

---

## 6. Known Limitations & Model Status

- **Traffic & Safety Event Rules:** `TrafficSafetyDetector` emits tracked `pedestrian`, `car`, `motorcycle`, `bus`, and `truck` detections (`pipeline.latest_detections`), while `DEFAULT_CLASS_RULES` in `event-generator/rules.py` currently emits outbox events only for road-defect, infrastructure, and explicit incident-candidate classes.
- **Road-Damage Recall on Indian Roads:** Evaluated on `200` unseen `RDD2022` India test images (`docs/team/ROAD_DAMAGE_MODEL_COMPARISON.md`), `rdd2022-yolov8s.pt` achieved `32.59%` recall (`42.28%` 3-class `mAP@0.50`) at `conf = 0.25`. Indian Road V2 human annotation review (`Phase 7A`) is in progress prior to V2 retraining.
- **Infrastructure & ALPR Weights:** `InfrastructureDetector` and `VigilantALPR` plate/OCR models require dedicated local weights before production use.
- **No Cloud Sync Worker Yet:** Events are persisted locally in `SQLiteOutbox`; backend HTTP/MQTT sync is handled outside `EdgePipeline`.
