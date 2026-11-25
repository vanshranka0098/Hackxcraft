# Technical Decisions & Architectural Decision Records (ADRs)

This document records the foundational architectural decisions, technology selections, and structural choices agreed upon by the engineering team.

---

## ADR Template

```markdown
### [ADR-XXX] <Decision Title>
- **Status**: Proposed | Accepted | Superseded | Deprecated
- **Date**: YYYY-MM-DD
- **Decision Owner**: <Role Name>
- **Context**: <Problem statement and motivations>
- **Decision**: <What choice was made>
- **Consequences**:
  - **Positive**: <Benefits gained>
  - **Negative / Risks**: <Trade-offs, limitations, or maintenance costs>
- **Affected Roles**: <AI Model Engineer, Dashboard Engineer, AGI / Backend Engineer>
```

---

## Architectural Decision Records

### [ADR-001] Monorepo Structure and Technology Stack
- **Status**: Accepted
- **Date**: 2026-11-24
- **Decision Owner**: AGI / Backend & Integration Engineer
- **Context**: The MargDarshak platform spans edge computer vision, cloud backend ingestion/spatial storage, and a web dashboard. Managing separate repositories during early prototyping creates synchronization friction for data contracts and shared schemas.
- **Decision**: Maintain a single monorepo (`margdarshak/`) organized into dedicated top-level modules:
  - `edge-ai/`: Python, OpenCV, YOLO, ByteTrack, SQLite
  - `backend/`: Python, FastAPI, PostgreSQL + PostGIS (planned)
  - `frontend/`: React + TypeScript, GIS maps
  - `shared/`: JSON Schemas, constants, example payloads
  - `infrastructure/`: Docker Compose and deployment orchestration
  - `docs/`: Central system architecture, API contracts, and team coordination
- **Consequences**:
  - **Positive**: Single source of truth for contracts (`shared/` and `docs/API_CONTRACT.md`); unified CI/CD potential; easy cross-module testing.
  - **Negative / Risks**: Requires strict module boundary discipline to prevent backend code from coupling with edge code.
- **Affected Roles**: All Roles (AI Model Engineer, Dashboard Engineer, AGI / Backend Engineer)

---

### [ADR-002] Transport-Independent Event Envelope Schema (v1.0.0)
- **Status**: Accepted
- **Date**: 2026-11-24
- **Decision Owner**: AGI / Backend & Integration Engineer
- **Context**: Edge devices transmit observations over cellular connections that can switch between MQTT telemetry and HTTPS REST endpoints. If different transports expect different JSON structures, validation and parsing become bug-prone.
- **Decision**: Define a single, canonical JSON event envelope (`schema_version: "1.0.0"`) documented in `docs/API_CONTRACT.md` that is identical whether delivered via MQTT topic `margdarshak/v1/devices/{device_id}/events` or HTTP `POST /api/v1/events`.
- **Consequences**:
  - **Positive**: Edge serialization logic is written once; backend validator handles both transports with one schema; idempotency logic based on `event_id` works universally.
  - **Negative / Risks**: Envelope must accommodate varied telemetry types without excessive payload overhead.
- **Affected Roles**: AI Model Engineer, AGI / Backend Engineer

---

### [ADR-003] On-Demand Execution Policy for ALPR / OCR
- **Status**: Accepted
- **Date**: 2026-11-24
- **Decision Owner**: AI Model Engineer & AGI / Backend Engineer
- **Context**: Continuous OCR on all camera frames creates an extreme compute load on edge hardware and poses severe passenger/vehicle privacy concerns.
- **Decision**: Design the ALPR module strictly as an **on-demand** capability. It remains dormant during regular transit and is activated only when the Traffic & Safety rule engine produces an `incident.candidate` trigger (e.g., sudden deceleration, collision proxy, or severe hazard).
- **Consequences**:
  - **Positive**: Conserves edge compute/thermal budget; complies with privacy guidelines; limits optical evidence storage to actionable alerts.
  - **Negative / Risks**: Fast-moving vehicles might leave the camera frame before the trigger executes if trigger latency is too high. Frame buffers must hold short pre-trigger crops.
- **Affected Roles**: AI Model Engineer

---

### [ADR-004] Three-Role Development Workflow and Governance
- **Status**: Accepted
- **Date**: 2026-11-25
- **Decision Owner**: AGI / Backend & Integration Engineer
- **Context**: Development involves multiple AI coding agents and human engineers working concurrently. Without strict ownership boundaries, agents can overwrite other modules, fabricate fake APIs, or break shared contracts.
- **Decision**: Establish exactly three roles:
  1. **AI Model Engineer** (Owns `edge-ai/`)
  2. **Dashboard Engineer** (Owns `frontend/`)
  3. **AGI / Backend & Integration Engineer** (Owns `backend/`, `shared/`, contracts)
  Mandate a session-start role declaration in `AGENTS.md` and require all cross-module contract requests to pass through `docs/team/INTEGRATION_HANDOFF.md`.
- **Consequences**:
  - **Positive**: Prevents merge conflicts; ensures schema changes are formally vetted; enforces accurate status tracking without fabricated feature claims.
  - **Negative / Risks**: Adds documentation overhead for cross-module features.
- **Affected Roles**: All Roles
