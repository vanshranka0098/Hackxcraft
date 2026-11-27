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

- **Tested environment:** Windows 11, Python `3.14.0`, `torch 2.14.0+cu130`, `opencv-python 5.1.0`, `ultralytics 8.4.218`, NVIDIA GeForce RTX 3050 6GB Laptop GPU (`CUDAExecutionProvider` / `onnxruntime` not installed).
- **Theoretically supported:** Linux (Ubuntu/Debian) and Python `3.11+` (untested in this environment).
- **Install core dependencies:**
  ```powershell
  pip install -r edge-ai/requirements.txt
  ```
  For CPU-only hosts, install CPU PyTorch first (`pip install torch torchvision --index-url https://download.pytorch.org/whl/cpu`) before `requirements.txt`.
- **Optional dependencies** (`psutil`, `onnxruntime`, `pyserial`, `easyocr`) are listed in `edge-ai/requirements-optional.txt` and are not required for standard PyTorch `.pt` inference.

### Deployment Verification & Config Templates

- Example deployment config templates are provided in `edge-ai/configs/`:
  - `cpu.example.json`, `cuda.example.json`, `recorded_video.example.json`, `live_rtsp.example.json`
- Verify installation, model file readability, CUDA availability, and SQLite outbox initialization before launch:
  ```powershell
  python edge-ai/scripts/verify_deployment.py --device auto --traffic-model edge-ai/models/pretrained/yolo11n.pt --road-model edge-ai/models/pretrained/rdd2022-yolov8s.pt --config edge-ai/configs/cuda.example.json
  ```

> **Note:** Pretrained `.pt` / `.onnx` model weights under `edge-ai/models/pretrained/` are gitignored and must be placed locally before running real inference. Automatic model downloading is disabled.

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
| `--waterlogging-model` | `None` | Path to waterlogging classifier or detector weights (`.pt` or `.onnx`). |
| `--waterlogging-backend` | `auto` | Waterlogging backend (`auto`, `yolo`, `onnx`, `classifier`). |
| `--waterlogging-threshold` | `None` | Optional waterlogging confidence threshold override in `[0.0, 1.0]`. |
| `--parallel` | `False` | Enable independent parallel multi-model worker execution (`ParallelEdgeRunner`). |
| `--backend` | `auto` | Detector backend (`auto`, `yolo`, `onnx`). `auto` selects `onnx` for `.onnx` files, else `yolo`. |
| `--device` | `auto` | Execution device (`auto`, `cpu`, `cuda`, `cuda:0`). |
| `--conf-threshold` | `None` | Optional confidence override in `[0.0, 1.0]` applied to enabled CLI detectors and CLI `EventRuleEngine` rules. |
| `--gps-file` | `None` | Optional mock NMEA GPS log file. |
| `--outbox-db` | `./edge_storage.db` | SQLite outbox database path. |
| `--sync-enabled` | `False` | Enable background REST batch `SyncWorker` (disabled by default). |
| `--sync-url` | `http://localhost:8000/api/v1/events/batch` | Backend batch ingestion endpoint URL. |
| `--sync-token` | `None` | Optional Bearer token (falls back to `MARGDARSHAK_SYNC_TOKEN` env var). |
| `--sync-interval` | `5.0` | Sync worker polling interval in seconds (`> 0`). |
| `--sync-batch-size` | `50` | Maximum events per REST batch upload (`>= 1`). |
| `--max-cycles` | `None` | Stop after N polling cycles (`>= 1`, `None` runs until streams end). |
| `--device-id` / `--bus-id` | `BUS-001-EDGE-01` / `BUS-001` | Edge device and vehicle identifiers. |
| `--log-level` | `INFO` | Python logging level (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`). |

### Offline-First Sync & Retry Behavior

- **Disabled by default:** Local detection, tracking, rule evaluation, and `SQLiteOutbox` persistence run without network access when `--sync-enabled` is omitted (`SyncConfig(enabled=False)`).
- **Token security:** Set `MARGDARSHAK_SYNC_TOKEN` in the environment instead of passing `--sync-token` on the command line to avoid exposing credentials in process listings. `SyncConfig.auth_token` is excluded from `repr()` and never logged.
- **Timeout & retry policy:** `SyncConfig.request_timeout_seconds` (default `15.0` s) is passed to `urllib.request.urlopen()` as the socket connect/read timeout. Network errors, timeouts, and HTTP `408`/`429`/`5xx` responses trigger exponential backoff (`min(max_backoff_seconds, base_backoff_seconds * 2**retry_count)`), governed by `OutboxConfig.max_retries` (authoritative retry limit) before moving to `dead_letter`. Non-retryable `4xx` rejections move directly to `dead_letter`.
- **Crash recovery:** On startup, `SQLiteOutbox.recover_in_flight()` resets interrupted `in_flight` rows back to `retry` for idempotent re-upload.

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

## 5. Testing & Real-Footage Validation

Run targeted pipeline tests or the full Edge AI test suite (uses mocks and temporary OpenCV-encoded synthetic video files; no physical camera, GPU, or real CCTV footage required):

```powershell
$env:PYTHONPATH="edge-ai"
python -m unittest edge-ai/tests/test_main_pipeline.py -v
python -m unittest discover -s edge-ai/tests -v
```

> **Note:** Automated tests validate container decoding, resolution/FPS metadata, reconnection, and pipeline persistence using synthetic OpenCV-generated videos. They do not measure real-world detection accuracy.

### Testing User-Supplied CCTV / Dashcam Footage

To evaluate real recorded footage locally with the pretrained weights in `edge-ai/models/pretrained/`:

```powershell
# GPU (CUDA)
python edge-ai/main.py --video path/to/cctv_sample.mp4 --traffic-model edge-ai/models/pretrained/yolo11n.pt --road-model edge-ai/models/pretrained/rdd2022-yolov8s.pt --device cuda --conf-threshold 0.25

# CPU fallback
python edge-ai/main.py --video path/to/cctv_sample.mp4 --traffic-model edge-ai/models/pretrained/yolo11n.pt --road-model edge-ai/models/pretrained/rdd2022-yolov8s.pt --device cpu --conf-threshold 0.25
```

### Performance Benchmarking (CPU & CUDA)

Reproduce single-model, multi-camera synthetic video, and sustained benchmarks using [benchmark_edge_ai.py](file:///C:/Users/jeetv/.gemini/antigravity/worktrees/MargDarshak/feature_jeet/edge-ai/scripts/benchmark_edge_ai.py):

```powershell
# CPU + CUDA benchmark with multi-camera & sustained stability check
python edge-ai/scripts/benchmark_edge_ai.py --models yolo11n rdd2022 --devices cpu cuda --warmup 5 --iterations 30 --multi-camera --sustained-seconds 5 --output-json edge-ai/benchmark_report.json
```

- **Latency vs. FPS:** `mean_latency_ms` / `p95_latency_ms` measure per-frame `predict()` duration (with `torch.cuda.synchronize()` on CUDA); `fps` measures sustained throughput over the measured window.
- **Limitations:** Multi-camera runs execute sequentially per `EdgePipeline.step()` cycle on synthetic OpenCV videos; results do not represent parallel GPU execution or real-world CCTV accuracy.

---

## 6. Deployment & Troubleshooting Checklist

- **Model Placement:** Place local weights under `edge-ai/models/pretrained/` (`yolo11n.pt`, `rdd2022-yolov8s.pt`). Automatic network weight downloading is disabled.
- **CPU vs. CUDA Deployment:** Use `--device auto` (selects CUDA if `torch.cuda.is_available()`, otherwise falls back to CPU), or force `--device cpu` / `--device cuda`.
- **Camera & RTSP Configuration:** Local files (`--video clip.mp4`) stop cleanly at EOF without reconnecting. Live indices (`--camera 0`) or RTSP URLs (`rtsp://...`) support bounded exponential-backoff reconnection via `CameraConfig(reconnect=True)`.
- **Startup Diagnostics:** `EdgePipeline.start()` logs Python/OS/OpenCV/PyTorch versions, CUDA availability and GPU model, model paths/existence, camera sources, outbox DB path, and `sync_enabled` status (never logging `auth_token`).
- **Graceful Shutdown:** Press `Ctrl+C` (`KeyboardInterrupt`) or call `pipeline.stop()` (idempotent; safe to call multiple times). `EdgePipeline.stop()` stops `SyncWorker` first, releases camera streams, unloads detectors, closes GPS, and closes `SQLiteOutbox` while preserving all pending events.
- **Troubleshooting:**
  - *Missing model file*: Verify `--traffic-model` / `--road-model` path exists on disk.
  - *CUDA unavailable*: `resolve_torch_device("cuda")` logs a warning and falls back to `cpu`.
  - *Camera failed to open*: Check device index / RTSP URL and permissions; `EdgePipeline` isolates failing cameras when multiple cameras are configured.
  - *Optional `onnxruntime` missing*: PyTorch `.pt` inference works without `onnxruntime`; install `onnxruntime` only if explicitly using `--backend onnx`.

---

## 7. Field Validation & Acceptance Readiness

### Recorded-Video Validation

1. **Pre-flight check:** Run `python edge-ai/scripts/verify_deployment.py --device auto --traffic-model edge-ai/models/pretrained/yolo11n.pt --road-model edge-ai/models/pretrained/rdd2022-yolov8s.pt`.
2. **Run validation on recorded CCTV/dashcam footage** (preserves the original video):
   ```powershell
   python edge-ai/scripts/field_validate.py `
     --video path/to/cctv_dashcam.mp4 `
     --camera-id CAM-FRONT `
     --traffic-model edge-ai/models/pretrained/yolo11n.pt `
     --road-model edge-ai/models/pretrained/rdd2022-yolov8s.pt `
     --device cuda `
     --conf-threshold 0.25 `
     --output-json ./field_validation_report.json
   ```
3. **Interpreting the report:**
   - `measured_results`: actual decoded resolution, FPS, frame counts, per-detector cold-start vs. steady-state latencies (`steady_state_sufficient` marks when `< 5` post-warmup samples exist), class detection counts, generated/enqueued events, outbox state, and `final_status`. Normal recorded-video EOF reports `final_status: "COMPLETED"` rather than `"UNHEALTHY"`.
   - `unmeasured_metrics`: explicitly lists precision/recall/mAP and physical dimensions (cannot be measured without ground-truth labels and camera calibration).
   - `acceptance_evaluation`: separates `functional_execution` (startup, decoding, error limits, outbox, shutdown) from `detection_quality` and `event_quality` (both remain `UNVERIFIED` until labelled ground truth or manual review is provided).

### Live Camera & RTSP Readiness

- Configure `--camera 0` (USB/CSI) or `--rtsp rtsp://user:pass@host:554/stream` with `--reconnect`.
- Inspect `EDGE AI HEALTH` summaries (`--health-interval 10`) and `warnings_and_errors` in the output logs; press `Ctrl+C` for safe shutdown.
- **Hardware/network prerequisites for live validation:** physical camera or RTSP stream reachability, known stream resolution/codec, and target bus compute thermal/power profile (live hardware has not been tested in this repository).

---

## 8. Known Limitations & Model Status

- **Traffic Behavioral Heuristics:** `TrafficSafetyDetector` (`pedestrian`, `car`, `motorcycle`, `bus`, `truck`) feeds temporal rules for `traffic.vehicle_count.summary`, `traffic.congestion.possible` (uncalibrated frame occupancy), `incident.candidate` (multi-frame high-IoU overlap), and `safety.pedestrian_crossing_risk` (emits only when per-camera `crossing_zones` are configured).
- **Uncalibrated Road-Defect Severity:** `assess_road_defect_severity()` uses normalized 2D bounding-box area and confidence (`calibrated_dimensions=False`) rather than physical dimensions.
- **Road-Damage Recall on Indian Roads:** Evaluated on `200` unseen `RDD2022` India test images (`docs/team/ROAD_DAMAGE_MODEL_COMPARISON.md`), `rdd2022-yolov8s.pt` achieved `32.59%` recall (`42.28%` 3-class `mAP@0.50`) at `conf = 0.25`. Indian Road V2 human annotation review (`Phase 7A`) is in progress prior to V2 retraining.
- **Infrastructure & ALPR Weights:** `InfrastructureDetector` and `VigilantALPR` plate/OCR models require dedicated local weights before production use.
- **Backend Batch Endpoint Dependency:** `SyncWorker` targets a configurable `POST /api/v1/events/batch` endpoint; the backend route is not yet implemented in `backend/`, so sync is verified against mocked HTTP transports.
- **Pending Real-World Validation:** Real-world dashcam video validation and Indian-road human/vehicle (`yolo11n`) accuracy validation remain **pending**; automated tests and offline benchmarks do not constitute complete production or field validation.

---

## 9. Multi-Model Parallel Inference & RTX 3050 Benchmarks

### Consolidated Models & Checkpoint Paths

Model `.pt` binaries are excluded from Git and must be placed locally under `edge-ai/experiments/team-model-consolidation/models/` (or `edge-ai/models/pretrained/`):

| Model | Class Scope | Local Checkpoint Path | Default Config |
|---|---|---|---|
| **Waterlogging** (`WaterloggingClassifierDetector`) | `waterlogging` (frame-level) | `edge-ai/experiments/team-model-consolidation/models/waterlogging/waterlogging-cls-best.pt` | FP32, `imgsz=224`, `conf=0.40` |
| **Road Damage** (`RoadDefectDetector`) | `pothole`, cracks (`RDD2022` YOLOv8s P2-E) | `edge-ai/experiments/team-model-consolidation/models/road-damage/rdd2022-yolov8s-p2-E.pt` | FP32, `imgsz=640`, `conf=0.25` |
| **Human & Vehicle** (`TrafficSafetyDetector`) | `pedestrian`, `car`, `motorcycle`, `bus`, `truck` (`YOLO11n`) | `edge-ai/experiments/team-model-consolidation/models/traffic-safety/yolo11n.pt` | FP32, `imgsz=640`, `conf=0.25` |

### Sequential vs. Parallel Mode

- **Sequential Mode (default, `parallel_inference=False`):** Runs enabled detectors one after another on each frame inside `EdgePipeline._process_frame()`.
- **Parallel Mode (opt-in, `--parallel` / `parallel_inference=True`):** `ParallelEdgeRunner` dispatches each `FrameData` concurrently to isolated `IndependentModelWorker` threads (bounded queue `maxsize=8`, `drop_oldest` backpressure, dedicated `torch.cuda.Stream` per worker, exception isolation), then merges `CombinedFrameOutput.all_detections` into `MultiCameraTracker` → `EventRuleEngine` → `SQLiteOutbox`. Automatically falls back to sequential mode if parallel initialization fails.

```powershell
# Run EdgePipeline with all 3 FP32 models in parallel mode
$env:PYTHONPATH="edge-ai"
python edge-ai/main.py `
  --video path/to/road_clip.mp4 `
  --traffic-model edge-ai/experiments/team-model-consolidation/models/traffic-safety/yolo11n.pt `
  --road-model edge-ai/experiments/team-model-consolidation/models/road-damage/rdd2022-yolov8s-p2-E.pt `
  --waterlogging-model edge-ai/experiments/team-model-consolidation/models/waterlogging/waterlogging-cls-best.pt `
  --waterlogging-threshold 0.40 `
  --device cuda:0 `
  --parallel
```

### Running Tests & Integrated Benchmark

```powershell
# Run full Edge AI unit + integration test suite (from edge-ai/)
Push-Location edge-ai
python -m unittest discover -s tests -p "test_*.py"
Pop-Location

# Run 3x repeated integrated EdgePipeline benchmark (requires CUDA + local checkpoints)
Push-Location edge-ai
python experiments/parallel-inference/benchmark_integrated_pipeline.py
Pop-Location
```

### RTX 3050 6GB Integrated `EdgePipeline` Benchmark Results (FP32)

Evaluated across `3` repetitions (`10` warmup + `50` timed `640x480` frames per run, strict `torch.cuda.synchronize()`):

| Mode | Mean Latency | Mean Throughput | Speedup |
|---|---|---|---|
| Sequential FP32 (`parallel_inference=False`) | `30.18 ms` (std `1.51 ms`) | **33.22 FPS** | `1.00×` |
| Parallel FP32 (`parallel_inference=True`) | `24.08 ms` (std `0.42 ms`) | **41.53 FPS** | **1.25×** |

Detailed reports in `docs/team/`:
- [Parallel Inference Architecture](../docs/team/PARALLEL_INFERENCE_ARCHITECTURE.md)
- [Production Parallel Inference Integration](../docs/team/PRODUCTION_PARALLEL_INFERENCE_INTEGRATION.md)
- [End-to-End Pipeline Benchmark](../docs/team/END_TO_END_PIPELINE_BENCHMARK.md)
- [Final Integration Validation](../docs/team/FINAL_INTEGRATION_VALIDATION.md)
