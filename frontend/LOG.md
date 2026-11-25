# MargDarshak — Frontend Dashboard Log & Coordination (`frontend/LOG.md`)

Municipal GIS dashboard for the **MargDarshak** mobile urban intelligence platform. Built with **React 18+**, **TypeScript**, **Vite**, and **Tailwind CSS** to visualize road defects, traffic analytics, roadside infrastructure alerts, and fleet device health from the FastAPI backend.

> **MANDATORY FOR ALL AI AGENTS & DEVELOPERS:** Always read `frontend/LOG.md` (this file), [`docs/team/DASHBOARD_STATUS.md`](../docs/team/DASHBOARD_STATUS.md), and [`docs/team/DEVELOPMENT_LOG.md`](../docs/team/DEVELOPMENT_LOG.md) **before** making any edits in `frontend/`. Two developers share this module — follow Section 3 to avoid merge conflicts.

---

## 1. Current State (What Has Happened So Far)

- **2026-11-24**: Repository initialized with `frontend/src/` directory skeleton (`assets/`, `components/`, `hooks/`, `layouts/`, `pages/`, `services/`, `types/`, `utils/`), each containing `.gitkeep`.
- **2026-11-25**: Team governance (`AGENTS.md`, `GEMINI.md`) and [`docs/team/DASHBOARD_STATUS.md`](../docs/team/DASHBOARD_STATUS.md) created.
- **2026-11-25**: Created `frontend/LOG.md` coordination & activity log for multi-developer collaboration.
- **2026-11-25**: Bootstrapped Vite + React 18 + TypeScript + Tailwind CSS (`package.json`, `vite.config.ts`, `tsconfig.json`, `tailwind.config.js`, `src/types/event.ts`, `src/services/api.ts`, `src/hooks/useFilterStore.ts`, `src/layouts/DashboardLayout.tsx`, `src/pages/MapPage.tsx`, `src/pages/AnalyticsPage.tsx`, `src/pages/DevicesPage.tsx`). Mock data mode is explicitly flagged via `IS_MOCK_MODE` until backend APIs are live.

---

## 2. Planned Tech Stack & Structure

Defined in [`docs/team/DASHBOARD_STATUS.md`](../docs/team/DASHBOARD_STATUS.md):
- **Framework**: React 18+ with TypeScript, bundled with Vite
- **Styling**: Tailwind CSS
- **Map**: Leaflet (`react-leaflet`) or MapLibre GL
- **State**: TanStack Query (server state) + Zustand (UI/filter state)
- **Charts**: Recharts or Chart.js

```text
frontend/
├── README.md                 # This file (module guide + 2-dev coordination log)
└── src/
    ├── assets/               # Static images, icons, styles
    ├── components/           # Reusable UI components (map, feed, filters, modals)
    ├── hooks/                # Custom React hooks (queries, polling/WebSocket)
    ├── layouts/              # App shell, navigation, sidebar
    ├── pages/                # Route-level pages (GIS Map, Analytics, Fleet Status)
    ├── services/             # Encapsulated API client consuming /api/v1/*
    ├── types/                # TypeScript interfaces matching docs/API_CONTRACT.md v1.0.0
    └── utils/                # Pure formatting and helper functions
```

---

## 3. Two-Developer Coordination (Merge Conflict Prevention)

Because two people (and their AI agents) are working on `frontend/` in parallel, follow these rules strictly:

### A. Before Starting Any Task
1. **Sync first**: Run `git pull` on your base branch (`develop` or `main` as configured) and inspect `git status`.
2. **Check active claims**: Look at the **Active Work & Ownership** table below so you do not edit a file another developer is actively changing.
3. **Use separate branches**: Never commit directly to `main` or `develop`. Use descriptive branches:
   - `feature/frontend-<dev-or-feature>` (e.g., `feature/frontend-gis-map`, `feature/frontend-analytics`)
   - `bugfix/frontend-<short-issue>`

### B. File Ownership & Conflict-Free Split
Keep work separated by **feature files** and avoid concurrent edits to shared entry/config files:

| Area | Files / Directories | Rule |
|---|---|---|
| **Bootstrap & Shared Config** | `package.json`, `tsconfig.json`, `vite.config.ts`, `index.html`, `src/main.tsx`, `src/App.tsx`, `src/layouts/` | **One person bootstraps and merges first.** Once merged, both developers pull before branching feature work. Avoid editing `App.tsx` or `package.json` simultaneously. |
| **Shared Types & API Client** | `src/types/event.ts`, `src/services/api.ts` | Align on [`docs/API_CONTRACT.md`](../docs/API_CONTRACT.md). Only modify when adding new endpoints/types, and announce changes in the log below. |
| **Developer 1 (Suggested Split)** | `src/pages/MapPage.tsx`, `src/components/map/*`, `src/components/feed/*` | GIS map markers/clusters, live event feed. |
| **Developer 2 (Suggested Split)** | `src/pages/AnalyticsPage.tsx`, `src/pages/DevicesPage.tsx`, `src/components/filters/*`, `src/components/EventDetailsModal.tsx`, `src/components/charts/*` | Filter panel, event detail modal, traffic/hotspot analytics, fleet/device health. |

> **Tip for `src/App.tsx` routes & `package.json`:** If you need a new route or npm package, check if the other developer is also modifying `App.tsx` or `package.json`, merge small PRs frequently, and keep route/page components in separate files under `src/pages/` and `src/components/`.

### C. After Completing Any Session (Mandatory for Agents)
Before finishing your turn/PR:
1. Update the **Active Work & Ownership** table and **Session Activity Log** below with:
   - Who worked (Developer 1 / Developer 2), branch name, and date.
   - Files created or modified.
   - What is done vs. pending/mocked.
2. Update [`docs/team/DASHBOARD_STATUS.md`](../docs/team/DASHBOARD_STATUS.md) if any feature status changed.
3. Append a session summary to [`docs/team/DEVELOPMENT_LOG.md`](../docs/team/DEVELOPMENT_LOG.md).

> **Automated Push Logging:** Any Dashboard Engineer push (changes in `frontend/` on `kshitij`, `feature/frontend*`, or with `(frontend)` / `[dashboard]` in the commit message) automatically triggers [`.github/workflows/frontend-log.yml`](../.github/workflows/frontend-log.yml), which records the pushed commits and changed files into Section 5 below.

---

## 4. Active Work & Ownership

| Feature / Task | Owner | Branch | Files Touched | Status |
|---|---|---|---|---|
| Project Bootstrap (Vite, TS, Tailwind, `package.json`) | Kshitij | `kshitij` | `package.json`, `vite.config.ts`, `tsconfig.json`, `tailwind.config.js`, `src/App.tsx`, `src/layouts/DashboardLayout.tsx` | `DONE` |
| TypeScript Types (`src/types/event.ts`) | Kshitij | `kshitij` | `src/types/event.ts` | `DONE` |
| API Service Layer (`src/services/`) | Kshitij | `kshitij` | `src/services/api.ts` (mock mode flagged) | `DONE (MOCK)` |
| GIS Map View & Live Event Feed | Kshitij | `kshitij` | `src/config/mapFeatures.ts`, `src/hooks/useLiveEvents.ts`, `src/components/map/*`, `src/components/feed/EventFeedList.tsx`, `src/pages/MapPage.tsx` | `IMPLEMENTED (MOCK)` |
| Filter Panel & Event Details Modal | Kshitij | `kshitij` | `src/components/filters/*`, `src/components/events/*`, `src/hooks/useFilterStore.ts` | `IMPLEMENTED (MOCK)` |
| Traffic Analytics & Fleet Device Status | Kshitij | `kshitij` | `src/components/charts/*`, `src/components/devices/*`, `src/components/index.ts` | `IMPLEMENTED (MOCK)` |

---

## 5. Session Activity Log (Frontend)

### [2026-11-25] Dashboard Engineer — Issue-Type Map Pointers & Legend (`LeafletCityMap`)
- **Action**: Replaced generic dots with distinct issue-type pointers (`Road Defect`, `Waterlogging`, `Infrastructure`, `Traffic`, `Safety / Incident`, `ALPR`) with severity-colored border rings, an issue-type legend overlay, and expanded `MOCK_EVENTS` in `frontend/dashboard/lib/api.ts`.
- **Verification**: `npm run build` in `frontend/dashboard/` verified.

### [2026-11-25] Dashboard Engineer — Dynamic Data-Driven Graphs in `frontend/dashboard/`
- **Action**: Replaced all hardcoded SVG/static charts in `frontend/dashboard/` with dynamic components (`components/charts/DynamicCharts.tsx`) powered by `fetchDashboardAnalytics()` (`lib/api.ts`) and live filters (`dashboard.tsx` Defects Bar & Congestion Line charts, `road-conditions-page.tsx` Defect Donut chart, `traffic-congestion-page.tsx` Congestion Line chart). Charts load on mount, refresh every 10s, and react to city/period/filter changes.
- **Verification**: `npm run build` in `frontend/dashboard/` verified.

### [2026-11-25] Dashboard Engineer — Renamed `frontend/projectbroad/` to `frontend/dashboard/` & Integrated Leaflet GIS Maps
- **Action**: Renamed `frontend/projectbroad/` to `frontend/dashboard/` (`package.json` name `margdarshak-dashboard`) and replaced the static SVG `CityMap` in `frontend/dashboard/components/dashboard.tsx` with a real SSR-safe Leaflet + OpenStreetMap component (`components/maps/LeafletCityMap.tsx` + `components/maps/index.tsx`), backed by `lib/event-types.ts` and `lib/api.ts` (`IS_MOCK_MODE` flagged). Wired city flying (`Ahmedabad`, `Surat`, `Vadodara`), zoom-aware clustering, live buses/cameras, and per-page map variants (`operations`, `road-conditions`, `traffic-congestion`).
- **Verification**: `npm run build` in `frontend/dashboard/` verified.

### [2026-11-25 15:40 UTC] Auto-Log — Push to `vansh` by @vanshranka0098
- **Commits**:
  - `528889e | vanshranka0098 | feat(frontend): add projectbroad municipal dashboard Next.js app`
- **Frontend Files Changed**:
  - `A	frontend/projectbroad/app/fleet/page.tsx`
  - `A	frontend/projectbroad/app/globals.css`
  - `A	frontend/projectbroad/app/layout.tsx`
  - `A	frontend/projectbroad/app/page.tsx`
  - `A	frontend/projectbroad/app/reports/page.tsx`
  - `A	frontend/projectbroad/app/road-conditions/page.tsx`
  - `A	frontend/projectbroad/app/traffic-congestion/page.tsx`
  - `A	frontend/projectbroad/app/work-order/page.tsx`
  - `A	frontend/projectbroad/components/app-sidebar.tsx`
  - `A	frontend/projectbroad/components/dashboard.tsx`
  - `A	frontend/projectbroad/components/fleet/fleet-page.tsx`
  - `A	frontend/projectbroad/components/reports/reports-page.tsx`
  - `A	frontend/projectbroad/components/reports/ward-five-report.tsx`
  - `A	frontend/projectbroad/components/road-conditions/create-work-order-dialog.tsx`
  - `A	frontend/projectbroad/components/road-conditions/road-conditions-page.tsx`
  - `A	frontend/projectbroad/components/traffic-congestion/traffic-congestion-page.tsx`
  - `A	frontend/projectbroad/components/work-orders/work-order-page.tsx`
  - `A	frontend/projectbroad/components/work-orders/work-order-store.ts`
  - `A	frontend/projectbroad/next-env.d.ts`
  - `A	frontend/projectbroad/next.config.mjs`
  - `A	frontend/projectbroad/package.json`
  - `A	frontend/projectbroad/pnpm-lock.yaml`
  - `A	frontend/projectbroad/postcss.config.mjs`
  - `A	frontend/projectbroad/public/icon-dark-32x32.png`
  - `A	frontend/projectbroad/public/icon-light-32x32.png`
  - `A	frontend/projectbroad/public/icon.svg`
  - `A	frontend/projectbroad/public/images/road-pothole.png`
  - `A	frontend/projectbroad/tsconfig.json`


### [2026-11-25] Dashboard Engineer — Completed Integrable Dashboard Widget Suite (`@/components`)
- **Action**: Added `EventDetailsModal` (`src/components/events/`), `TrafficAnalyticsPanel` (`src/components/charts/`), `FleetStatusPanel` (`src/components/devices/`), and unified `@/components` barrel exports (`src/components/index.ts`). Kept `MapPage`, `AnalyticsPage`, and `DevicesPage` map-only while making every dashboard widget independently embeddable and removable.
- **Verification**: `npm run build` (`tsc -b && vite build`) succeeded.

### [2026-11-25] Dashboard Engineer — Modular `FilterPanel` Component
- **Action**: Built `src/components/filters/FilterPanel.tsx` + `index.ts` (filtering by `event_type`, `severity`, `bus_id`, `min_confidence`, `from_time`, `to_time`, with reset & active count) and wired `fromTime`/`toTime` into `useFilterStore`, `api.ts`, and `DashboardMapPanel`. Kept dashboard pages map-only so `FilterPanel` can be dropped into any page layout.
- **Verification**: `npm run build` (`tsc -b && vite build`) succeeded.

### [2026-11-25] Dashboard Engineer — Map-Only Pages Ready for Dashboard Integration
- **Action**: Simplified `MapPage.tsx`, `AnalyticsPage.tsx`, and `DevicesPage.tsx` to render only their dedicated map components (`OperationsMap`, `AnalyticsMap`, `FleetMap`), removing non-map tables/feed panels so the dashboard team can compose their own UI around the maps without conflicts.
- **Verification**: `npm run build` (`tsc -b && vite build`) succeeded.

### [2026-11-25] Dashboard Engineer — Dedicated `src/maps/` Directory
- **Action**: Created `frontend/src/maps/` (`OperationsMap.tsx`, `AnalyticsMap.tsx`, `FleetMap.tsx`, `index.ts`) and wired each dashboard page (`MapPage`, `AnalyticsPage`, `DevicesPage`) to its own dedicated map component.
- **Verification**: `npm run build` (`tsc -b && vite build`) succeeded.

### [2026-11-25] Dashboard Engineer — Page-Specific Map Presets (`operations`, `analytics`, `fleet`)
- **Action**: Added `MAP_PRESETS` in `src/config/mapFeatures.ts` and `preset` / per-prop overrides on `DashboardMapPanel` so each page renders its own tailored map (`MapPage`: full `operations`, `AnalyticsPage`: `analytics` hotspot map, `DevicesPage`: `fleet` bus/camera map).
- **Verification**: `npm run build` (`tsc -b && vite build`) succeeded.

### [2026-11-25] Dashboard Engineer — Made GIS Map Embeddable (`DashboardMapPanel`)
- **Action**: Added `DashboardMapPanel` + `src/components/map/index.ts` barrel export and `onInspectEvent` hook on `EventMarkersLayer` so any dashboard layout, Filter Panel (`useFilterStore`), or Event Details Modal can integrate directly with the map without modifying map internals.
- **Verification**: `npm run build` (`tsc -b && vite build`) succeeded.

### [2026-11-25] Dashboard Engineer — Modular GIS Map, Clustering, Live Sync & Bus/Camera Layer
- **Action**: Built modular, feature-flagged GIS map components (`MapView`, `EventMarkersLayer` with zoom-aware clustering & severity colors, `LiveBusLayer` with camera preview slot, `MapLayerControls`, `MapLegend`), `EventFeedList` with map-to-feed sync, and `useLiveEvents` / `useLiveDevices` polling hooks.
- **Verification**: `npm run build` (`tsc -b && vite build`) succeeded.
- **Next**: Teammate can build Filter Panel UI, Event Details Modal, Analytics charts, and Fleet Status enhancements in their separate files without touching `src/components/map/*`.

### [2026-11-25] Dashboard Engineer — Bootstrapped `frontend/` React + TypeScript + Tailwind App
- **Action**: Initialized Vite, React 18, TypeScript, Tailwind CSS, TanStack Query, Zustand, Leaflet (`react-leaflet`), and Recharts; created contract types (`src/types/event.ts`), encapsulated API client with explicit `IS_MOCK_MODE` flag (`src/services/api.ts`), Zustand filter store (`src/hooks/useFilterStore.ts`), app layout (`src/layouts/DashboardLayout.tsx`), and starter pages (`MapPage`, `AnalyticsPage`, `DevicesPage`).
- **Verification**: `npm run build` (`tsc -b && vite build`) succeeded.
- **Next**: Both developers can now branch off `kshitij` (once merged/pulled) to build out Map/Feed vs. Filters/Modal/Analytics/Devices in parallel.

### [2026-11-25] Dashboard Engineer — Added `frontend/LOG.md`
- **Action**: Created `frontend/LOG.md` with current baseline, 2-developer file-ownership rules, and shared activity log so both team members' agents stay synchronized.
- **Files Changed**: `frontend/LOG.md`, `docs/team/DASHBOARD_STATUS.md`, `docs/team/DEVELOPMENT_LOG.md`
- **Next**: One developer should bootstrap Vite + React + TypeScript + Tailwind (`package.json`, `tsconfig.json`, `vite.config.ts`, `src/types/event.ts`) and merge before both developers branch into parallel UI features.

---

## 6. Input Data & API Contracts

All API requests and TypeScript models must conform to [`docs/API_CONTRACT.md`](../docs/API_CONTRACT.md) (Schema `1.0.0`):
- `GET /api/v1/events` — Paginated event envelopes with filters (`event_type`, `severity`, `bus_id`, `from_time`, `to_time`)
- `GET /api/v1/events/{event_id}` — Single event details, detections, and evidence references
- `GET /api/v1/devices` — Bus/edge device health and last-seen status
- `GET /api/v1/analytics/traffic` — Traffic counts and density estimates
- `GET /api/v1/analytics/hotspots` — Spatial clusters
- `GET /api/v1/analytics/road-condition` — Road defect summaries

**Mock Data Rule (from `AGENTS.md`):** Never silently treat mock data as production backend integration. Clearly flag any temporary mock data in UI and code until the FastAPI endpoints are live.

---

## 7. Local Setup

```bash
cd frontend
npm install
npm run dev     # Starts Vite dev server at http://localhost:5173 (MOCK DATA MODE by default)
npm run build   # Type-checks (tsc -b) and builds production bundle
```
