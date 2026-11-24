# Contributing to MargDarshak

Thank you for contributing to **MargDarshak**, the AI-powered mobile urban intelligence platform. To maintain architectural consistency, safety, and velocity across our multi-module monorepo, all contributors and coding agents must follow these guidelines.

---

## 1. Branch Naming Convention

All work must occur on dedicated branches branching off `develop`. Direct pushes to `main` and `develop` are prohibited.

### Branch Structure

- `main` - Stable, production-ready release branch.
- `develop` - Primary active development and integration branch.

### Feature Branches

Use the following branch prefixes and suggested names:

- `feature/road-defects` - Road defect detection models and pipelines (potholes, cracks, surface anomalies).
- `feature/infrastructure` - Urban infrastructure monitoring (signage, road markings, street lighting).
- `feature/traffic-safety` - Traffic safety analysis (lane discipline, reckless driving, hazard recognition).
- `feature/vigilant-alpr` - Automated License Plate Recognition and vehicle monitoring.
- `feature/backend` - FastAPI core application, API endpoints, services, and database integration.
- `feature/frontend` - React + TypeScript municipal dashboard, live monitoring map, and analytics.

### General Pattern

- Features: `feature/<module-name>-<short-description>`
- Bugfixes: `bugfix/<module-name>-<issue-description>`
- Hotfixes: `hotfix/<patch-description>`
- Chores / Infra: `chore/<description>`

---

## 2. Commit Message Convention

We follow the **Conventional Commits** specification (`<type>(<scope>): <short description>`):

### Allowed Types

- `feat`: A new feature or capability.
- `fix`: A bug fix.
- `docs`: Documentation changes only.
- `refactor`: Code change that neither fixes a bug nor adds a feature.
- `test`: Adding missing tests or correcting existing tests.
- `chore`: Maintenance tasks, dependency updates, or configuration adjustments.
- `perf`: Code changes that improve performance.

### Example Commit Messages

- `feat(edge-ai): add inference pipeline interface for road defect detection`
- `fix(backend): correct timestamp parsing in event ingestion route`
- `docs(agents): update integration schema rules in AGENTS.md`
- `test(shared): add validation tests for common event payload`

---

## 3. Pull Request Procedure

1. **Synchronize**: Rebase or merge the latest changes from `develop` into your feature branch.
2. **Local Verification**: Ensure all linting, static type checks, and unit tests pass locally.
3. **PR Description**: Open a PR targeting `develop` with a clear description detailing:
   - The purpose of the changes.
   - Modules affected.
   - Verification steps performed.
   - Any schema changes or dependency additions.
4. **Automated Checks**: Verify that all CI checks (linting, tests, build) succeed.
5. **Review & Merge**: Obtain required approvals before squash-merging into `develop`.

---

## 4. Module Ownership

To prevent merge conflicts and preserve modularity:

| Module | Scope | Ownership Focus |
|---|---|---|
| `edge-ai/` | Edge AI pipeline, model wrappers, tracking, GPS ingestion, local storage | Edge AI & Computer Vision Leads |
| `backend/` | FastAPI service, database operations, event ingestion, API endpoints | Backend & Cloud Leads |
| `frontend/` | React + TypeScript web application, visualizations, maps, analytics | Frontend & UI/UX Leads |
| `shared/` | Data schemas, constants, and sample event fixtures | Monorepo Integration Lead |
| `infrastructure/` | Containerization, deployment configs, orchestration | DevOps & Infrastructure Leads |
| `tests/` | End-to-end integration tests | QA & Integration Leads |

---

## 5. Code Review Requirements

- Every pull request requires at least **one approved review** from a code owner of the affected module.
- Pull requests modifying `shared/` contracts require an explicit review and approval from the **Integration Lead**.
- Reviewers must verify:
  - Strict compliance with `AGENTS.md`.
  - No committed credentials, sensitive tokens, or model weight files.
  - Test coverage for new logic.
  - Clean separation of concerns.

---

## 6. Testing Requirements

- **Unit Tests**: Every module must contain unit tests verifying isolated functionality (`edge-ai/tests/`, `backend/tests/`).
- **Integration Tests**: Cross-module integration tests in `tests/integration/` must validate the flow using sample event data from `shared/examples/`.
- **Fault Handling Tests**: Tests must cover edge scenarios including missing GPS coordinates, dropped video frames, and malformed event payloads.
- **Zero Regressions**: No PR will be merged with failing tests.

---

## 7. Rules for Changing Shared Interfaces

The shared event schema (`shared/schemas/`) is the central contract of the MargDarshak platform:

1. **RFC First**: Propose schema modifications before writing implementation code.
2. **Approval Required**: Changes require explicit approval from Edge AI, Backend, and Integration leads.
3. **Backward Compatibility**: New fields must be optional or provide defaults to avoid breaking existing edge nodes or backend consumers.
4. **Update Shared Artifacts**: Any schema modification must be accompanied by updated JSON schemas in `shared/schemas/`, corresponding examples in `shared/examples/`, and type definitions in `frontend/src/types/` and `backend/app/schemas/`.
