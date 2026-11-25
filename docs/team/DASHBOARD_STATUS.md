# Dashboard Status & Specification

**Role Owner:** Dashboard Engineer  
**Target Module:** `frontend/`  
**Last Updated:** 2026-11-25  
**Current Baseline:** Architecture & Directory Skeleton Initialized (No UI components, HTML, or package.json yet)

> **Multi-Developer Coordination:** Two developers share `frontend/`. All AI agents **must** read [`frontend/LOG.md`](../../frontend/LOG.md) before editing any file in `frontend/` and update it at the end of each session.

---

## 1. Feature Implementation Status

| Feature Area | Components / Directory | Description | Status | Integration Status |
|---|---|---|---|---|
| **GIS Map View** | `frontend/src/pages/`, `components/` | Interactive map rendering event markers, clusters, and road status | `NOT_STARTED` | No Backend API |
| **Event Live Feed** | `frontend/src/components/` | Real-time incident & defect table with severity badges | `NOT_STARTED` | No Backend API |
| **Filter Panel** | `frontend/src/components/` | Filters for event type, date/time range, confidence, severity, bus ID | `NOT_STARTED` | Standalone UI |
| **Event Details Modal** | `frontend/src/components/` | Detailed view: bounding boxes, telemetry, GPS quality, snapshot | `NOT_STARTED` | No Backend API |
| **Traffic Analytics** | `frontend/src/pages/` | Traffic density charts, vehicle category breakdown, hotspot views | `NOT_STARTED` | No Backend API |
| **Fleet / Device Status** | `frontend/src/pages/` | On-bus device list, last-seen timestamps, queue sync status | `NOT_STARTED` | No Backend API |
| **API Client Service** | `frontend/src/services/` | Centralized Axios / Fetch service layer consuming backend routes | `NOT_STARTED` | No Backend API |
| **TypeScript Types** | `frontend/src/types/` | Data contracts reflecting `docs/API_CONTRACT.md` v1.0.0 | `NOT_STARTED` | Schema aligned |

---

## 2. Required Backend Endpoints

The dashboard depends on the following endpoints specified in `docs/API_CONTRACT.md`:

| Method | Endpoint | Query Parameters | Expected Response Data | Status |
|---|---|---|---|---|
| `GET` | `/api/v1/events` | `limit`, `offset`, `event_type`, `severity`, `bus_id`, `from_time`, `to_time` | Paginated list of event envelopes | `NOT_IMPLEMENTED` |
| `GET` | `/api/v1/events/{event_id}` | Path parameter: `event_id` | Single event envelope with detections & evidence refs | `NOT_IMPLEMENTED` |
| `GET` | `/api/v1/devices` | `status` (active/offline) | List of buses, edge device IDs, last-seen, queue stats | `NOT_IMPLEMENTED` |
| `GET` | `/api/v1/analytics/traffic` | `window`, `bus_id`, `road_segment` | Aggregated vehicle counts, density estimates | `NOT_IMPLEMENTED` |
| `GET` | `/api/v1/analytics/hotspots` | `radius_m`, `min_count`, `category` | Spatial clusters with count and bounding geometry | `NOT_IMPLEMENTED` |
| `GET` | `/api/v1/analytics/road-condition` | `bbox`, `severity` | Road segments categorized by defect severity | `NOT_IMPLEMENTED` |

---

## 3. Mock Data vs. Production Integration Tracking

> **Rule:** Mock data must be explicitly flagged and encapsulated. Never present mock data as production functionality.

| Data Domain | Current Source | Mock Flag | Planned Real Source |
|---|---|---|---|
| Event Stream | None | N/A | `GET /api/v1/events` |
| Map Markers | None | N/A | PostGIS spatial queries |
| Device Health | None | N/A | `GET /api/v1/devices` |
| Evidence Snapshots | None | N/A | Object storage / MinIO URL |

---

## 4. Frontend Technology Stack & Tooling

- **Core Framework**: React 18+ with TypeScript
- **Build Tool**: Vite
- **Mapping Library**: Leaflet (`react-leaflet`) or MapLibre GL
- **State Management**: TanStack Query (React Query) for server state; Zustand for local UI filters
- **Styling**: Tailwind CSS
- **Charts / Analytics**: Recharts or Chart.js

---

## 5. Active Blockers & Next Actions

1. **Bootstrap Project**: Initialize `package.json`, Vite configuration, TypeScript configs, and Tailwind setup in `frontend/`.
2. **Type Generation**: Build `frontend/src/types/event.ts` mirroring `docs/API_CONTRACT.md`.
3. **Contract Coordination**: Submit Handoff `HO-002` to Backend role for `/api/v1/events` response format confirmation.
