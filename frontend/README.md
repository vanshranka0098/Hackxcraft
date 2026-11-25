# MargDarshak — Frontend Dashboard (`frontend/`)

Municipal GIS dashboard for the **MargDarshak** AI-powered mobile urban intelligence platform. Built with **React 18**, **TypeScript**, **Vite**, and **Tailwind CSS** to visualize road defects, traffic analytics, roadside infrastructure alerts, and fleet device health.

> **Multi-Developer & AI Agent Log:** Read [`frontend/LOG.md`](./LOG.md) and [`docs/team/DASHBOARD_STATUS.md`](../docs/team/DASHBOARD_STATUS.md) before editing any file in `frontend/`.

---

## 1. Local Setup

### Prerequisites
- Node.js 18+ (tested with Node `v24.19.0`) and `npm`

### Commands
```bash
cd frontend
npm install
npm run dev       # Start Vite dev server at http://localhost:5173
npm run lint      # TypeScript type-check (tsc --noEmit)
npm run build     # Type-check and build production bundle to dist/
npm run preview   # Preview production build locally
```

---

## 2. Configuration (`.env`)

Environment variables follow the root [`.env.example`](../.env.example):

| Variable | Default | Description |
|---|---|---|
| `VITE_API_BASE_URL` | `http://localhost:8000/api/v1` | FastAPI backend base URL |
| `VITE_USE_MOCK_DATA` | `true` (anything except `'false'`) | Runs in flagged `MOCK DATA MODE` using `MOCK_EVENTS` / `MOCK_DEVICES` in `src/services/api.ts`; set to `false` once backend routes are live |

---

## 3. Directory Structure

```text
frontend/
├── LOG.md                         # Active work ownership, conflict-prevention rules & push log
├── README.md                      # Module documentation (this file)
├── package.json
├── vite.config.ts
├── tsconfig.json
└── src/
    ├── config/mapFeatures.ts      # Feature flags (MAP_FEATURES) & page map presets (MAP_PRESETS)
    ├── types/event.ts             # TypeScript contracts matching docs/API_CONTRACT.md v1.0.0
    ├── services/api.ts            # Encapsulated API client + flagged mock fixtures
    ├── hooks/
    │   ├── useFilterStore.ts      # Zustand filter store
    │   └── useLiveEvents.ts       # Polling hooks (useLiveEvents, useLiveDevices)
    ├── layouts/DashboardLayout.tsx
    ├── maps/                      # Page-specific maps (OperationsMap, AnalyticsMap, FleetMap)
    ├── pages/                     # Route pages (MapPage, AnalyticsPage, DevicesPage)
    └── components/
        ├── index.ts               # Unified barrel export for all integrable widgets
        ├── map/                   # Core Leaflet building blocks & DashboardMapPanel
        ├── filters/FilterPanel.tsx
        ├── feed/EventFeedList.tsx
        ├── events/EventDetailsModal.tsx
        ├── charts/TrafficAnalyticsPanel.tsx
        └── devices/FleetStatusPanel.tsx
```

---

## 4. Input Data & Expected Outputs

- **Inputs (API Contract v1.0.0)**: Consumes `EventEnvelope` and `DeviceSummary` JSON payloads defined in [`docs/API_CONTRACT.md`](../docs/API_CONTRACT.md) via `GET /api/v1/events`, `GET /api/v1/events/{event_id}`, and `GET /api/v1/devices` (with `GET /api/v1/analytics/*` planned).
- **Outputs (UI)**: Interactive OpenStreetMap/Leaflet GIS maps (`OperationsMap`, `AnalyticsMap`, `FleetMap`), filterable event feeds, event inspection modal, module/severity analytics charts, and fleet health tables. Currently renders flagged `MOCK DATA MODE` fixtures until backend endpoints are implemented.
