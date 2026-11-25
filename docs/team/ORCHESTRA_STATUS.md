# Orchestra / Tech Lead Status & Monorepo Health

**Role Owner:** Orchestra / Tech Lead & System Architect  
**Scope:** Monorepo System Architecture, Cross-Module Integration, Release Governance  
**Last Updated:** 2026-11-25  

---

## 1. Monorepo Integration Status

| Domain | Branch / Lead | Ownership | Current Status | Next Critical Milestone / Blocker |
|---|---|---|---|---|
| **Edge AI** | `origin/jeet` (merged to `main`) | `edge-ai/` | **Milestones 1-3.2 + Outbox Sync Worker Complete** (Geometry, types, builder, validator, rules/cooldown, SQLite outbox, `OutboxSyncWorker`, GPS reader, YOLO wrapper, ByteTrack, Traffic & Safety detector) | Connect USB smartphone camera + live GPS reader and implement Road Defect, Infrastructure, and ALPR detectors |
| **Dashboard (GIS Engine)** | `origin/kshitij` (merged to `main`) | `frontend/src/` | **Real Leaflet GIS Map Implemented** (`OperationsMap`, `AnalyticsMap`, `FleetMap`, `DashboardMapPanel`, `EventMarkersLayer`, `LiveBusLayer`, `FilterPanel`, `EventDetailsModal`) | **Handoff `HO-004` (P0)**: Must be embedded into Vansh's `frontend/projectbroad/` dashboard pages to replace the fake static SVG `CityMap` |
| **Dashboard (UI Shell)** | `origin/vansh` (merged to `main`) | `frontend/projectbroad/` | **6-Page UI Shell Built, Needs Bug/Fake-Data Fixes (`HO-004`)** (Work orders, Fleet bus edit/delete, Road health score, and Reports CRUD connected to Backend, but static SVG map, hardcoded arrays, dead buttons, and 2.38 MB image lag remain) | **Handoff `HO-004` (P0)**: Replace fake SVG map with real Leaflet GIS map, remove hardcoded fake arrays, wire dead buttons, and optimize assets |
| **Backend & Integration** | `main` | `backend/`, `shared/`, `tests/integration/` | **100% Complete & Verified (16/16 Tests Passing)** (`POST/GET/PATCH /events`, `POST /events/batch`, `GET/POST/PATCH/DELETE /devices`, `GET/POST/PATCH/DELETE /work-orders`, `GET /analytics/*` with 0-100 Health Score, `GET/POST/DELETE /reports`, `/reports/summary`, `/reports/export.csv`) | Ready for live Edge AI ingestion and full Frontend consumption |

---

## 2. Active Tech Lead Audit Findings (`HO-004`)

1. **Missing Real GIS Map in `frontend/projectbroad/`**:
   - Kshitij built the real interactive Leaflet + OpenStreetMap GIS maps inside `frontend/src/` (Vite + React 18), while Vansh built a separate Next.js 16 app inside `frontend/projectbroad/` using a static hardcoded SVG drawing (`CityMap` in `dashboard.tsx`).
   - Logged in `frontend/LOG.md` (Section 4.1), `docs/team/DASHBOARD_STATUS.md`, and `docs/team/INTEGRATION_HANDOFF.md` (`HO-004`) so the Dashboard Engineers unify the app and embed the real Leaflet GIS maps.
2. **Hardcoded Data, Dead Buttons & UI Lag in `frontend/projectbroad/`**:
   - Cataloged all hardcoded arrays (`metrics`, `defects`, `defectTypes`, `summaryRows`, `corridors`, `chartPoints`, `initialReports`, `workOrders`), 6 dead buttons in `Actionable Insights`, incomplete 1-line CSV download in `ReportsPage`, and the 2.38 MB uncompressed `road-pothole.png` causing modal lag.
