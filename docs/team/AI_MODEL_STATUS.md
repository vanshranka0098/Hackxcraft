# AI Model Status & Specification

**Role Owner:** AI Model Engineer  
**Target Module:** `edge-ai/`  
**Last Updated:** 2026-12-16  
**Current Baseline:** Merged (`origin/jeet` + `testing-ui-update`): Parallel Inference, Waterlogging, Health Monitoring, DroidCam Live Ingestion, Diagnostic Admin HUD & Outbox Batch Sync (`217` Edge AI tests; no weights or datasets committed)

---

## 1. Module Implementation Status

| Sub-Module | Directory | Target Capabilities | Status | Model / Algorithm |
|---|---|---|---|---|
| **Common Utilities** | `edge-ai/common/` | BBox, Detection dataclasses, coordinate transformations, `cv2_compat` | `IMPLEMENTED` | `BBox`, `Detection`, pure-Python PIL/NumPy fallback |
| **Road Defect Detection** | `edge-ai/models/road-defects/` | Longitudinal cracks, transverse cracks, alligator cracks, potholes | `IMPLEMENTED` | `RoadDefectDetector` with ROI crop coordinate mapping, RDD2022 & canonical 4-class mapping |
| **Pothole Live Detection** | `projects/pothole-computer-vision/` + `edge-ai/main.py` | Single-class `pothole` detection and live box overlay | `IMPLEMENTED` | `PotholeDetector` (`best.pt`, single class `0: pothole`, `imgsz=960`) plus `--pothole-model` wiring through `RoadDefectDetector(class_map={0: "pothole"})`; weights are local-only and not tracked |
| **Traffic & Safety** | `edge-ai/models/traffic-safety/` | People (`pedestrian`) & vehicle (`car`, `motorcycle`, `bus`, `truck`) detection | `IMPLEMENTED` | `TrafficSafetyDetector` (`yolo11n.pt` verified on real street imagery, CPU & CUDA GPU) |
| **Road Segmentation** | `edge-ai/inference/road_segmenter.py` | Semantic road-area binary mask (`road` via dynamic `id2label`) | `DEPRECATED` | `SegFormerRoadSegmenter` removed from active `EdgePipeline` (files/weights preserved on disk; replaced by `RoadDefectDetector`) |
| **Infrastructure Detection** | `edge-ai/models/infrastructure/` | Damaged signboards, broken/missing dividers | `IMPLEMENTED` | `InfrastructureDetector` (`damaged_signboard`, `broken_divider`, `damaged_guardrail`, `damaged_sign_pole`) |
| **Footpath Detection & Segmentation** | `edge-ai/models/footpath/` | Footpath polygon segmentation, damaged/obstructed footpath detection, geometric vehicle encroachment check | `IMPLEMENTED` | `FootpathDetector` (`footpath-yolo11s-seg-v0.2.pt` / `.onnx`, `imgsz=960`, IDD-20k-II held-out test verified; `HO-007` pending for API event types) |
| **Vigilant ALPR** | `edge-ai/models/vigilant-alpr/` | Plate detection & OCR on candidate incident trigger only (on-demand) | `IMPLEMENTED` | `FrameRingBuffer` + `IncidentTriggerController` + `VigilantALPRPipeline` (strictly on-demand) |
| **Tracking Pipeline** | `edge-ai/tracking/` | Intra-stream object tracking, temporary track IDs | `IMPLEMENTED` | ByteTrack (`KalmanBoxTracker` + 2-stage IoU Hungarian / greedy fallback) |
| **Event Generator** | `edge-ai/event-generator/` | Rule evaluation, confidence gating, API Contract v1.0.0 formatting | `IMPLEMENTED` | `EventBuilder` + `EventValidator` + `EventRuleEngine` |
| **Waterlogging** | `edge-ai/models/waterlogging/` | Frame-level & YOLO waterlogging detection | `IMPLEMENTED` | `WaterloggingClassifierDetector` (`EfficientNet-B0`) + `WaterloggingDetector` (`YOLOv8n`) |
| **Parallel Inference** | `edge-ai/experiments/parallel-inference/` | Isolated worker threads with bounded queue & CUDA streams | `IMPLEMENTED` | `ParallelEdgeRunner` (`--parallel`), `SequentialEdgeRunner` fallback |
| **GPS Ingestion** | `edge-ai/gps/` | NMEA / GPS serial, simulated route, static, or track file replay | `IMPLEMENTED` | `GPSManager` (`simulated`, `file`, `serial`, `static`, `none`), `MockFileGPSReader`, `SerialGPSReader`, `sample_route.nmea` |
| **Edge Storage & Outbox** | `edge-ai/storage/outbox.py` | Durable SQLite event queue, retry policy, ACK tracking | `IMPLEMENTED` | `SQLiteOutbox` (`events_outbox` with WAL & state machine) |
| **Sync Workers** | `edge-ai/storage/sync_worker.py` | Offline-first REST batch upload, retries, heartbeats | `IMPLEMENTED` | `SyncWorker` (background daemon + `UrllibBatchTransport`) & `OutboxSyncWorker` (`/events/batch` + `/devices/heartbeat`) |
| **Health Monitoring** | `edge-ai/monitoring/health.py` | Thread-safe metrics, cold-start vs. steady-state latency, cached outbox snapshot | `IMPLEMENTED` | `EdgeHealthMonitor` (background reporter never queries SQLite directly) |
| **Stream Manager & DroidCam** | `edge-ai/inference/` | Video capture, USB/DroidCam/Iriun phone camera, RTSP, reconnect backoff, FPS pacing | `IMPLEMENTED` | `VideoStreamManager`, `FrameRouter`, `DroidCamMJPEGCapture`, `normalize_droidcam_source` |
| **Inference Engine & YOLO Wrapper** | `edge-ai/inference/` | `BaseDetector` abstraction, `YOLODetector`, `ONNXDetector`, `HeuristicLiveDetector` | `IMPLEMENTED` | `BaseDetector`, `YOLODetector`, `ONNXDetector` (mock-tested), `HeuristicLiveDetector` |
| **Edge Runner** | `edge-ai/main.py` | Video capture loop, frame router, pipeline orchestration, CLI | `IMPLEMENTED` | `EdgePipeline` + unified CLI (`--video`, `--camera`, `--camera-source`, `--droidcam`, `--parallel`, `--admin`) |
| **Diagnostic Admin HUD** | `edge-ai/admin/` | Standard library HTTP server on port 8088, live MJPEG optical stream, per-model color-coded detection borders, telemetry & manual sync trigger | `IMPLEMENTED` | `EdgeAdminServer`, `admin_server.py`, `templates/index.html` (zero external dependencies; Road Defect red-orange, Traffic & Safety green, Infrastructure blue, Waterlogging purple) |
| **Benchmark, Deployment & Field Scripts** | `edge-ai/scripts/` | CPU/CUDA benchmarking, pre-flight deployment check, field validation | `IMPLEMENTED` | `benchmark_edge_ai.py`, `verify_deployment.py`, `field_validate.py` (`217` automated tests collected) |

---

## 2. Model Specifications & Target Classes

### 2.1 Road Defect Module
- **Pretrained Model**: `dronefreak/rdd2022-yolov8s` (`edge-ai/models/pretrained/rdd2022-yolov8s.pt`, `22,521,194` bytes / `21.48 MB`, `AGPL-3.0` license)
- **Verified Model Classes**:
  - `0: longitudinal_crack` -> mapped to API event `road.surface_damage.detected`
  - `1: transverse_crack` -> mapped to API event `road.surface_damage.detected`
  - `2: alligator_crack` -> mapped to API event `road.surface_damage.detected`
  - `3: pothole` -> mapped to API event `road.pothole.detected`
- **Input Stream**: Front-facing camera feed (optional lower-frame ROI crop).
- **Default Confidence Threshold**: `0.25` in `RoadDefectDetector` (events gated at `0.50` for cracks and `0.70` for potholes in `EventRuleEngine`).
- **Known Limitations**: Does not detect `faded_zebra_crossing` or `waterlogging`; `AGPL-3.0` license applies; real-world accuracy on Indian urban dashcams requires labelled validation data (not yet benchmarked against ground truth).

### 2.2 Traffic & Safety Module
- **Input Stream**: Front and rear camera feeds.
- **Target Event Classes**:
  - `traffic.vehicle_count.summary` (aggregated window counts)
  - `traffic.congestion.possible` (density / slow movement heuristic)
  - `safety.pedestrian_crossing_risk` (observable crossing pattern)
  - `incident.candidate` (rapid deceleration / collision proxy — triggers ALPR)
- **Object Classes**: `car`, `motorcycle`, `bus`, `truck`, `pedestrian`
- **Initial Target Confidence Threshold**: `0.65` (provisional)

### 2.3 Infrastructure Module
- **Input Stream**: Side-facing camera feeds (primary) and front camera (secondary).
- **Target Event Classes**:
  - `infrastructure.signboard.damaged`
  - `infrastructure.divider.damaged`
- **Note**: "Missing" infrastructure requires mapped reference data; visible damage is detected directly.
- **Initial Target Confidence Threshold**: `0.70` (provisional)

### 2.3.1 Footpath Detection & Segmentation Sub-Module (`edge-ai/models/footpath/`)
- **Trained Candidate Model (`v0.2`, Current Winner)**: `footpath-yolo11s-seg-v0.2.pt` (`19.6 MB`, exported `.onnx` `38.9 MB`, `imgsz=960`, local gitignored) fine-tuned via 2-stage freeze/unfreeze (`mosaic=0.3`, `erasing=0.1`, `close_mosaic=15`) on leak-free sequence-disjoint IDD-20k-II (`1,290` train / `290` val / `191` test imgs, `20%` hard negatives).
- **Target Classes**: `0: footpath`, `1: footpath_damaged`, `2: footpath_obstruction` (`v0.2` trained on `footpath`; damage/obstruction datasets pending merge for `v1.0`).
- **Held-Out Test Metrics (IDD-20k-II, 11 unseen sequences, 191 imgs / 228 instances, NVIDIA L4)**:
  - `v0.1` (`imgsz=640`): Box `mAP@50 = 0.471` (`P=0.603`, `R=0.439`), Mask `mAP@50 = 0.504` (`P=0.643`, `R=0.456`).
  - `v0.2` (`imgsz=960`): Box `mAP@50 = 0.530` (`mAP@50:95 = 0.312`, `P=0.745`, `R=0.447`), Mask `mAP@50 = 0.548` (`mAP@50:95 = 0.269`, `P=0.662`, `R=0.507`), `7.8 ms` inference on L4.
- **Pipeline Integration**: `FootpathDetector` + `check_encroachment_on_footpath` implemented & unit-tested; API contract event registration tracked in `HO-007`.

### 2.4 Vigilant ALPR (On-Demand)
- **Trigger Condition**: Activated strictly upon receiving an `incident.candidate` trigger from the safety rule engine. Never runs continuously.
- **Target Event Class**: `vehicle.plate.read`
- **Output Fields**: `plate_text`, `plate_detection_confidence`, `ocr_confidence`, `review_status: "unverified"`
- **Initial Target Confidence Threshold**: Plate detection `0.80`, OCR `0.75`

---

## 3. Edge Performance & Hardware Benchmarks

Validated in Milestone 6.8 via `edge-ai/scripts/benchmark_edge_ai.py` (`640x480` synthetic frames/videos; `torch==2.14.0+cu130`, `ultralytics==8.4.218`, Python `3.14.0`, **NVIDIA GeForce RTX 3050 6GB Laptop GPU** (`6143.5 MB` total VRAM) and `16` logical CPUs):

| Benchmark Scenario | Device | Load / Cold Start | Mean / P95 Latency | Throughput / Memory | Status |
|---|---|---|---|---|---|
| `yolo11n` (warmup=3, n=10) | CPU | `211.714 ms` / `2069.005 ms` | `25.314 ms` / `32.298 ms` | `39.502 FPS` | `VERIFIED` (synthetic) |
| `rdd2022` (warmup=3, n=10) | CPU | `37.923 ms` / `131.308 ms` | `73.042 ms` / `84.151 ms` | `13.691 FPS` | `VERIFIED` (synthetic) |
| `yolo11n` (warmup=5, n=20) | CUDA | `179.208 ms` / `2427.71 ms` | `9.227 ms` / `11.891 ms` | `108.309 FPS` / `71.626 MB` peak alloc | `VERIFIED` (synthetic) |
| `rdd2022` (warmup=5, n=20) | CUDA | `36.024 ms` / `138.237 ms` | `9.237 ms` / `9.579 ms` | `108.175 FPS` / `111.808 MB` peak alloc | `VERIFIED` (synthetic) |
| Multi-camera (`2` `.avi` streams, 15 frames/cam, warmup=5) | CUDA | - | `video_decode_mean=1.089 ms` | `67.178 combined FPS`, `0` drops, `149.047 MB` peak alloc | `VERIFIED` (synthetic) |
| Sustained `yolo11n` (`2.0 s`) | CUDA | - | `latency_drift=0.468 ms` | `120.434 FPS` (`241` frames), `0.0 MB` CPU growth | `VERIFIED` (synthetic) |
| Downstream (`Tracker -> Rules/Builder -> Outbox`, 30 frames) | CPU | - | `tracker=0.201 ms`, `rules=0.0309 ms`, `outbox=0.0154 ms` | `3789.984 FPS` | `VERIFIED` (synthetic) |

- **Automated Test Suite:** `Ran 198 tests in 5.205s` (`OK`, `0` failures, `0` errors, `0` skipped) via `$env:PYTHONPATH="edge-ai"; python -m unittest discover -s edge-ai/tests -v`.
- **Field Validation Smoke (`field_validate.py` on synthetic `smoke_611.avi`, `320x240`, `10` frames, CUDA):** `final_status="COMPLETED"`, `functional_execution.passed=True`, `detection_quality.status="UNVERIFIED"`, `event_quality.status="UNVERIFIED"`.
- **Note:** Real-world CCTV/dashcam detection accuracy (`precision`/`recall`/`mAP`) and physical camera/hardware execution are **not yet verified**.

---

## 4. Dependencies & Runtime Environment

- **Python Version:** Tested on Python `3.14.0` (Windows 11); `3.11+` / Linux targeted (untested in this environment).
- **Core Dependencies (`edge-ai/requirements.txt`):** `torch==2.14.0+cu130`, `torchvision==0.29.0+cu130`, `ultralytics==8.4.218`, `opencv-python`, `numpy`, `scipy`, `pydantic`.
- **Optional Dependencies (`edge-ai/requirements-optional.txt`):** `psutil` (`7.2.2` installed), `onnxruntime` (not installed), `pyserial` (not installed), `easyocr`.
- **Local Storage:** Built-in `sqlite3` (`WAL` mode).

---

## 5. Active Blockers & Next Actions

1. **Real-Footage & Hardware Validation:** Run `edge-ai/scripts/field_validate.py` on real recorded bus/CCTV clips and test live camera/RTSP/serial GPS feeds on target Linux/Jetson edge hardware.
2. **Backend Batch Sync (`HO-003`):** Coordinate with Backend role to implement `POST /api/v1/events/batch` in `backend/` and run an end-to-end `SyncWorker` acknowledgment test.
3. **Model & Runtime Follow-ups:** Complete `Phase 7A` Indian road-damage retraining, acquire trained weights for `InfrastructureDetector` and `VigilantALPR`, and verify `ONNXDetector` in an environment with `onnxruntime` installed.
4. **Model Weight Audit & Branch Merges (`PARTIAL`, 2026-12-16):** Teammates pushed weights to their own branches. Three branches were merged into `main` with no conflicts:
   - `Missing-Signboard-Model` (`f6f12a7`): auto class mapping for `normal_signboard` / `damaged_signboard` and weights `models/signboard_yolov8n_v2.pt` (6.5 MB). `--infra-model models/signboard_yolov8n_v2.pt` now selects `InfrastructureSignboardDetector`.
   - `vansh-zebra-crossing-model` (`633abcd`): canonical Exp4 checkpoint at `annotation-studio/models/zebra_crossing/best.pt` and updated script paths.
   - `ai/footpath-detection-v1` (`b7ce3fb`): weights `edge-ai/models/pretrained/footpath-yolo11s-seg-v1.0.pt` (20.5 MB); the detector code (`FootpathDetector`) was already on `main`.
   - **4-Model Live Pipeline Integration (`ACTIVE`, 2026-12-16):** Wired `zebra_crossing` (`--zebra-model annotation-studio/models/zebra_crossing/best.pt`) and `footpath` (`--footpath-model edge-ai/models/pretrained/footpath-yolo11s-seg-v1.0.pt`) into `edge-ai/main.py`, `edge-ai/admin/admin_server.py`, `edge-ai/event-generator/rules.py`, and `scripts/dev.js` alongside `road_defect` (`--pothole-model projects/pothole-computer-vision/best.pt`) and `infrastructure` (`--infra-model models/signboard_yolov8n_v2.pt`). Verified all 4 models running concurrently on CUDA (`detector_errors=0`, `63` targeted unit tests passing).
   - **Still optional / external weights:** Traffic & Safety `yolo11n.pt`, Road Defect full `rdd2022-yolov8s.pt`, and Waterlogging `waterlogging-cls-best.pt` (none on any remote branch; can be passed via `--traffic-model`, `--road-model`, `--waterlogging-model` when available).
   - Note: the merged branches contain `.pt` binaries even though repository rules exclude weights from git. They were kept in `main` as pushed by teammates; remaining weights still need an external sharing link.
