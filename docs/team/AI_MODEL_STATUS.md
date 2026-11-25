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
| **Road Defect Detection** | `edge-ai/models/road-defects/` | Potholes, surface cracks, faded zebra crossings, waterlogging | `NOT_STARTED` | Compact YOLO (planned) |
| **Traffic & Safety** | `edge-ai/models/traffic-safety/` | Vehicle detection (car, bus, truck, bike), pedestrian detection, crossing risk | `PARTIAL` | `TrafficSafetyDetector` (`YOLODetector` subclass, tested with mocks; weights/counting pending) |
| **Infrastructure Detection** | `edge-ai/models/infrastructure/` | Damaged signboards, broken/missing dividers | `NOT_STARTED` | Compact YOLO (planned) |
| **Vigilant ALPR** | `edge-ai/models/vigilant-alpr/` | Plate detection & OCR on candidate incident trigger only (on-demand) | `NOT_STARTED` | Detector + OCR engine (planned) |
| **Tracking Pipeline** | `edge-ai/tracking/` | Intra-stream object tracking, temporary track IDs | `IMPLEMENTED` | ByteTrack (`KalmanBoxTracker` + 2-stage IoU `linear_sum_assignment`) |
| **Event Generator** | `edge-ai/event-generator/` | Rule evaluation, confidence gating, API Contract v1.0.0 formatting | `IMPLEMENTED` | `EventBuilder` + `EventValidator` + `EventRuleEngine` |
| **GPS Ingestion** | `edge-ai/gps/` | NMEA / GPS serial or mock stream ingestion, timestamp sync | `IMPLEMENTED` | `nmea_parser` + `MockFileGPSReader` / `SerialGPSReader` |
| **Edge Storage & Outbox** | `edge-ai/storage/` | Durable SQLite event queue, retry policy, ACK tracking | `IMPLEMENTED` | `SQLiteOutbox` (`events_outbox` with WAL & state machine) |
| **Stream Manager & Router** | `edge-ai/inference/` | Video capture, frame skipping, UTC metadata, camera-to-module routing | `IMPLEMENTED` | `VideoStreamManager`, `FrameData`, `FrameRouter` |
| **Inference Engine & YOLO Wrapper** | `edge-ai/inference/` | `BaseDetector` abstraction & `YOLODetector` adapter (no weights bundled) | `IMPLEMENTED` | `BaseDetector`, `YOLODetector`, `DetectorConfig` |
| **Edge Runner** | `edge-ai/main.py` | Video capture loop, frame router, pipeline orchestration | `STUB` | OpenCV / GStreamer stub |

---

## 2. Model Specifications & Target Classes

### 2.1 Road Defect Module
- **Input Stream**: Front-facing camera feed.
- **ROI / Crop**: Calibrated lower-half / road-plane crop to eliminate irrelevant sky and horizon.
- **Target Event Classes**:
  - `road.pothole.detected`
  - `road.surface_damage.detected`
  - `road.zebra_crossing.faded`
  - `road.waterlogging.detected`
- **Initial Target Confidence Threshold**: `0.70` (provisional)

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

| Metric | Target (Jetson / Mini-PC) | Current Measured | Status |
|---|---|---|---|
| Pipeline FPS (Total) | $\ge$ 15-20 FPS | Not tested | `UNVERIFIED` |
| Road Defect Latency | $\le$ 50 ms | Not tested | `UNVERIFIED` |
| Traffic & Safety Latency | $\le$ 60 ms | Not tested | `UNVERIFIED` |
| RAM Footprint | $\le$ 4.0 GB | Not tested | `UNVERIFIED` |
| GPU/NPU Utilization | $\le$ 80% | Not tested | `UNVERIFIED` |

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
