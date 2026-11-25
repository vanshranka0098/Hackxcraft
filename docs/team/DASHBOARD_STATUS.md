# Dashboard Status & Specification

**Role Owner:** Dashboard Engineer  
**Target Module:** `frontend/`  
**Last Updated:** 2026-11-25  
**Current Baseline:** Vite + React 18 + TypeScript + Tailwind CSS bootstrapped (`npm run build` passing, running in flagged `IS_MOCK_MODE`)

> **Multi-Developer Coordination:** Two developers share `frontend/`. All AI agents **must** read [`frontend/LOG.md`](../../frontend/LOG.md) before editing any file in `frontend/` and update it at the end of each session.

---

## 1. Feature Implementation Status

| Feature Area | Components / Directory | Description | Status | Integration Status |
|---|---|---|---|---|
| **GIS Map View** | `frontend/src/components/map/`, `MapPage.tsx` | Modular Leaflet map with clustering, module layers, severity colors, live sync, and bus/camera layer | `IMPLEMENTED` | Mock Data Flagged |
| **Event Live Feed** | `frontend/src/components/feed/EventFeedList.tsx` | Live event feed synced with map selection and GPS-unavailable badges | `IMPLEMENTED` | Mock Data Flagged |
| **Filter Panel** | `frontend/src/components/filters/FilterPanel.tsx`, `useFilterStore.ts` | Filters for event type, date/time range, confidence, severity, bus ID | `IMPLEMENTED` | Standalone UI |
| **Event Details Modal** | `frontend/src/components/events/EventDetailsModal.tsx` | Detailed view: bounding boxes, telemetry, GPS quality, privacy, evidence | `IMPLEMENTED` | Mock Data Flagged |
| **Traffic Analytics** | `frontend/src/components/charts/TrafficAnalyticsPanel.tsx` | Recharts module breakdown & severity counts (`AnalyticsMap` in `AnalyticsPage`) | `IMPLEMENTED` | Mock Data Flagged |
| **Fleet / Device Status** | `frontend/src/components/devices/FleetStatusPanel.tsx` | On-bus device list, last-seen timestamps, queue sync status (`FleetMap` in `DevicesPage`) | `IMPLEMENTED` | Mock Data Flagged |
| **API Client Service** | `frontend/src/services/api.ts` | Centralized Fetch service layer with `IS_MOCK_MODE` flag | `IMPLEMENTED` | Mock Data Flagged |
| **TypeScript Types** | `frontend/src/types/event.ts` | Data contracts reflecting `docs/API_CONTRACT.md` v1.0.0 | `IMPLEMENTED` | Schema aligned |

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
