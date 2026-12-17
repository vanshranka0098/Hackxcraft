# MargDarshak — Project Architecture (4-Model Deployment Scope)

MargDarshak is a decoupled urban intelligence monorepo consisting of three independent runtime layers plus shared contracts.

Our production deployment scope includes **exactly four AI models**:
1. **Pothole Detection** (`projects/pothole-computer-vision/best.pt`)
2. **Footpath Detection** (`edge-ai/models/pretrained/footpath-yolo11s-seg-v1.0.pt`)
3. **Zebra Crossing Detection** (`annotation-studio/models/zebra_crossing/best.pt`)
4. **Signboard Detection** (`models/signboard_yolov8n_v2.pt`)

```text
+-------------------------------------------------------------------+
| 1. Edge AI Inference Node (edge-ai/)                              |
|    - Pothole:        RoadDefectDetector                           |
|    - Footpath:       FootpathDetector (YOLO11-Seg)                |
|    - Zebra Crossing: ZebraCrossingDetector                        |
|    - Signboard:      InfrastructureDetector                       |
|    - SQLite Outbox + SyncWorker -> POST /api/v1/events/batch      |
+-------------------------------------------------------------------+
                                 |
                                 v (HTTPS JSON / EventEnvelope v1.0.0)
+-------------------------------------------------------------------+
| 2. Central Backend API (backend/) — Render / Railway              |
|    - FastAPI entry point: backend/app/main.py                     |
|    - Routes: /health, /api/v1/events, /devices, /work-orders,     |
|              /analytics/*, /reports/*                             |
|    - Persistence: PostgreSQL (prod) / SQLite (local dev)          |
+-------------------------------------------------------------------+
                                 |
                                 v (HTTPS REST via NEXT_PUBLIC_API_URL)
+-------------------------------------------------------------------+
| 3. Municipal GIS Dashboard (frontend/dashboard/) — Vercel         |
|    - Next.js 16 + React 19 + TypeScript + Tailwind CSS + Leaflet  |
|    - Centralized API config: frontend/dashboard/lib/config.ts     |
|    - Pages: /, /road-conditions, /traffic-congestion,             |
|             /fleet, /reports, /work-order                         |
+-------------------------------------------------------------------+
```

## Monorepo Layout

| Directory / File | Purpose | Deployment Target |
|---|---|---|
| `frontend/dashboard/` | Production Next.js 16 municipal GIS dashboard | Vercel |
| `frontend/src/` | Legacy Vite GIS prototype (not used for production deploy) | Local dev only |
| `backend/` | FastAPI REST API, SQLAlchemy models, `Dockerfile` | Render or Railway |
| `edge-ai/` | 4-model YOLO inference pipeline & SQLite outbox | Edge Python / GPU / SBC |
| `shared/` | Canonical JSON schemas (`shared/schemas/`) & fixtures (`shared/examples/`) | Shared contract |
| `docs/` | Architecture, API contract, deployment, and team status docs | Documentation |

## Key Design Decisions

1. **Inference Isolation**: The ML stack (`ultralytics`, `torch`, `opencv-python`) runs in `edge-ai/` and is NOT required by `backend/requirements.txt` or `frontend/dashboard/package.json`. This keeps the FastAPI backend lightweight for Render/Railway and the Next.js frontend fast to build on Vercel.
2. **Event-Driven Integration**: `edge-ai/` runs the 4 models and pushes validated `EventEnvelope` payloads to `POST /api/v1/events/batch` (with `event_id` idempotency). The frontend reads persisted events, road health scores, and hotspots from `backend/`.
3. **Environment-Driven URLs**: `frontend/dashboard/lib/config.ts` normalizes `NEXT_PUBLIC_API_URL` (or `NEXT_PUBLIC_API_BASE_URL`), and `backend/app/core/config.py` normalizes `postgres://` database URLs and parses `CORS_ORIGINS` / `ALLOWED_ORIGINS`.
