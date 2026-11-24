# MargDarshak Development Rules for AI Agents

Welcome to **MargDarshak**, an AI-powered mobile urban intelligence platform that uses public transport buses as mobile sensing units.

This document serves as the single source of truth and primary instruction set for all AI coding agents and automated systems operating within this repository. All rules must be strictly adhered to across all branches and modules.

---

## 1. General Rules

- **Inspect existing code before modifying it**: Always examine the surrounding architecture, imports, and interface contracts prior to making changes.
- **Do not overwrite another developer's work**: Coordinate cross-cutting edits and never delete or clobber existing implementations without explicit consensus.
- **Do not invent completed features or fake test results**: Never claim functionality exists when it is not implemented or mock test outcomes to indicate false passes.
- **Keep modules independent and maintain clear interfaces**: Adhere strictly to clean boundary boundaries between Edge AI, Backend, Frontend, and Shared layers.
- **Avoid unnecessary dependencies**: Keep packages lean and avoid introducing third-party libraries when built-in or standard solutions suffice.
- **Prefer readable, maintainable code over clever implementations**: Write clear, idiomatic code with typed interfaces and clear naming conventions.
- **Never commit secrets, API keys, credentials or model weights**: Ensure `.env` files, production credentials, sensitive tokens, and binary weight files remain excluded from version control.

---

## 2. Team Development Rules

- **Module boundary discipline**: Every developer and agent must work inside their designated module (`edge-ai/`, `backend/`, `frontend/`, `infrastructure/`).
- **Shared schema governance**: Do not modify shared schemas (`shared/schemas/`) without direct approval from the integration lead.
- **Documented cross-module interfaces**: All communication between edge devices, backend services, and client dashboards must adhere to documented API and event contracts.
- **Module-level documentation**: Every module must maintain its own `README.md` detailing its purpose, local setup, configuration, input data specifications, and expected outputs.
- **Branch and commit conventions**: Use meaningful Git branches matching our naming convention (e.g., `feature/<module-name>`) and standard Conventional Commit messages.
- **Test before PR**: Thoroughly validate and test changes locally before opening a pull request.

---

## 3. AI Model Rules

- **Independent inference interfaces**: Each AI module (`road-defects`, `infrastructure`, `traffic-safety`, `vigilant-alpr`) must expose a standardized, isolated inference interface.
- **Common event format**: All model outputs must be formatted in accordance with the centralized shared event schema.
- **Required detection metadata**: Detection payloads must include detection category, confidence score (0.0 to 1.0), bounding box coordinates `[x_min, y_min, x_max, y_max]` (normalized or pixel space as defined), and an ISO-8601 UTC timestamp.
- **No hardcoded GPS coordinates**: Never hardcode GPS or spatial coordinates in model logic or event generators. Spatial data must originate from the GPS ingestion pipeline or designated mock feeds.
- **Probabilistic detection paradigm**: Do not treat raw model detections as confirmed real-world incidents; detections represent candidate events subject to filtering, confidence thresholds, and downstream aggregation.
- **Decoupled configuration**: Store model hyperparameters, thresholds, model paths, and runtime settings in external configuration files, strictly separated from inference logic.
- **No weight or dataset commits**: Never commit model weights (`.pt`, `.onnx`, `.engine`, etc.) or training/eval datasets to the repository.

---

## 4. Backend Rules

- **Framework**: Use FastAPI for all API development.
- **Separation of concerns**: Maintain strict architectural separation across API routes (`api/v1/`), configuration/security core (`core/`), business services (`services/`), database access (`database/`), and data schemas (`schemas/`).
- **Strict input validation**: Validate all incoming payload schemas and edge event transmissions using Pydantic schemas.
- **Environment-based configuration**: Manage all runtime configurations, database URLs, broker endpoints, and service keys exclusively via environment variables.
- **Credential security**: Never expose credentials, secret keys, or internal infrastructure tokens in API responses, error logs, or debugging outputs.

---

## 5. Frontend Rules

- **Technology stack**: Build the user interface with React and TypeScript.
- **Modular component design**: Build small, reusable, and composable UI components isolated from page-level state.
- **Encapsulated service layer**: Keep all network calls and API communication encapsulated within dedicated service modules (`services/`).
- **Consistent type definitions**: Consume shared event types and data contracts from central type definitions (`types/`).
- **No business logic in UI**: Keep backend business rules and data transformations out of presentation components.

---

## 6. Integration Rules

- **Shared schema as source of truth**: The definitions in `shared/schemas/` govern all data contracts between edge-ai, backend, and frontend.
- **Field name compatibility**: Avoid inconsistent naming across modules (e.g., maintain snake_case for backend/edge Python schemas and enforce consistent mappings for frontend TypeScript models).
- **Graceful degradation and fault tolerance**: Safely handle edge failure modes: missing GPS signals, unavailable camera frames, network timeouts, and invalid detections.
- **Consistent logging and error handling**: Utilize structured logging and standard error response envelopes across all services.
- **Verification via sample events**: All integration tests and end-to-end verifications must be executed using verified sample event fixtures located in `shared/examples/`.
