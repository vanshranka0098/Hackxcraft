# MargDarshak — Central Backend API (`backend/`)

FastAPI + SQLAlchemy 2.0 centralized platform service for **MargDarshak**.
Ingests validated Edge AI urban sensing events (API Contract v1.0.0), enforces idempotency by `event_id`, tracks active bus fleet telemetry, computes spatial multi-bus hotspots, and serves the React GIS Municipal Dashboard.

---

## 1. Architecture & Directory Structure

```text
backend/
├── app/
│   ├── api/v1/
│   │   ├── events.py       # POST /events, POST /events/batch, GET /events, GET /events/{id}
│   │   ├── devices.py      # GET /devices, POST /devices/heartbeat
│   │   └── analytics.py    # GET /analytics/traffic, /hotspots, /road-condition, /reports/*
│   ├── core/
│   │   └── config.py       # Environment-driven configuration & CORS settings
│   ├── database/
│   │   ├── models.py       # SQLAlchemy 2.0 ORM models (EventRecord, DetectionRecord, DeviceRecord)
│   │   └── session.py      # Engine lifecycle (SQLite WAL local / PostgreSQL+PostGIS production)
│   ├── schemas/
│   │   └── event.py        # Pydantic v2 schemas enforcing docs/API_CONTRACT.md v1.0.0 + extensible JSON
│   ├── services/
│   │   └── event_service.py# Idempotent ingestion, spatial Haversine clustering, CSV/JSON reports
│   └── main.py             # FastAPI application factory, CORS middleware, /health probe
├── tests/
│   └── test_backend_api.py # Comprehensive unit & endpoint test suite
└── requirements.txt
```

---

## 2. Local Setup & Running the Server

From the `margdarshak/` repository root:

```powershell
# Install dependencies (if not already installed)
pip install -r backend/requirements.txt

# Start the FastAPI server on http://localhost:8000
$env:PYTHONPATH="backend"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

Interactive OpenAPI / Swagger documentation is available automatically at:
- Swagger UI: `http://localhost:8000/docs`
- Health Probe: `http://localhost:8000/health`

---

## 3. Environment Configuration

| Variable | Default | Description |
|---|---|---|
| `DATABASE_URL` | `sqlite:///.../margdarshak_backend.db` | SQLAlchemy database URL. Set to `postgresql+psycopg2://user:pass@host:5432/margdarshak` for PostgreSQL/PostGIS. |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000` | Comma-separated allowed Frontend origins. |
| `HOTSPOT_CLUSTER_RADIUS_M` | `25.0` | Spatial clustering radius (meters) for multi-bus hazard grouping. |
| `MAX_BATCH_SIZE` | `500` | Maximum events accepted in a single `POST /api/v1/events/batch` request. |

---

## 4. API Endpoints Summary

| Method | Endpoint | Consumer | Purpose |
|---|---|---|---|
| `GET` | `/health` | System / DevOps | Service readiness and contract version check (`1.0.0`). |
| `POST` | `/api/v1/events` | Edge AI Unit | Idempotent single-event ingestion (`201 Created` new, `200 OK` duplicate, `422` rejected). |
| `POST` | `/api/v1/events/batch` | Edge AI Outbox Sync | Batch ingestion for offline synchronization with per-event status isolation. |
| `GET` | `/api/v1/events` | Frontend Dashboard | Paginated event query supporting `event_type`, `module`, `severity`, `bus_id`, `device_id`, `min_confidence`, `from_time`, `to_time`, `min_lat`, `max_lat`, `min_lon`, `max_lon`, `limit`, `offset`. |
| `GET` | `/api/v1/events/{event_id}` | Frontend Modal | Full event envelope lookup by UUID. |
| `GET` | `/api/v1/devices` | Frontend Fleet / Map | Active bus fleet health, queue depth, and latest GPS coordinates. |
| `POST` | `/api/v1/devices/heartbeat` | Edge AI Unit | Upsert live device heartbeat, pending outbox queue count, and bus GPS position. |
| `GET` | `/api/v1/analytics/traffic` | Frontend Analytics | Aggregated vehicle counts, congestion counts, pedestrian risk, and breakdown by bus/class. |
| `GET` | `/api/v1/analytics/hotspots` | Frontend GIS Map | Spatially clustered multi-bus hazard hotspots with centroid, report count, and max severity. |
| `GET` | `/api/v1/analytics/road-condition` | Frontend Analytics | Road defect and infrastructure defect breakdown by type and severity. |
| `GET` | `/api/v1/reports/summary` | Dashboard Reports | Comprehensive JSON executive municipal report. |
| `GET` | `/api/v1/reports/export.csv` | Dashboard Reports | Downloadable CSV work-order export of filtered events. |

---

## 5. Running Tests

```powershell
# Run backend unit tests
python -m unittest discover -s backend/tests -v

# Run end-to-end integration tests (Edge AI -> SQLiteOutbox -> Backend -> Frontend API)
python -m unittest discover -s tests/integration -v
```
