# MargDarshak

**AI-powered mobile urban intelligence using public transport fleets.**

MargDarshak turns public transport buses into mobile sensing units. AI models process bus-camera footage locally, identify road, traffic, infrastructure and safety-related events, and send compact event metadata to a centralized platform. The platform combines reports from multiple buses and presents them through a GIS dashboard for transport and civic authorities.

> **Project status:** **Functional Prototype**. Edge AI (with DroidCam / USB smartphone camera support and simulated/serial GPS), FastAPI Central Backend, and Next.js 16 Leaflet GIS Dashboard are fully implemented, connected, and runnable via a single command: `npm run dev`.

## Quickstart (Run Full System)

To start the Central Backend API and Next.js Municipal Dashboard together and open your browser automatically:

```bash
# From repository root
npm run dev
```

*(Or simply double-click `start.bat` on Windows)*

- **Next.js Municipal Dashboard:** [http://localhost:3000](http://localhost:3000)
- **Edge AI Diagnostic Admin HUD:** [http://localhost:8088](http://localhost:8088) *(Live optical feed & dynamic camera switch)*
- **FastAPI Backend & Interactive API Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **Backend Health Check:** [http://localhost:8000/health](http://localhost:8000/health)

### Connect Mobile Camera via In-Browser Admin HUD
Once `start.bat` or `npm run dev` is running, open **[http://localhost:8088](http://localhost:8088)**:
1. Under **Live Camera Stream & Object Tracking**, locate the **📱 Connect Mobile Camera** toolbar.
2. Select your camera preset:
   - **`📶 DroidCam Wi-Fi`**: Enter phone IP (e.g. `192.168.1.15`) and click **⚡ Connect**.
   - **`🔌 DroidCam USB (ADB)`**: Connect via USB with ADB port forwarding (or automatically via the Windows **DroidCam Client** `"DroidCam Video"` DirectShow virtual camera if the desktop client is already streaming).
   - **`📷 Webcam 0`**: Connect to onboard or USB webcam device index `0`.
   - **`🧪 Synthetic Demo`**: Switch to continuous simulated road defect feed.
3. The stream and connection mode update live with zero server restarts, running all **4 AI modules** (`Road Defect`, `Traffic Safety`, `Infrastructure`, and `Waterlogging`) concurrently with non-blocking background outbox sync.

### Run Edge AI from Command Line (Optional)
If running the Edge AI runner standalone from CLI:

```bash
# Connect via DroidCam over USB cable (ADB port-forward)
python edge-ai/main.py --droidcam usb --gps-mode simulated --bus-id BUS-102

# Or connect via DroidCam over Wi-Fi / USB Tethering
python edge-ai/main.py --droidcam <PHONE_IP>:4747 --gps-mode simulated --bus-id BUS-102

# Or connect via DroidCam PC Client (virtual webcam index 0)
python edge-ai/main.py --droidcam 0 --gps-mode simulated --bus-id BUS-102 --display
```

## Why MargDarshak?

Urban authorities often depend on fixed CCTV cameras, manual inspections and citizen complaints to identify road defects, congestion, missing infrastructure and unsafe situations. These methods can leave gaps in coverage and delay action.

Public buses already travel through large parts of a city. MargDarshak proposes using their cameras as a distributed, mobile sensing network—without continuously uploading raw video.

## How it works

1. **Capture:** Front, rear and side cameras provide video streams to an onboard edge computer.
2. **Analyze locally:** Four specialized AI modules inspect only the relevant camera feeds and regions.
3. **Create events:** Detection, tracking and rule-based logic produce structured events with confidence, timestamp, bus identity and GPS location.
4. **Store offline:** Events are persisted in a local SQLite queue when connectivity is unavailable.
5. **Synchronize:** When connectivity returns, queued events are transmitted securely to the central service.
6. **Aggregate:** FastAPI validates and ingests events; PostgreSQL/PostGIS stores event and spatial data.
7. **Visualize:** A web dashboard displays event locations, road-condition reports, traffic indicators, heatmaps and operational summaries.

```text
Bus cameras + GPS
       |
       v
Edge capture and preprocessing
       |
       +--> Road Defect module
       +--> Traffic & Safety module
       +--> Infrastructure module
       +--> On-demand ALPR module
       |
       v
Event validation + evidence selection
       |
       v
SQLite offline queue --> Sync client --> Network
                                      |
                                      v
                              FastAPI ingestion
                                      |
                                      v
                             PostgreSQL + PostGIS
                                      |
                         Aggregation / GIS queries
                                      |
                                      v
                              Web dashboard
```

## Four AI modules

| Module | Primary responsibility | Typical input |
|---|---|---|
| Road Defect Detection | Potholes, damaged road surfaces, faded/missing zebra crossings and waterlogging | Front camera; road-focused crop |
| Traffic & Safety | Vehicle and pedestrian detection, vehicle classification/counting, tracking and traffic indicators | Front/rear cameras |
| Infrastructure Detection | Road dividers, signboards and other roadside infrastructure conditions | Side/front camera feeds as configured |
| ALPR / OCR | Detect and read a vehicle registration plate when an incident workflow requests it | Selected frame/crop after a trigger |

ALPR is designed as an **on-demand** module, not a continuously running OCR workload. A trigger should be produced by a separately validated incident/risk rule. A detector alone does not prove rash driving or responsibility for a collision.

## Proposed technology stack

| Area | Proposed technology |
|---|---|
| Edge video capture | OpenCV; RTSP/GStreamer where supported by cameras |
| Detection models | YOLO-family compact models (model/version to be selected and benchmarked) |
| Tracking | ByteTrack or an equivalent tracker |
| Model deployment | ONNX Runtime; hardware-specific providers only after testing |
| Edge local queue | SQLite |
| Edge-to-server transport | MQTT for telemetry, with HTTPS/REST for management or controlled fallback |
| Backend | Python + FastAPI |
| Database | PostgreSQL + PostGIS |
| Dashboard | React |
| GIS | Leaflet or MapLibre/Mapbox-compatible mapping, subject to licensing and deployment choice |
| Packaging | Docker for reproducible services; edge packaging validated for target hardware |

This is a proposed stack, not a claim that every dependency is already integrated.

## Repository layout

```text
margdarshak/
├── README.md
├── package.json                 # Root npm script runner ("npm run dev")
├── scripts/
│   └── dev.js                   # Full-stack orchestrator (Backend + Next.js Dashboard)
├── edge-ai/
│   ├── main.py                  # Edge runner CLI (--droidcam, --gps-mode, --parallel, --admin)
│   ├── admin/                   # Zero-dependency diagnostic HUD & live optical stream (:8088)
│   ├── inference/               # Stream manager, DroidCam client, ONNX detector
│   ├── models/                  # Road defect, Traffic, Infrastructure, Waterlogging, ALPR
│   ├── monitoring/              # Thread-safe EdgeHealthMonitor & diagnostics
│   ├── tracking/                # ByteTrack multi-camera tracker
│   ├── gps/                     # NMEA parser, GPSManager, simulated & serial readers
│   ├── event-generator/         # EventBuilder, EventRuleEngine, Contract v1.0.0 validator
│   ├── storage/                 # Durable SQLiteOutbox, SyncWorker, and OutboxSyncWorker
│   ├── experiments/             # ParallelEdgeRunner & RTX 3050 consolidation benchmarks
│   ├── scripts/                 # Benchmarking, deployment verification & field validation
│   └── tests/                   # 217 unit and pipeline tests
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI application entrypoint
│   │   ├── api/v1/              # Events, devices, work-orders, analytics, reports
│   │   ├── core/                # Configuration and environment settings
│   │   ├── database/            # SQLAlchemy models, session, migrations
│   │   └── schemas/             # Pydantic v2 schemas conforming to Contract v1.0.0
│   └── tests/                   # 13 backend API unit tests
├── frontend/
│   ├── dashboard/               # Main Next.js 16 + React 19 Municipal Dashboard (:3000)
│   │   ├── app/                 # Next.js app router pages (Overview, Map, Road, Fleet, etc.)
│   │   └── components/maps/     # Embedded Leaflet + OpenStreetMap GIS map components
│   └── src/                     # Standalone Vite React 18 map prototype (:5173)
├── shared/
│   ├── schemas/                 # Canonical JSON schemas
│   └── examples/                # Canonical golden JSON event fixtures
└── tests/
    └── integration/             # End-to-end cross-module integration tests
```

## Getting started

### Current state

This repository documentation defines the intended system and integration contract. It does not assume that source code, trained model weights, credentials, camera hardware or deployment infrastructure are already present.

### Prerequisites (when implementing)

- Python 3.11+ for the edge and backend services (pin the actual version in project configuration).
- Node.js LTS for the React dashboard.
- PostgreSQL with PostGIS for centralized spatial storage.
- An MQTT broker such as Mosquitto if MQTT transport is enabled.
- Git and Docker Compose for local multi-service development.
- Sample videos or accessible RTSP camera streams for edge testing.

### Local development sequence

1. Clone the repository.
2. Create and activate a Python virtual environment.
3. Install dependencies from the backend and edge dependency files once those files are committed.
4. Start PostgreSQL/PostGIS and the MQTT broker using the repository's Compose configuration, when available.
5. Apply database migrations.
6. Start the FastAPI service.
7. Start the dashboard.
8. Run edge processing against a permitted sample video or test camera stream.
9. Verify that generated events pass the API contract and appear in the dashboard.

Example clone command (replace the URL with the actual GitHub repository URL):

```bash
git clone https://github.com/<YOUR-ORG-OR-USERNAME>/MargDarshak.git
cd MargDarshak
```

There is intentionally no fabricated `pip install` or `npm run` command here: those commands should be added after the actual package files and scripts exist.

## Configuration:

Do not commit secrets. Use environment variables or a local, ignored `.env` file. Expected configuration categories include:

- Backend database URL and migration settings.
- MQTT broker host, port, username, password and TLS settings.
- Device identity and authentication credentials.
- Dashboard API base URL.
- Evidence-storage configuration, if evidence upload is enabled.
- Logging level and retention limits.

Commit a `.env.example` containing placeholder values after the configuration keys are finalized. Never put real bus credentials, API keys, plate images or private deployment endpoints in Git.

## Data and privacy principles

- Process video on the bus wherever practical.
- Transmit event metadata by default, not continuous raw video.
- Upload a still image or short evidence clip only when required by an authorized event workflow and policy.
- Apply access control, encryption in transit, retention limits and audit logging.
- Restrict access to registration-plate data and incident evidence.
- Avoid identifying a person's age from appearance. The system should describe pedestrian presence and observable crossing-risk conditions; any school-zone rule should use location/context data rather than asserting that a detected person is a child.
- Treat model confidence as an estimate, not proof. Human review is required for consequential enforcement decisions.

## Scope boundaries

The prototype should demonstrate a complete, testable path from a video frame to a validated event, offline persistence, server ingestion, spatial storage and dashboard visualization. Fleet-scale deployment, legal enforcement, guaranteed incident attribution, citywide origin-destination inference and production-grade hardware certification require separate validation.

## Documentation

- [Project scope and requirements](docs/PROJECT_OVERVIEW.md)
- [System architecture and component communication](docs/SYSTEM_ARCHITECTURE.md)
- [API and JSON event contract](docs/API_CONTRACT.md)
- [GitHub repository profile](docs/REPOSITORY_PROFILE.md)
- [Edge AI Pipeline & Parallel Inference Guide](edge-ai/README.md)
- [Team Coordination & Role Workflows](docs/README.md#2-team-workflow--role-status-docsteam)
  - [AI Model Status](docs/team/AI_MODEL_STATUS.md) (`edge-ai/`)
  - [Dashboard Status](docs/team/DASHBOARD_STATUS.md) (`frontend/`)
  - [Backend & Integration Status](docs/team/AGI_BACKEND_STATUS.md) (`backend/`)
  - [Integration Handoffs](docs/team/INTEGRATION_HANDOFF.md)
  - [Development Log](docs/team/DEVELOPMENT_LOG.md)
  - [Technical Decisions (ADRs)](docs/team/TECHNICAL_DECISIONS.md)
  - [Parallel Inference Architecture](docs/team/PARALLEL_INFERENCE_ARCHITECTURE.md)
  - [Production Parallel Inference Integration](docs/team/PRODUCTION_PARALLEL_INFERENCE_INTEGRATION.md)
  - [End-to-End Pipeline Benchmark](docs/team/END_TO_END_PIPELINE_BENCHMARK.md)
  - [Final Integration Validation](docs/team/FINAL_INTEGRATION_VALIDATION.md)

## Edge AI Multi-Model & Parallel Inference Status

The `edge-ai/` service runs three independent FP32 vision models on incoming road frames (`EdgePipeline` in `edge-ai/main.py`):

- **Waterlogging:** `WaterloggingClassifierDetector` (EfficientNet-B0, `imgsz=224`, `conf=0.40`).
- **Road Damage:** `RoadDefectDetector` (YOLOv8s P2-E, `imgsz=640`, `conf=0.25`).
- **Human & Vehicle:** `TrafficSafetyDetector` (YOLO11n, `imgsz=640`, `conf=0.25`).

When enabled with `--parallel` (`PipelineConfig.parallel_inference=True`), `ParallelEdgeRunner` executes each model in an isolated worker thread with a bounded queue and dedicated CUDA stream before merging detections into ByteTrack, `EventRuleEngine`, and `SQLiteOutbox`. Sequential mode remains the default fallback. On an RTX 3050 6GB Laptop GPU (3×50-frame integrated `EdgePipeline` benchmark), Sequential FP32 averaged **33.22 FPS** (`30.18 ms`) vs **41.53 FPS** (`24.08 ms`) in Parallel FP32 (**1.25×** speedup). See [edge-ai/README.md](edge-ai/README.md) for setup, checkpoint paths, tests, and benchmark commands.

> **Validation Caveat:** Real-world dashcam video validation and Indian-road human/vehicle (`yolo11n`) accuracy validation remain **pending**; current results do not constitute complete production or field validation.

## Contributing

Contributions should include a clear problem statement, reproducible steps, tests for changed behavior and updates to the relevant contract/documentation. Do not silently change event field names or semantics; update `API_CONTRACT.md` and coordinate the change with edge, backend and dashboard developers.

## License

No license is declared by this documentation. Add a `LICENSE` file only after the project owners choose the intended license and confirm that model weights, datasets, maps and third-party assets are compatible with it.

## Signboard Damage Detection (YOLOv8 Pipeline)

### Setup
```bash
pip install -r requirements.txt
```

### Build Balanced Dataset, Train, Evaluate & Predict
```bash
# 1. Build balanced 50:50 dataset (configs/dataset.yaml)
python scripts/build_balanced_dataset.py

# 2. Train YOLOv8n (workers=0 recommended on Windows)
python scripts/train.py --model yolov8n.pt --epochs 25 --imgsz 640 --batch 16 --workers 0 --name yolov8n_baseline

# 3. Evaluate on untouched test set
python scripts/evaluate.py --weights models/best.pt --data configs/dataset.yaml --split test

# 4. Run inference on image, folder, or video
python scripts/predict.py --weights models/best.pt --source path/to/images_or_video --output-dir runs/predict

# 5. Live Windows Desktop / Window Screen Capture (or double-click launch_screen_detection.bat)
python scripts/screen_live_detect.py --weights models/best.pt --conf 0.30 --imgsz 640
```

See [reports/final_project_report.md](reports/final_project_report.md), [reports/dataset_audit.md](reports/dataset_audit.md), [reports/training_report.md](reports/training_report.md), and [reports/evaluation_report.md](reports/evaluation_report.md) for verified metrics and audit details.
