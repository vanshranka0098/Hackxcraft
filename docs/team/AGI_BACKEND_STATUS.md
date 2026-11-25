# AGI / Backend & Integration Status

**Role Owner:** AGI / Backend & Integration Engineer  
**Target Modules:** `backend/`, `shared/`, `tests/integration/`  
**Last Updated:** 2026-11-25  
**Current Baseline:** Architecture & Skeleton Initialized (`backend/app/main.py` stub, empty schema/database directories)

---

## 1. Backend Service Implementation Status

| Component | Path | Description | Status | Notes |
|---|---|---|---|---|
| **FastAPI Core App** | `backend/app/main.py` | Application factory, middleware (CORS, logging), lifespan handlers | `STUB` | Returns `None` placeholder |
| **REST Ingestion API** | `backend/app/api/v1/events.py` | `POST /api/v1/events` single & batch ingestion | `NOT_STARTED` | API Contract v1.0.0 |
| **MQTT Ingestion Worker** | `backend/app/services/mqtt.py` | Consumer for `margdarshak/v1/devices/+/events`, QoS 1 ACK | `NOT_STARTED` | Paho / asyncio-mqtt |
| **Idempotency Service** | `backend/app/services/events.py` | Deduplication by `event_id`, status tracking | `NOT_STARTED` | PostgreSQL unique key |
| **Database Models** | `backend/app/database/models.py` | SQLAlchemy / SQLModel ORM models with GeoAlchemy2 PostGIS types | `NOT_STARTED` | Requires PostgreSQL + PostGIS |
| **Database Migrations** | `backend/migrations/` | Alembic migration scripts | `NOT_STARTED` | Pending models |
| **Pydantic Schemas** | `backend/app/schemas/event.py` | Strict validation of v1.0.0 event envelope & payloads | `NOT_STARTED` | Source of truth |
| **Dashboard Query APIs** | `backend/app/api/v1/` | Endpoints for events, devices, traffic & road condition analytics | `NOT_STARTED` | Pending DB queries |
| **Integration Test Suite** | `tests/integration/` | End-to-end ingestion, deduplication, and query tests | `STUB` | Package markers only |

---

## 2. Central Contracts & Shared Schemas Governance

- **API Contract Version**: `1.0.0` (Documented in `docs/API_CONTRACT.md`)
- **Shared Schemas Directory**: `shared/schemas/`
- **Sample Event Fixtures**: `shared/examples/`
- **Governance Rule**: All changes to field names, allowed values, or enum types require an approved handoff (`docs/team/INTEGRATION_HANDOFF.md`) before implementation.

---

## 3. Database Schema Blueprint (Planned)

The PostgreSQL + PostGIS database will store:

```sql
-- Target tables (planned):
-- 1. devices: device_id (PK), bus_id, registered_at, last_seen_at, status
-- 2. events: event_id (PK UUID), event_type, event_time, device_id (FK), 
--            location (GEOMETRY(Point, 4326)), accuracy_m, speed_kmh, heading_deg,
--            severity, confidence, attributes (JSONB), evidence (JSONB), privacy (JSONB),
--            received_at
-- 3. detections: detection_id (PK), event_id (FK), class_name, confidence,
--                bbox (JSONB), track_id
-- 4. event_clusters: cluster_id (PK), event_type, centroid (GEOMETRY(Point, 4326)),
--                     report_count, first_reported_at, last_reported_at
```

---

## 4. Integration Test Plan

1. **Schema Validation Test**: Validate compliant vs non-compliant event JSON payloads against Pydantic schemas.
2. **Deduplication / Idempotency Test**: Post the same `event_id` twice; assert first call returns `duplicate: false` and second returns `duplicate: true` with zero duplicate DB rows.
3. **Spatial Query Test**: Insert events with known coordinates; query with bounding box and verify spatial containment.
4. **Offline Batch Ingestion Test**: Ingest a batch of 50 offline-queued events; assert individual pass/fail results.

---

## 5. Active Blockers & Next Actions

1. **Bootstrap FastAPI App**: Implement `backend/app/main.py` with CORS, health check endpoint (`/health`), and Pydantic event schema validation.
2. **Sample Event Fixture**: Commit a valid sample event fixture in `shared/examples/pothole_event.json`.
3. **Database Environment**: Provide a local Docker Compose file for PostgreSQL 16 + PostGIS 3.4.
4. **Handoff Coordination**: Review Handoffs `HO-001` (Edge AI) and `HO-002` (Frontend).
