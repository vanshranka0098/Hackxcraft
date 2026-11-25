# Orchestra / Tech Lead Status & Monorepo Health

**Role Owner:** Orchestra / Tech Lead & System Architect  
**Scope:** Monorepo System Architecture, Cross-Module Integration, Release Governance  
**Last Updated:** 2026-11-25  

---

## 1. Monorepo Integration Status

| Domain | Branch / Lead | Ownership | Current Status | Next Critical Milestone |
|---|---|---|---|---|
| **Edge AI** | `origin/jeet` (merged to `main`) | `edge-ai/` | **Milestones 1-3.2 Complete** (Geometry, types, builder, validator, rules/cooldown, SQLite outbox, GPS reader, YOLO wrapper, ByteTrack, Traffic & Safety detector) | Road Defect detector (`road-defects/`) & sync worker to backend REST API |
| **Dashboard** | `origin/kshitij` (merged to `main`) | `frontend/` | **Complete Baseline** (Vite + React 18 + TS + Tailwind, modular Leaflet GIS maps, filter panel, event modal, feed, mock mode) | Connect live API (`VITE_USE_MOCK_DATA=false`) once backend `/events` is online |
| **Backend & Integration** | Pending implementation | `backend/`, `shared/` | **Untouched / Stubs** (Architecture & API contract defined, entrypoint stub in `main.py`) | Implement FastAPI `/api/v1/events` ingestion, PostGIS database models, deduplication, and `/api/v1/devices` |
| **Orchestra / Release** | Tech Lead (`main`) | Monorepo root | **Merged & Coordinated** (Remote branches pulled & merged into `main` locally at commit `2570795`) | Connect end-to-end flow between Edge AI outbox, Backend REST, and Frontend Dashboard |

---

## 2. Key Architecture Protocols

- **Edge AI -> Backend Protocol**:
  - Protocol: HTTPS POST `/api/v1/events` (or MQTT topic `margdarshak/events/v1/{module}`)
  - Format: API Contract v1.0.0 Event Envelope (`schema_version: "1.0.0"`, `event_id: UUIDv4`)
  - Offline Safety: Edge stores events locally in WAL SQLite (`edge-ai/storage/outbox.py`), syncs upon network availability, marks ACKed or retries with exponential backoff.
- **Backend -> Frontend Protocol**:
  - Protocol: HTTPS REST (`GET /api/v1/events`, `GET /api/v1/events/{id}`, `GET /api/v1/devices`)
  - Real-time: Polling or WebSocket (`/api/v1/ws/events`)
- **Frontend Direct Access**:
  - The frontend NEVER directly queries the bus Edge AI units. Buses are on mobile cellular networks (often behind NAT/offline). All dashboard clients connect strictly to the central Backend API.

---

## 3. Active Handoffs & Action Items

1. **Backend Kickoff (P0)**:
   - Scaffold FastAPI routers (`/api/v1/events`, `/api/v1/devices`).
   - Create Pydantic request models conforming to `docs/API_CONTRACT.md`.
   - Setup PostgreSQL/PostGIS connection with deduplication check on `event_id`.
2. **Edge AI Sync Worker (P1)**:
   - Implement HTTP sync worker in `edge-ai/storage/sync_worker.py` that reads `pending` outbox events and POSTs to Backend `/api/v1/events`.
3. **Frontend Live Integration (P1)**:
   - Toggle `VITE_USE_MOCK_DATA=false` and verify live event stream from Backend.
