# Integration Handoff Registry

This document records all formal cross-role technical requests, interface agreements, and data contract modifications between the three engineering roles:
- **AI Model Engineer** (`edge-ai/`)
- **Dashboard Engineer** (`frontend/`)
- **AGI / Backend & Integration Engineer** (`backend/`, `shared/`, `tests/`)

---

## Handoff Template

When creating a new handoff, copy this template to the top of the Active Handoffs table:

```markdown
### [HO-XXX] <Brief Title>
- **Handoff ID**: HO-XXX
- **From Role**: <AI Model Engineer | Dashboard Engineer | AGI / Backend & Integration Engineer>
- **To Role**: <AI Model Engineer | Dashboard Engineer | AGI / Backend & Integration Engineer>
- **Date**: YYYY-MM-DD
- **Task Description**: <Detailed description of requested feature or interface change>
- **Current Implementation**: <What exists right now>
- **Required Implementation**: <What needs to be implemented by the recipient role>
- **API/Event Contract Requirements**: <Affected schema fields, endpoints, or event types>
- **Dependencies**: <Related issues, blockers, or prerequisite handoffs>
- **Acceptance Criteria**:
  - [ ] Criterion 1
  - [ ] Criterion 2
- **Status**: PENDING | IN_PROGRESS | BLOCKED | COMPLETED | CANCELLED
```

---

## Active & Historical Handoffs

### [HO-007] Footpath Detection & Encroachment Event Types (API Contract Extension)
- **Handoff ID**: HO-007
- **From Role**: AI Model Engineer
- **To Role**: AGI / Backend & Integration Engineer
- **Date**: 2026-12-14
- **Task Description**: Register new footpath event types under the `infrastructure` module in `docs/API_CONTRACT.md` and `shared/schemas/` so `FootpathDetector` (`edge-ai/models/footpath/detector.py`) and geometric footpath encroachment checks can emit contract-compliant events.
- **Current Implementation**:
  - `edge-ai/models/footpath/detector.py` (`FootpathDetector` + `check_encroachment_on_footpath`) implemented and unit-tested (`6/6` tests passing).
  - Fine-tuned `footpath-yolo11s-seg-v0.1` on IDD-20k-II (`19.54 MB`, held-out test `Mask mAP@50=0.504`, `Box mAP@50=0.471`).
  - `docs/API_CONTRACT.md` v1.0.0 currently has no footpath-specific `event_type`.
- **Required Implementation**:
  - Approve and add `infrastructure.footpath.damaged` and `infrastructure.footpath.encroached` to `docs/API_CONTRACT.md` Section 4 and `shared/schemas/` / backend Pydantic validators.
  - Confirm whether optional `attributes.mask_area_ratio` and `attributes.polygon` (normalized vertices) are permitted inside event `attributes`.
- **API/Event Contract Requirements**: Backward-compatible minor addition (v1.1.0) under module `infrastructure`.
- **Dependencies**: None.
- **Acceptance Criteria**:
  - [ ] `infrastructure.footpath.damaged` and `infrastructure.footpath.encroached` added to event type registry and backend schema validator.
  - [ ] Sample fixture added in `shared/examples/`.
  - [ ] `edge-ai/event-generator/validator.py` and `rules.py` updated after approval.
- **Status**: PENDING

---

### [HO-006] Edge AI Zero-Dependency Diagnostic Admin HUD & Live Optical Stream
- **Handoff ID**: HO-006
- **From Role**: Orchestra / Tech Lead & System Architect
- **To Role**: AI Model Engineer & Full Stack Fleet Integrator
- **Date**: 2026-11-26
- **Task Description**: Provide a lightweight, zero-dependency onboard diagnostic HTTP dashboard running inside the edge node process on port 8088 to monitor live optical feeds, detection overlays, GPS fixes, outbox queue depth, sync success rates, and on-demand sync triggering.
- **Current Implementation**:
  - `edge-ai/admin/admin_server.py`: Standard library `http.server.ThreadingHTTPServer` daemon running in background thread with minimal CPU overhead.
  - `edge-ai/admin/templates/index.html`: Responsive dark-mode Diagnostic HUD using pure HTML5, CSS3, and Vanilla JS with zero npm/Node dependencies.
  - Endpoints provided:
    - `GET /`: Serves onboard diagnostic HUD.
    - `GET /api/stream`: Multipart MJPEG live optical video stream with bounding boxes & HUD overlay.
    - `GET /api/snapshot.jpg`: Single JPEG snapshot frame.
    - `GET /api/status`: Real-time JSON telemetry (FPS, camera ID, detections count, outbox depth, syncs, GPS fix).
    - `POST /api/trigger-sync`: Triggers immediate background sync of queued SQLite outbox events to Central Backend.
    - `POST /api/camera/connect`: Dynamically switches the active camera feed (DroidCam Wi-Fi/IP, USB ADB, local webcam, or synthetic) at runtime without restarting the service.
  - `edge-ai/main.py`: Fully integrated via `--admin` (default: true), `--admin-port 8088`, `--admin-host 0.0.0.0`, and `switch_camera_source`.
  - `scripts/dev.js` & `start.bat`: Single-command full-stack launcher automatically launching Central Backend, Next.js Dashboard, and Edge AI Admin HUD in parallel.
- **API/Event Contract Requirements**: Strictly adheres to edge telemetry formats and API Contract v1.0.0.
- **Dependencies**: `edge-ai/common/cv2_compat.py` (`imencode` memory buffer fallback).
- **Acceptance Criteria**:
  - [x] Background HTTP daemon starts on port 8088 without blocking main detection loop.
  - [x] Live MJPEG video stream delivers annotated frames smoothly.
  - [x] Real-time JSON status updates dynamically on the frontend.
  - [x] Manual sync button triggers backend sync worker immediately.
  - [x] Dynamic in-browser mobile camera connection via POST `/api/camera/connect` switches video source cleanly.
  - [x] `start.bat` and `npm run dev` launch all three components in parallel.
- **Status**: COMPLETED

---

### [HO-005] Edge AI Live Camera, DroidCam Smartphone Input, Multi-Mode GPS & Outbox Batch Sync
- **Handoff ID**: HO-005
- **From Role**: AI Model Engineer & AGI / Integration Engineer
- **To Role**: Orchestra / Tech Lead & System Architect
- **Date**: 2026-11-26
- **Task Description**: Complete the live video ingestion, smartphone camera input via DroidCam (USB ADB forward & HTTP MJPEG), multi-mode GPS (`simulated`, `file`, `serial`, `static`), on-demand Vigilant ALPR, and durable outbox batch synchronization to Central Backend `POST /api/v1/events/batch` and `POST /api/v1/devices/heartbeat`.
- **Current Implementation**:
  - `edge-ai/main.py`: Fully functional CLI runner with `--droidcam`, `--list-cameras`, `--gps-mode`, `--display`, and failure isolation.
  - `edge-ai/inference/droidcam.py` & `edge-ai/common/cv2_compat.py`: Native DroidCam MJPEG stream client with automatic USB ADB port forwarding.
  - `edge-ai/gps/reader.py` & `sample_route.nmea`: `GPSManager` supporting simulated urban transit corridor, NMEA track file replay, and live serial receivers.
  - `edge-ai/storage/sync_worker.py`: `OutboxSyncWorker` with batch sync (`POST /api/v1/events/batch`) and live device heartbeat telemetry (`POST /api/v1/devices/heartbeat`).
  - `tests/integration/test_e2e_pipeline.py`: Added `test_04_full_edge_pipeline_live_camera_gps_to_backend_batch_sync` verifying complete live camera/GPS/sync loop into Backend and Dashboard.
- **API/Event Contract Requirements**: Strictly adheres to API Contract v1.0.0 and backend batch schema.
- **Dependencies**: Backend batch ingestion (`POST /api/v1/events/batch`) and heartbeat (`POST /api/v1/devices/heartbeat`).
- **Acceptance Criteria**:
  - [x] Live smartphone camera stream from DroidCam ingests smoothly into `EdgePipeline`.
  - [x] GPS fix attaches valid coordinates or serializes as `null` when unavailable.
  - [x] Events enqueue in `SQLiteOutbox` and batch sync to Backend API.
  - [x] All 88 unit tests, 4 e2e tests, and 13 backend tests pass cleanly.
- **Status**: COMPLETED

---

### [HO-004] Frontend Unification, Real Leaflet GIS Map Embedding & Bug/Fake-Data Remediation
- **Handoff ID**: HO-004
- **From Role**: Orchestra / Tech Lead & System Architect
- **To Role**: Dashboard Engineer (Kshitij & Vansh)
- **Date**: 2026-11-25
- **Task Description**: Fix the split-frontend issue (`frontend/src/` Vite GIS app vs `frontend/projectbroad/` Next.js dashboard app), replace the fake static SVG `<CityMap />` in `projectbroad` with Kshitij's real interactive Leaflet GIS maps (`OperationsMap`, `AnalyticsMap`, `FleetMap`), wire all dead buttons and filters, remove hardcoded fake arrays (2018–2025 sample rows, static KPI numbers, static charts), and fix UI lag caused by the 2.38 MB uncompressed modal image.
- **Current Implementation**:
  - `frontend/src/` contains Kshitij's working Leaflet GIS map components (`DashboardMapPanel`, `EventMarkersLayer`, `LiveBusLayer`, `MapLayerControls`), `FilterPanel`, `EventDetailsModal`, and `services/api.ts`.
  - `frontend/projectbroad/` contains Vansh's 6-page Next.js UI shell, but renders a non-interactive static SVG map (`CityMap` in `dashboard.tsx`), has 6 dead buttons in `Actionable Insights`, uses hardcoded numbers on `Dashboard` and `TrafficCongestionPage`, exports only a 1-row header CSV in `ReportsPage`, and mixes hardcoded fake rows into `RoadConditionsPage`, `ReportsPage`, and `WorkOrderPage`.
  - All required Backend CRUD & Analytics endpoints (`/api/v1/events`, `/api/v1/devices`, `/api/v1/work-orders`, `/api/v1/analytics/*`, `/api/v1/reports/*`) are 100% implemented and verified in `backend/`.
- **Required Implementation**:
  1. Embed real interactive Leaflet GIS maps (`OperationsMap`, `AnalyticsMap`, `FleetMap`) inside the dashboard pages in place of the static SVG `CityMap`.
  2. Connect all KPI cards, charts (`DefectsChart`, `CongestionChart`, donut chart), and tables (`TrafficCongestionPage` corridors/overview, `RoadConditionsPage` summary, `Dashboard` metrics) to the live Backend APIs.
  3. Add working `onClick` handlers for all `Actionable Insights` buttons, status update controls (`PATCH /api/v1/work-orders/{id}` and `PATCH /api/v1/events/{id}/status`), and real CSV export (`GET /api/v1/reports/export.csv`).
  4. Compress `road-pothole.png` (2.38 MB -> <100 KB) and unify the frontend package structure to eliminate lag.
- **API/Event Contract Requirements**: Consume the live Backend endpoints documented in `docs/team/DASHBOARD_STATUS.md` Section 2.
- **Dependencies**: Backend CRUD & Analytics endpoints (Completed in `1c51c1e` & `56696f5`).
- **Acceptance Criteria**:
  - [x] Interactive Leaflet GIS Map with real zoom/pan, OpenStreetMap tiles, live markers, and bus positions renders inside the dashboard.
  - [x] Zero hardcoded fake data arrays or dead buttons remain across all 6 dashboard pages.
  - [x] Work orders and defect statuses can be updated (`Pending` -> `Completed`, `New` -> `Resolved`) from the UI.
  - [x] Modal and page transitions operate smoothly without lag.
- **Status**: COMPLETED

---

### [HO-001] Canonical Sample Event Fixture Alignment
- **Handoff ID**: HO-001
- **From Role**: AI Model Engineer
- **To Role**: AGI / Backend & Integration Engineer
- **Date**: 2026-11-25
- **Task Description**: Commit reference JSON event fixtures in `shared/examples/` adhering to `docs/API_CONTRACT.md` v1.0.0 for all four detection domains (road defect, traffic count, signboard defect, and ALPR read) so Edge AI generators and Backend validators test against the exact same data.
- **Current Implementation**: `shared/examples/` contains only `.gitkeep`.
- **Required Implementation**: AGI / Backend role creates valid example JSON files in `shared/examples/`:
  - `pothole_event.json`
  - `traffic_count_event.json`
  - `infrastructure_defect_event.json`
  - `alpr_event.json`
- **API/Event Contract Requirements**: Conformance to `docs/API_CONTRACT.md` v1.0.0.
- **Dependencies**: None.
- **Acceptance Criteria**:
  - [x] Four valid JSON fixtures committed to `shared/examples/`.
  - [x] Payloads parse successfully in Pydantic schema validator.
  - [x] Coordinate ranges and ISO-8601 UTC timestamps adhere to spec.
- **Status**: COMPLETED

---

### [HO-002] Event Ingestion REST Endpoint & Pagination Baseline
- **Handoff ID**: HO-002
- **From Role**: Dashboard Engineer
- **To Role**: AGI / Backend & Integration Engineer
- **Date**: 2026-11-25
- **Task Description**: Define the exact pagination envelope and filter parameters for `GET /api/v1/events` so the frontend service layer and TypeScript types can be built without relying on guessed API formats.
- **Current Implementation**: Implemented in `backend/app/api/v1/events.py` and connected in `frontend/src/services/api.ts`.
- **Required Implementation**: Backend role implements `GET /api/v1/events` supporting `limit`, `offset`, `event_type`, `module`, `severity`, `bus_id`, `device_id`, `min_confidence`, `from_time`, `to_time`, `min_lat`, `max_lat`, `min_lon`, `max_lon`, and returns:
  ```json
  {
    "items": [],
    "total": 0,
    "limit": 50,
    "offset": 0
  }
  ```
- **API/Event Contract Requirements**: Update `docs/API_CONTRACT.md` Section 8 with the finalized query schema.
- **Dependencies**: Backend FastAPI app initialization.
- **Acceptance Criteria**:
  - [x] Query parameter contract finalized and documented.
  - [x] Response JSON envelope defined in Pydantic schema and exported to `docs/API_CONTRACT.md`.
  - [x] Status updated to COMPLETED once backend route is testable.
- **Status**: COMPLETED

---

### [HO-003] Offline Queue Protocol & ACK Contract
- **Handoff ID**: HO-003
- **From Role**: AGI / Backend & Integration Engineer
- **To Role**: AI Model Engineer
- **Date**: 2026-11-25
- **Task Description**: Confirm the local SQLite outbox schema and acknowledgement behavior so the Edge AI sync worker does not delete pending events until receiving a confirmed HTTP 200 / MQTT QoS 1 ACK from the backend.
- **Current Implementation**: Implemented in `edge-ai/storage/outbox.py` and bridged to Backend (`POST /api/v1/events/batch`) via `edge-ai/storage/sync_worker.py` (`OutboxSyncWorker` & `SyncWorker`).
- **Required Implementation**: AI Model Engineer implements SQLite outbox table (`events_outbox`) tracking `event_id`, `payload`, `state` (`pending`, `in_flight`, `acknowledged`, `retry`, `dead_letter`), and retry timestamps; Backend Engineer implements `POST /api/v1/events/batch`.
- **API/Event Contract Requirements**: `event_id` reuse on retries as specified in `docs/API_CONTRACT.md` Section 10.
- **Dependencies**: Backend `POST /api/v1/events/batch` endpoint implementation.
- **Acceptance Criteria**:
  - [x] SQLite outbox schema documented in `docs/team/AI_MODEL_STATUS.md`.
  - [x] Sync worker retains `event_id` across retries.
  - [x] Acknowledgement transition tested with mock responses and live FastAPI `TestClient` (`tests/integration/test_e2e_pipeline.py`).
- **Status**: COMPLETED
