# AI Model Status & Specification

**Role Owner:** AI Model Engineer  
**Target Module:** `edge-ai/`  
**Last Updated:** 2026-11-26
**Current Baseline:** Milestone 6.14 Conditionally Accepted (`198` passing automated tests; no weights or datasets committed)

---

## 1. Module Implementation Status

| Sub-Module | Directory | Target Capabilities | Status | Model / Algorithm |
|---|---|---|---|---|
| **Common Utilities** | `edge-ai/common/` | BBox, Detection dataclasses, coordinate transformations | `IMPLEMENTED` | `BBox`, `Detection` value objects |
| **Road Defect Detection** | `edge-ai/models/road-defects/` | Longitudinal cracks, transverse cracks, alligator cracks, potholes | `PARTIAL` | `RoadDefectDetector` (`dronefreak/rdd2022-yolov8s`, `21.48 MB`, `AGPL-3.0`) — **Needs improvement** on India test split (`mAP@50=33.27%`, `P=74.55%`, `R=35.96%` at `conf=0.25`; see `ROAD_DAMAGE_MODEL_EVALUATION.md`) |
| **Traffic & Safety** | `edge-ai/models/traffic-safety/` | People (`pedestrian`) & vehicle (`car`, `motorcycle`, `bus`, `truck`) detection | `IMPLEMENTED` | `TrafficSafetyDetector` (`yolo11n.pt` verified on real street imagery, CPU & CUDA GPU) |
| **Road Segmentation** | `edge-ai/inference/road_segmenter.py` | Semantic road-area binary mask (`road` via dynamic `id2label`) | `DEPRECATED` | `SegFormerRoadSegmenter` removed from active `EdgePipeline` (files/weights preserved on disk; replaced by `RoadDefectDetector`) |
| **Infrastructure Detection** | `edge-ai/models/infrastructure/` | Damaged signboards, broken/missing dividers | `PARTIAL` | `InfrastructureDetector` (`YOLODetector` subclass, tested with mocks; trained weights & inventory lookup pending) |
| **Vigilant ALPR** | `edge-ai/models/vigilant-alpr/` | Plate detection & OCR on candidate incident trigger only (on-demand) | `PARTIAL` | Trigger buffer (`controller.py`) + Plate/OCR pipeline (`ocr.py`) implemented & mock-tested (trained plate weights & real-plate eval pending) |
| **Tracking Pipeline** | `edge-ai/tracking/` | Intra-stream object tracking, temporary track IDs | `IMPLEMENTED` | ByteTrack (`KalmanBoxTracker` + 2-stage IoU `linear_sum_assignment`) |
| **Event Generator** | `edge-ai/event-generator/` | Rule evaluation, confidence gating, API Contract v1.0.0 formatting | `IMPLEMENTED` | `EventBuilder` + `EventValidator` + `EventRuleEngine` |
| **GPS Ingestion** | `edge-ai/gps/` | NMEA / GPS serial or mock stream ingestion, timestamp sync | `IMPLEMENTED` | `nmea_parser` + `MockFileGPSReader` / `SerialGPSReader` |
| **Edge Storage & Outbox** | `edge-ai/storage/outbox.py` | Durable SQLite event queue, retry policy, ACK tracking | `IMPLEMENTED` | `SQLiteOutbox` (`events_outbox` with WAL & state machine) |
| **Sync Worker** | `edge-ai/storage/sync_worker.py` | Offline-first REST batch upload with retry/backoff & token env fallback | `PARTIAL` | `SyncWorker`, `UrllibBatchTransport` (mock-tested; live backend `/api/v1/events/batch` pending) |
| **Health Monitoring** | `edge-ai/monitoring/health.py` | Thread-safe metrics, cold-start vs. steady-state latency, cached outbox snapshot | `IMPLEMENTED` | `EdgeHealthMonitor` (background reporter never queries SQLite directly) |
| **Stream Manager & Router** | `edge-ai/inference/` | Video capture, frame skipping, UTC metadata, camera-to-module routing | `IMPLEMENTED` | `VideoStreamManager`, `FrameData`, `FrameRouter` (bounded reconnect backoff & FPS pacing) |
| **Inference Engine & YOLO Wrapper** | `edge-ai/inference/` | `BaseDetector` abstraction, `YOLODetector`, and `ONNXDetector` (no weights bundled) | `PARTIAL` | `BaseDetector`, `YOLODetector` (verified), `ONNXDetector` (mock-tested; `onnxruntime` not installed) |
| **Edge Runner** | `edge-ai/main.py` | Video capture loop, frame router, pipeline orchestration | `IMPLEMENTED` | `EdgePipeline` + CLI (`PipelineConfig`, failure isolation, on-demand ALPR, outbox, monitoring) |
| **Benchmark, Deployment & Field Scripts** | `edge-ai/scripts/` | CPU/CUDA benchmarking, pre-flight deployment check, field validation | `IMPLEMENTED` | `benchmark_edge_ai.py`, `verify_deployment.py`, `field_validate.py` (`198` automated tests pass) |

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
