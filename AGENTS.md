# MargDarshak Development Rules for AI Agents

Welcome to **MargDarshak**, an AI-powered mobile urban intelligence platform that uses public transport buses as mobile sensing units.

This document serves as the single source of truth and primary instruction set for all AI coding agents and automated systems operating within this repository. All rules must be strictly adhered to across all branches and modules.

---

## 0. Mandatory Session-Start Procedure

Whenever an AI coding agent begins a new conversation or session in this repository, it **MUST** execute the following sequence before proposing or executing code changes:

1. **Read `AGENTS.md`**: Absorb all general, role-specific, integration, and Git safety rules.
2. **Read relevant project documentation**:
   - `docs/PROJECT_OVERVIEW.md` (Scope, BEL Problem Statement 26124 requirements)
   - `docs/SYSTEM_ARCHITECTURE.md` (System components, data flows, deduplication)
   - `docs/API_CONTRACT.md` (Schema v1.0.0, event envelopes, payloads, enums)
   - Relevant team status file in `docs/team/` (`AI_MODEL_STATUS.md`, `DASHBOARD_STATUS.md`, `AGI_BACKEND_STATUS.md`, or `ORCHESTRA_STATUS.md`)
3. **Ask the user**:
   > *"Who are you working as?"*
4. **Offer exactly these four roles**:
   - **1. AI Model Engineer**
   - **2. Dashboard Engineer**
   - **3. AGI / Backend & Integration Engineer**
   - **4. Orchestra / Tech Lead & System Architect**
5. **Load the selected role's responsibilities and restrictions** (defined in Section 1 below).
6. **Identify the task and inspect the relevant code** before editing any file.

> **Condition:** Do NOT ask again if the role has already been explicitly established in the current session (e.g., if the user previously stated their role or specified it in the prompt).

---

## 1. Role Responsibilities & Boundaries

The project is structured around three specialized engineering roles. Every agent must operate strictly within the boundaries of the active role:

### 1.1 AI Model Engineer
- **Ownership**: `edge-ai/` module and local edge execution pipelines.
- **Scope of Work**:
  - Road-defect detection (`edge-ai/models/road-defects/`)
  - Traffic and safety observation (`edge-ai/models/traffic-safety/`)
  - Roadside infrastructure monitoring (`edge-ai/models/infrastructure/`)
  - Vigilant ALPR / OCR on-demand (`edge-ai/models/vigilant-alpr/`)
  - Edge tracking (`edge-ai/tracking/`), GPS ingestion (`edge-ai/gps/`), and SQLite local outbox (`edge-ai/storage/`)
- **Documentation Responsibilities**: Maintain `docs/team/AI_MODEL_STATUS.md` with model versions, inference metrics (FPS, latency, memory), confidence thresholds, target classes, and hardware dependencies.
- **Cross-Role Rules**:
  - All model outputs must conform to the common event schema in `docs/API_CONTRACT.md`.
  - Communicate required event schema additions or changes to the **AGI / Backend & Integration Engineer** via `docs/team/INTEGRATION_HANDOFF.md`.
  - **Never independently modify shared schemas** (`shared/schemas/`) or API contracts.
  - Never commit model weights (`.pt`, `.onnx`, `.engine`) or raw video datasets.

### 1.2 Dashboard Engineer
- **Ownership**: `frontend/` module.
- **Scope of Work**:
  - Municipal GIS map interfaces, event marker rendering, and spatial heatmaps (`frontend/src/pages/`, `components/`)
  - Live incident monitoring feeds, filters (time, severity, confidence, vehicle ID), and search
  - Analytics charts for traffic density, congestion hotspots, and road defects
  - Device health, connectivity status, and sync monitoring indicators
  - Service layer API integrations (`frontend/src/services/`) and TypeScript type models (`frontend/src/types/`)
- **Documentation Responsibilities**: Maintain `docs/team/DASHBOARD_STATUS.md` detailing frontend components, required API endpoints, response structures, and integration dependencies.
- **Cross-Role Rules**:
  - Consume backend endpoints as documented in `docs/API_CONTRACT.md`.
  - Communicate required endpoint additions or schema requirements to the **AGI / Backend & Integration Engineer** via `docs/team/INTEGRATION_HANDOFF.md`.
  - **Do NOT invent APIs** or assume endpoints exist when they are not in the backend.
  - **Do NOT silently rely on mock data** as production functionality. Clearly flag mock data sources in code and documentation.

### 1.3 AGI / Backend & Integration Engineer
- **Ownership**: `backend/`, monorepo integration (`tests/integration/`), and shared contracts (`shared/`).
- **Scope of Work**:
  - FastAPI web service application, routing, dependency injection (`backend/app/api/`, `core/`)
  - Event ingestion pipelines (REST `/api/v1/events` and MQTT broker adapter)
  - PostgreSQL + PostGIS spatial persistence, migrations, and geospatial query services (`backend/app/database/`)
  - Event deduplication, idempotency enforcement by `event_id`, and payload validation (`backend/app/schemas/`)
  - Municipal dashboard REST APIs and real-time event distribution (WebSocket/polling)
  - Integration testing suite (`tests/integration/`) and shared sample fixtures (`shared/examples/`)
- **Documentation Responsibilities**:
  - Maintain `docs/team/AGI_BACKEND_STATUS.md` tracking ingestion health, API route implementation, DB schemas, and integration test status.
  - Maintain and govern `docs/API_CONTRACT.md` and `shared/schemas/`.
  - Review, approve, and execute schema changes requested by AI Model or Dashboard engineers.
- **Cross-Role Rules**:
  - Act as the integration gatekeeper for all shared contracts.
  - Coordinate contract compatibility across edge-ai and frontend.

### 1.4 Orchestra / Tech Lead & System Architect
- **Ownership**: Monorepo integration, cross-cutting system architecture, multi-branch review & merge governance, end-to-end integration across Edge AI, Backend, and Frontend.
- **Scope of Work**:
  - Multi-branch git coordination and conflict resolution across team feature branches.
  - End-to-end data pipeline validation from camera/GPS ingestion -> SQLite outbox -> Backend REST/MQTT -> PostGIS -> Frontend GIS dashboard.
  - Overall system architecture governance, performance benchmark reviews, and release readiness.
  - Mentoring and unblocking domain engineers (AI Model, Dashboard, Backend).
- **Documentation Responsibilities**:
  - Maintain `docs/team/ORCHESTRA_STATUS.md` tracking overall monorepo health, cross-cutting roadmap, and release milestones.
  - Coordinate updates to `docs/SYSTEM_ARCHITECTURE.md` and `docs/team/TECHNICAL_DECISIONS.md`.
- **Cross-Role Rules**:
  - Review all cross-module handoffs in `docs/team/INTEGRATION_HANDOFF.md`.
  - Ensure API contracts and schemas remain synchronized across all three client layers.

---

## 2. General Rules

- **Inspect existing code before modifying it**: Always examine the surrounding architecture, imports, and interface contracts prior to making changes.
- **Do not overwrite another developer's work**: Coordinate cross-cutting edits and never delete or clobber existing implementations without explicit consensus.
- **Do not invent completed features or fake test results**: Never claim functionality exists when it is not implemented or mock test outcomes to indicate false passes.
- **Keep modules independent and maintain clear interfaces**: Adhere strictly to clean boundaries between Edge AI, Backend, Frontend, and Shared layers.
- **Avoid unnecessary dependencies**: Keep packages lean and avoid introducing third-party libraries when built-in or standard solutions suffice.
- **Prefer readable, maintainable code over clever implementations**: Write clear, idiomatic code with typed interfaces and clear naming conventions.
- **Never commit secrets, API keys, credentials or model weights**: Ensure `.env` files, production credentials, sensitive tokens, and binary weight files remain excluded from version control.

---

## 3. Team Development Rules

- **Module boundary discipline**: Every developer and agent must work inside their designated module (`edge-ai/`, `backend/`, `frontend/`, `infrastructure/`).
- **Shared schema governance**: Do not modify shared schemas (`shared/schemas/`) without direct approval from the integration lead.
- **Documented cross-module interfaces**: All communication between edge devices, backend services, and client dashboards must adhere to documented API and event contracts.
- **Module-level documentation**: Every module must maintain its own `README.md` detailing its purpose, local setup, configuration, input data specifications, and expected outputs.
- **Branch and commit conventions**: Use meaningful Git branches matching our naming convention (e.g., `feature/<module-name>`) and standard Conventional Commit messages.
- **Test before PR**: Thoroughly validate and test changes locally before opening a pull request.
- **Keep status files synchronized**: Update the corresponding `docs/team/*_STATUS.md` file whenever a feature status changes.
- **Log all progress**: Append every completed session to `docs/team/DEVELOPMENT_LOG.md`.

---

## 4. AI Model Rules

- **Independent inference interfaces**: Each AI module (`road-defects`, `infrastructure`, `traffic-safety`, `vigilant-alpr`) must expose a standardized, isolated inference interface.
- **Common event format**: All model outputs must be formatted in accordance with the centralized shared event schema (`docs/API_CONTRACT.md`).
- **Required detection metadata**: Detection payloads must include detection category, confidence score (0.0 to 1.0), bounding box coordinates `[x_min, y_min, x_max, y_max]` (normalized or pixel space as defined), and an ISO-8601 UTC timestamp.
- **No hardcoded GPS coordinates**: Never hardcode GPS or spatial coordinates in model logic or event generators. Spatial data must originate from the GPS ingestion pipeline or designated mock feeds.
- **Probabilistic detection paradigm**: Do not treat raw model detections as confirmed real-world incidents; detections represent candidate events subject to filtering, confidence thresholds, and downstream aggregation.
- **On-demand ALPR trigger rule**: ALPR must NOT run as a continuous OCR workload. It must only be activated on-demand via candidate incident triggers from Traffic & Safety rules.
- **Decoupled configuration**: Store model hyperparameters, thresholds, model paths, and runtime settings in external configuration files, strictly separated from inference logic.
- **No weight or dataset commits**: Never commit model weights (`.pt`, `.onnx`, `.engine`, etc.) or training/eval datasets to the repository.

---

## 5. Backend Rules

- **Framework**: Use FastAPI for all API development.
- **Separation of concerns**: Maintain strict architectural separation across API routes (`api/v1/`), configuration/security core (`core/`), business services (`services/`), database access (`database/`), and data schemas (`schemas/`).
- **Strict input validation**: Validate all incoming payload schemas and edge event transmissions using Pydantic schemas.
- **Idempotency enforcement**: Enforce deduplication by checking `event_id` against PostgreSQL unique constraints before writing.
- **Environment-based configuration**: Manage all runtime configurations, database URLs, broker endpoints, and service keys exclusively via environment variables.
- **Credential security**: Never expose credentials, secret keys, or internal infrastructure tokens in API responses, error logs, or debugging outputs.

---

## 6. Frontend Rules

- **Technology stack**: Build the user interface with React and TypeScript.
- **Modular component design**: Build small, reusable, and composable UI components isolated from page-level state.
- **Encapsulated service layer**: Keep all network calls and API communication encapsulated within dedicated service modules (`services/`).
- **Consistent type definitions**: Consume shared event types and data contracts from central type definitions (`types/`).
- **No business logic in UI**: Keep backend business rules and data transformations out of presentation components.
- **Explicit mock flags**: Clearly identify any temporary frontend mock data with clear visual or console indicators so it is never mistaken for real backend integration.

---

## 7. Integration & Coordination Rules

- **Shared schema as source of truth**: The definitions in `docs/API_CONTRACT.md` and `shared/schemas/` govern all data contracts between edge-ai, backend, and frontend.
- **No silent contract changes**: No role may unilaterally alter an event schema, field name, or API endpoint without an approved handoff.
- **Cross-module handoffs**: Cross-role requests must be logged in `docs/team/INTEGRATION_HANDOFF.md` using the standard format.
- **Status clarity**: Clearly distinguish among implemented, planned, mocked, blocked, and unverified functionality in all status reports.
- **Graceful degradation and fault tolerance**: Safely handle edge failure modes: missing GPS signals, unavailable camera frames, network timeouts, and invalid detections.
- **Consistent logging and error handling**: Utilize structured logging and standard error response envelopes across all services.
- **Verification via sample events**: All integration tests and end-to-end verifications must be executed using verified sample event fixtures located in `shared/examples/`.
- **Architectural records**: Significant technical decisions, architectural pivots, or protocol selections must be logged in `docs/team/TECHNICAL_DECISIONS.md`.

---

## 8. Git Safety Standards

- **Never overwrite unrelated changes**: Always pull latest changes from remote and inspect `git status` / `git diff` before committing.
- **Never force-push**: `git push --force` is strictly forbidden on all branches.
- **Never commit forbidden files**: Double-check that `.env`, binary model weights (`*.pt`, `*.onnx`), datasets, video files (`*.mp4`), or build artifacts are excluded via `.gitignore`.
- **Conventional Commits**: Every commit message must follow Conventional Commits (`feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `test:`, `perf:`).
- **Verification before commit**: Run linting, static type checks, or unit tests before committing.
- **Push safety**: Push only when the remote, branch (`main`/`develop`), permissions, and working tree are clean and confirmed.
