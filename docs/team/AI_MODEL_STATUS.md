# AI Model Status & Specification

**Role Owner:** AI Model Engineer  
**Target Module:** `edge-ai/`  
**Last Updated:** 2026-11-25  
**Current Baseline:** Architecture & Skeleton Initialized (No models, weights, or datasets committed)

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
| **Edge Storage & Outbox** | `edge-ai/storage/` | Durable SQLite event queue, retry policy, ACK tracking | `IMPLEMENTED` | `SQLiteOutbox` (`events_outbox` with WAL & state machine) |
| **Stream Manager & Router** | `edge-ai/inference/` | Video capture, frame skipping, UTC metadata, camera-to-module routing | `IMPLEMENTED` | `VideoStreamManager`, `FrameData`, `FrameRouter` |
| **Inference Engine & YOLO Wrapper** | `edge-ai/inference/` | `BaseDetector` abstraction, `YOLODetector`, and `ONNXDetector` (no weights bundled) | `IMPLEMENTED` | `BaseDetector`, `YOLODetector`, `ONNXDetector` (`CPU`/`CUDA`/`TensorRT` providers) |
| **Edge Runner** | `edge-ai/main.py` | Video capture loop, frame router, pipeline orchestration | `IMPLEMENTED` | `EdgePipeline` + CLI (`PipelineConfig`, failure isolation, on-demand ALPR, SQLite outbox) |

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

Measured on **NVIDIA GeForce RTX 3050 6GB Laptop GPU** (`torch==2.14.0+cu130`, `torchvision==0.29.0+cu130`, `ultralytics==8.4.218`, Python 3.14.0):

| Metric | Target (Jetson / Mini-PC) | Current Measured (GPU `cuda:0`) | Status |
|---|---|---|---|
| Active Pipeline FPS (`yolo11n` + `rdd2022-yolov8s`) | $\ge$ 15-20 FPS | **29.09 FPS** (34.4 ms combined avg across 6 real images) | `VERIFIED` |
| Road Defect Latency (`rdd2022-yolov8s`, `21.48 MB`) | $\le$ 50 ms | **18.4 ms** avg (**14.0 ms** med) | `VERIFIED` |
| Traffic & Safety Latency (`yolo11n.pt`) | $\le$ 60 ms | **15.9 ms** avg (**15.3 ms** med) | `VERIFIED` |
| GPU VRAM Footprint (`yolo11n` + `rdd2022-yolov8s`) | - | **120.6 MB** peak allocated / **158.0 MB** peak reserved | `VERIFIED` |
| Previous SegFormer + YOLO11n Baseline (archived) | $\ge$ 15-20 FPS | `25.47 - 30.13 FPS` (`frame_interval=1`), `207.2 MB` peak VRAM | `ARCHIVED` |

---

## 4. Dependencies & Runtime Environment

- **Python Version**: 3.11+
- **Inference Runtime**: ONNX Runtime (CPU / CUDA / TensorRT execution providers)
- **Computer Vision**: OpenCV (`cv2`)
- **Tracking**: ByteTrack
- **Local Storage**: Built-in SQLite3
- **Network Client**: Paho-MQTT / Requests for sync worker

---

## 5. Active Blockers & Next Actions

1. **Test Dataset Selection**: Curate permitted sample video clips representing Indian urban road conditions (potholes, traffic, signboards).
2. **Model Selection**: Evaluate compact YOLO variants (YOLOv8n / YOLOv11n) for ONNX export.
3. **Contract Alignment**: Coordinate with Backend role via Handoff `HO-001` on sample event JSON payloads.
