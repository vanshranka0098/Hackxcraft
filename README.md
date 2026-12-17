# MargDarshak

**AI-powered mobile urban intelligence using public transport bus fleets.**

MargDarshak turns public transport buses into city-wide road and civic intelligence collectors without needing expensive AI hardware inside every bus. Existing bus cameras record road footage with GPS and timestamp logs along regular routes; when buses return to the depot, footage is offloaded over local Wi-Fi/LAN to a central GPU server that runs YOLO and OpenCV models and maps verified civic issues onto the **MargDarshak Government GIS Dashboard**.

> **Project status:** **Functional Prototype**. The AI processing & diagnostic HUD (`edge-ai/`), FastAPI Central Backend (`backend/`), and Next.js 16 + Leaflet Municipal GIS Dashboard (`frontend/dashboard/`) are integrated and runnable together via `npm run dev` (or `start.bat` on Windows). Both the **Signboard Damage** pipeline and the **Zebra Crossing** model (`annotation-studio/`) are merged into `main`.

---

## How It Works (Depot-First Architecture)

In our current architecture, **buses do not run AI models onboard**. They collect and store road footage, and a **central GPU server at the bus depot** processes it using AI:

1. **Capture:** Existing bus cameras record road footage while buses operate on their regular routes.
2. **Store:** Footage is saved on onboard storage, along with synchronized GPS coordinates and UTC timestamps.
3. **Upload:** When buses return to the depot, recorded footage and GPS logs are transferred over Wi-Fi or the depot local network.
4. **AI Processing:** A central GPU server runs YOLO and OpenCV pipelines (`edge-ai/` + specialized detectors) to detect potholes, road surface damage, faded zebra crossings, damaged/missing signboards, waterlogging, damaged footpaths/dividers, and traffic/safety hazards.
5. **Dashboard:** Structured events (Contract v1.0.0) are ingested by FastAPI, clustered into spatial hotspots, and mapped onto the MargDarshak Municipal GIS Dashboard for work-order dispatch and reporting.

```text
Bus Cameras + GPS (On Route)
       │  (No onboard AI compute required)
       ▼
Onboard Storage (Video + GPS + Timestamps)
       │
       │  Depot Wi-Fi / Local Network Upload
       ▼
Central Depot GPU Server (YOLO + OpenCV + ByteTrack)
       ├──► Road Defects (potholes, surface damage, faded zebra crossings)
       ├──► Waterlogging (EfficientNet-B0 / YOLO)
       ├──► Infrastructure (damaged/missing signboards, dividers)
       └──► Traffic & Safety + On-Demand ALPR
       │
       ▼
Event Validation + SQLite Outbox Sync (Contract v1.0.0)
       │
       ▼
FastAPI Backend (:8000) ──► SQLite / PostgreSQL + PostGIS
       │
       ▼
MargDarshak Municipal GIS Dashboard (:3000)
```

*(Note: For live demos, camera calibration, or optional onboard trials, the same `edge-ai/main.py` runner also supports live webcam, DroidCam USB/Wi-Fi, recorded video files, and synthetic streams alongside the Diagnostic Admin HUD on port `8088`.)*

---

## AI Modules & Integrated Models

| Module | Location | Classes / Responsibility | Status |
|---|---|---|---|
| **Road Defect Detection** | `edge-ai/models/road-defects/`, `projects/pothole-computer-vision/` | Potholes (`best.pt`), cracks, road surface damage | **Active in live pipeline** (`--pothole-model`) |
| **Zebra Crossing Detection** | `annotation-studio/`, `edge-ai/main.py` | `clear_zebra_crossing`, `faded_zebra_crossing` (YOLOv8n `exp4`) | **Active in live pipeline** (`--zebra-model`) |
| **Signboard & Infrastructure** | `edge-ai/models/infrastructure/`, `models/`, `scripts/` | `normal_signboard`, `damaged_signboard` (`signboard_yolov8n_v2.pt`) | **Active in live pipeline** (`--infra-model`) |
| **Footpath Segmentation** | `edge-ai/models/footpath/`, `edge-ai/models/pretrained/` | `footpath`, `footpath_damaged`, `footpath_obstruction` (`footpath-yolo11s-seg-v1.0.pt`) | **Active in live pipeline** (`--footpath-model`) |
| **Waterlogging Detection** | `edge-ai/models/waterlogging/` | Waterlogged road segments (EfficientNet-B0 / YOLO) | Pipeline ready (external weights optional) |
| **Traffic & Safety + ALPR** | `edge-ai/models/traffic-safety/`, `edge-ai/models/vigilant-alpr/` | Vehicle/pedestrian tracking & on-demand plate OCR | Pipeline ready (external weights optional) |

> **On-Demand ALPR Principle:** ALPR is never run as a continuous OCR workload. It is triggered only on-demand from validated incident rules and keeps privacy flags attached.

---

## Implemented Technology Stack

| Layer | Current Prototype Implementation | Production Target |
|---|---|---|
| **Government GIS Dashboard** | Next.js 16 + React 19 + Tailwind CSS v4 + Leaflet / OpenStreetMap (`frontend/dashboard/`, `:3000`) | Next.js + Leaflet / MapLibre |
| **Legacy Map Prototype** | Vite 6 + React 18 + react-leaflet + Recharts + Zustand (`frontend/src/`, `:5173`) | Superseded by `frontend/dashboard/` |
| **Central API Server** | Python + FastAPI + Pydantic v2 + SQLAlchemy 2.0 (`backend/`, `:8000`) | FastAPI multi-worker |
| **Database** | SQLite WAL (`backend/margdarshak_backend.db` auto-seeded on startup) | PostgreSQL + PostGIS via `DATABASE_URL` |
| **AI Processing & HUD** | OpenCV + PyTorch (CUDA/CPU) + Ultralytics YOLO + ONNX Runtime + ByteTrack + Diagnostic HUD (`edge-ai/`, `:8088`) | Central Depot GPU Server |
| **Offline Queue & Sync** | `SQLiteOutbox` + `OutboxSyncWorker` -> `POST /api/v1/events/batch` | REST batch + optional MQTT |

---

## Quickstart (Run Full System)

### Prerequisites
- **Python 3.11+** (tested on Windows 11 with Python 3.14 & CUDA 12.6)
- **Node.js LTS** and **pnpm** (`npm install -g pnpm`)

### 1. Clone & Install Dependencies

```bash
git clone https://github.com/vanshranka0098/Hackxcraft.git
cd Hackxcraft

# Backend dependencies
pip install -r backend/requirements.txt

# AI processing dependencies (install CUDA PyTorch first if using a depot GPU)
pip install -r edge-ai/requirements.txt

# Next.js Municipal GIS Dashboard dependencies
pnpm --prefix frontend/dashboard install
```

### 2. Start Everything Together

```bash
# From repository root (starts Backend :8000, Next.js Dashboard :3000, and AI Admin HUD :8088)
npm run dev
```

*(On Windows, you can also double-click `start.bat`.)*

- **Municipal GIS Dashboard:** [http://localhost:3000](http://localhost:3000)
- **AI Processing & Diagnostic Admin HUD:** [http://localhost:8088](http://localhost:8088)
- **FastAPI Interactive API Docs:** [http://localhost:8000/docs](http://localhost:8000/docs)
- **Backend Health Check:** [http://localhost:8000/health](http://localhost:8000/health)

### 3. Process Depot Video / Live Feed via CLI

```bash
# Process a recorded bus video uploaded at the depot
python edge-ai/main.py --video path/to/depot_footage.mp4 --gps-mode simulated --bus-id BUS-102

# Live demo with all 4 trained models active in Diagnostic Admin HUD (:8088)
python edge-ai/main.py --admin --admin-port 8088 --camera-source synthetic \
  --pothole-model projects/pothole-computer-vision/best.pt \
  --infra-model models/signboard_yolov8n_v2.pt \
  --zebra-model annotation-studio/models/zebra_crossing/best.pt \
  --footpath-model edge-ai/models/pretrained/footpath-yolo11s-seg-v1.0.pt
```

*(Running `npm run dev` or `start.bat` passes these 4 trained models automatically when their `.pt` files are present.)*

---

## Standalone Model Pipelines

### Signboard Damage Detection (`scripts/`, `models/`)

```bash
# Build balanced dataset, train, evaluate, and export ONNX
python scripts/build_balanced_dataset.py
python scripts/train.py --model yolov8n.pt --epochs 25 --imgsz 640 --batch 16 --workers 0 --name yolov8n_baseline
python scripts/evaluate.py --weights models/best.pt --data configs/dataset.yaml --split test
python scripts/export_model.py --weights models/signboard_yolov8n_v2.pt --format onnx --imgsz 800
python scripts/predict.py --weights models/best.pt --source path/to/images_or_video --output-dir runs/predict
```

See [models/README.md](models/README.md) and [reports/final_project_report.md](reports/final_project_report.md) for manifest checksums and evaluation reports.

### Zebra Crossing Detection (`annotation-studio/`)

```bash
# Run Exp4 live/camera inference or GUI tool
python annotation-studio/test_exp4_live.py
python annotation-studio/inference_tool.py
```

See [annotation-studio/ZEBRA_CROSSING_MODEL_README.md](annotation-studio/ZEBRA_CROSSING_MODEL_README.md) for dataset schema and verified Exp4 metrics.

---

## Repository Layout

```text
Hackxcraft/
├── README.md
├── package.json                 # Root script runner ("npm run dev")
├── start.bat                    # Windows one-click full-stack launcher
├── scripts/
│   ├── dev.js                   # Full-stack launcher (Backend + Next.js + AI Admin HUD)
│   └── ...                      # Signboard dataset, train, eval, ONNX export & live tools
├── edge-ai/
│   ├── main.py                  # AI runner CLI (--video, --droidcam, --gps-mode, --parallel, --admin)
│   ├── admin/                   # Zero-dependency Diagnostic HUD & MJPEG stream (:8088)
│   ├── inference/               # Stream manager, DroidCam client, ONNX & base detectors
│   ├── models/                  # Road defect, Traffic, Infrastructure, Waterlogging, ALPR
│   ├── tracking/                # ByteTrack multi-camera tracker
│   ├── gps/                     # NMEA parser, GPSManager, simulated & serial readers
│   ├── event-generator/         # EventBuilder, EventRuleEngine, Contract v1.0.0 validator
│   ├── storage/                 # SQLiteOutbox & OutboxSyncWorker
│   └── tests/                   # Edge AI unit & pipeline tests
├── annotation-studio/           # Trained zebra crossing YOLOv8n checkpoints & tools
├── models/                      # Signboard model manifest & export README
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI entrypoint (:8000)
│   │   ├── api/v1/              # /events, /devices, /work-orders, /analytics, /reports
│   │   ├── core/                # Environment settings (DATABASE_URL, CORS_ORIGINS, etc.)
│   │   ├── database/            # SQLAlchemy models, session & auto-seeding
│   │   └── schemas/             # Pydantic v2 schemas (Contract v1.0.0)
│   └── tests/                   # Backend API unit tests
├── frontend/
│   ├── dashboard/               # Main Next.js 16 Municipal GIS Dashboard (:3000)
│   └── src/                     # Legacy Vite React 18 prototype (:5173)
├── shared/
│   ├── schemas/                 # Canonical event_envelope_v1.json
│   └── examples/                # Golden JSON event fixtures
├── reports/                     # Signboard model audit, training & evaluation reports
├── docs/                        # API contract, architecture, and team status docs
└── tests/
    └── integration/             # Cross-module end-to-end integration tests
```

---

## Verification Tests

```bash
# Backend API tests (13 tests)
python -m unittest discover -s backend/tests -v

# Cross-module E2E integration tests (4 tests)
python -m unittest discover -s tests/integration -v

# Edge AI pipeline & detector tests (218 tests)
cd edge-ai && python -m unittest discover -s tests -v
```

---

## Configuration & Privacy

- Configure runtime values via `.env` (see [.env.example](.env.example)): `DATABASE_URL` (defaults to local SQLite; set to PostgreSQL/PostGIS in production), `CORS_ORIGINS`, `NEXT_PUBLIC_API_BASE_URL`, and `NEXT_PUBLIC_USE_MOCK_DATA`.
- Never commit `.env`, credentials, raw video datasets, or sensitive plate images.
- Model confidence is treated as an estimate for municipal triage and human review, not automated legal enforcement.

---

## Documentation

- [Project Scope & Requirements](docs/PROJECT_OVERVIEW.md)
- [Project Architecture (Deployment View)](docs/PROJECT_ARCHITECTURE.md)
- [System Architecture](docs/SYSTEM_ARCHITECTURE.md)
- [Step-by-Step Deployment Plan](docs/DEPLOYMENT_PLAN.md)
- [Environment Variables Reference](docs/ENVIRONMENT_VARIABLES.md)
- [AI Model Deployment & Safety](docs/MODEL_DEPLOYMENT.md)
- [API & JSON Event Contract (v1.0.0)](docs/API_CONTRACT.md)
- [Edge AI Pipeline & Benchmarks](edge-ai/README.md)
- [Team Status & Handoffs](docs/team/)

## License

No license is declared yet. Add a `LICENSE` file once the project owners select an open-source or commercial license compatible with all model weights, datasets, and map tiles.
