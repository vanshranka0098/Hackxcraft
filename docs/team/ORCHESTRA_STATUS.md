# Orchestra / Tech Lead Status & Monorepo Health

**Role Owner:** Orchestra / Tech Lead & System Architect  
**Scope:** Monorepo System Architecture, Cross-Module Integration, Release Governance  
**Last Updated:** 2026-11-25  

---

## 1. Monorepo Integration Status

| Domain | Branch / Lead | Ownership | Current Status | Next Critical Milestone |
|---|---|---|---|---|
| **Edge AI** | `origin/jeet` (merged to `main`) | `edge-ai/` | **Milestones 1-3.2 + Outbox Sync Worker Complete** (Geometry, types, builder, validator, rules/cooldown, SQLite outbox, `OutboxSyncWorker`, GPS reader, YOLO wrapper, ByteTrack, Traffic & Safety detector) | Connect USB smartphone camera + live GPS reader and remaining domain detectors |
| **Dashboard** | `origin/kshitij` (merged to `main`) | `frontend/` | **Connected to Live Backend API** (`frontend/src/services/api.ts` targets `http://localhost:8000/api/v1` by default with automatic graceful fallback to mock data if offline) | Optional UI buttons for CSV/JSON municipal report export |
| **Backend & Integration** | `main` | `backend/`, `shared/`, `tests/integration/` | **Complete & Verified (13/13 Tests Passing)** (`POST /events`, `POST /events/batch`, `GET /events`, `GET /events/{id}`, `GET /devices`, `POST /devices/heartbeat`, `GET /analytics/*`, `GET /reports/*`, 4 golden fixtures in `shared/examples/`) | Optional WebSocket push & evidence image upload endpoint |
| **Orchestra / Release** | Tech Lead (`main`) | Monorepo root | **End-to-End Pipeline Integrated & Verified** (`test_e2e_pipeline.py` verifies `Detection -> EventRuleEngine -> SQLiteOutbox -> OutboxSyncWorker -> FastAPI Backend -> Frontend API`) | Live USB phone camera & GPS hardware test |

---

## 2. Key Architecture Protocols

- **Edge AI -> Backend Protocol**:
  - Protocol: HTTPS `POST /api/v1/events` (with `Idempotency-Key: <event_id>`) and `POST /api/v1/events/batch`
  - Heartbeat: HTTPS `POST /api/v1/devices/heartbeat` (reporting `pending_queue_count` and live GPS coordinates)
  - Format: API Contract v1.0.0 Event Envelope (`schema_version: "1.0.0"`, forward-compatible with `1.x.y` and extensible `attributes` / custom payload metadata)
  - Offline Safety: Edge stores events locally in WAL SQLite (`edge-ai/storage/outbox.py`), `OutboxSyncWorker` syncs upon network availability, marks `acknowledged`, or schedules exponential retry backoff.
- **Backend -> Frontend Protocol**:
  - Protocol: HTTPS REST (`GET /api/v1/events`, `GET /api/v1/events/{id}`, `GET /api/v1/devices`, `GET /api/v1/analytics/traffic`, `GET /api/v1/analytics/hotspots`, `GET /api/v1/analytics/road-condition`, `GET /api/v1/reports/summary`, `GET /api/v1/reports/export.csv`)
  - Fault Tolerance: Frontend requests live Backend endpoints by default and smoothly falls back to mock fixtures with a console warning if the backend server is unreachable.
