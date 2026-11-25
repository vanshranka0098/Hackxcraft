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
- **Current Implementation**: Implemented in `edge-ai/storage/outbox.py` and bridged to Backend via `edge-ai/storage/sync_worker.py`.
- **Required Implementation**: AI Model Engineer implements SQLite outbox table (`events_outbox`) tracking `event_id`, `payload`, `state` (`pending`, `in_flight`, `acknowledged`), and retry timestamps.
- **API/Event Contract Requirements**: `event_id` reuse on retries as specified in `docs/API_CONTRACT.md` Section 10.
- **Dependencies**: None.
- **Acceptance Criteria**:
  - [x] SQLite outbox schema documented in `docs/team/AI_MODEL_STATUS.md`.
  - [x] Sync worker retains `event_id` across retries.
  - [x] Acknowledgement transition tested with mock responses.
- **Status**: COMPLETED
