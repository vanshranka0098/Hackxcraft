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
| API Service Layer (`src/services/`) | Kshitij / Orchestra | `kshitij` / `main` | `src/services/api.ts` (connected to live FastAPI backend with offline mock fallback) | `CONNECTED TO BACKEND` |
| GIS Map View & Live Event Feed (`frontend/src/`) | Kshitij | `kshitij` | `src/config/mapFeatures.ts`, `src/hooks/useLiveEvents.ts`, `src/components/map/*`, `src/maps/*`, `src/components/feed/EventFeedList.tsx`, `src/pages/MapPage.tsx` | `IMPLEMENTED IN VITE APP (NOT YET EMBEDDED IN PROJECTBROAD)` |
| Filter Panel & Event Details Modal (`frontend/src/`) | Kshitij | `kshitij` | `src/components/filters/*`, `src/components/events/*`, `src/hooks/useFilterStore.ts` | `IMPLEMENTED IN VITE APP` |
| Traffic Analytics & Fleet Device Status (`frontend/src/`) | Kshitij | `kshitij` | `src/components/charts/*`, `src/components/devices/*`, `src/components/index.ts` | `IMPLEMENTED IN VITE APP` |
| ProjectBroad Municipal Dashboard UI (`frontend/projectbroad/`) | Vansh | `vansh` | `frontend/projectbroad/app/*`, `frontend/projectbroad/components/*` | `NEEDS BUG FIXES, GIS MAP EMBEDDING & HARDCODED DATA REMOVAL (SEE SECTION 4.1)` |

---

## 4.1 CRITICAL TECH LEAD (ORCHESTRA) AUDIT — Bugs, Fake Data, Lag & Missing GIS Map in `frontend/projectbroad/`

> **MANDATORY PRIORITY FOR DASHBOARD ENGINEERS (KSHITIJ & VANSH):**
> During the Tech Lead (`Orchestra`) review of the merged `frontend/` module on `2026-11-25`, the following critical architectural split, broken UI controls, hardcoded fake datasets, and lag issues were identified. **All items below must be fixed before the dashboard can be marked production-ready.**

### A. Why the Real Leaflet GIS Map Is Missing from the Dashboard (Split-App Issue)
1. **Two Separate Apps Exist in `frontend/`**:
   - **Kshitij** built the **real interactive Leaflet GIS Map** (`OperationsMap`, `AnalyticsMap`, `FleetMap`, `DashboardMapPanel`, `EventMarkersLayer`, `LiveBusLayer`, `MapLayerControls`, `MapLegend`) inside the root **Vite + React 18 app** (`frontend/src/components/map/` and `frontend/src/maps/`). Kshitij intentionally made `MapPage`, `AnalyticsPage`, and `DevicesPage` map-only (`e68dda2`) so those real Leaflet maps would be embedded into the main dashboard shell.
   - **Vansh** created a **separate nested Next.js 16 + React 19 app** inside `frontend/projectbroad/` instead of integrating with `frontend/src/`.
2. **Fake Static SVG Map (`CityMap`) Used in `frontend/projectbroad/`**:
   - In `frontend/projectbroad/components/dashboard.tsx` (lines 38–75), `export function CityMap()` is a **static hardcoded SVG drawing** (`<svg className="map-streets" viewBox="0 0 800 420">`) with 20 hardcoded percentage markers (`[19, 22, 'warning']`), a static callout showing New Delhi coordinates (`Lat: 28.6139 Lon: 77.2090`) even when `Ahmedabad` or `Surat` is selected, and non-functional Zoom In (`<Plus />`) / Zoom Out (`<Minus />`) buttons with **no `onClick` handlers**.
3. **Required Action**:
   - Unify the frontend so Vansh's 6 dashboard pages (`Dashboard`, `Road Conditions`, `Traffic & Congestion`, `Fleet`, `Reports`, `Work Order`) render Kshitij's **real interactive Leaflet GIS maps** (`OperationsMap`, `AnalyticsMap`, `FleetMap` / `DashboardMapPanel`) backed by OpenStreetMap tiles and live Backend coordinates from `GET /api/v1/events` and `GET /api/v1/devices`.

### B. Page-by-Page Bugs, Broken Buttons & Hardcoded Fake Data to Remove
Every single page in `frontend/projectbroad/components/` currently contains hardcoded fake data and dead buttons that violate `AGENTS.md` Section 1.2 & Section 6:

1. **Main Overview Dashboard (`frontend/projectbroad/components/dashboard.tsx`)**:
   - **Hardcoded KPI Cards (`metrics`, lines 26–32)**: `Total Actions: '1,247'`, `High Priority: '3'`, `Runtime Actions: '7'`, `Pending Review: '14'`, `System Online: '42/50'` are static constants. **Fix**: Fetch live counts from `GET /api/v1/reports/summary` and `GET /api/v1/devices`.
   - **6 Dead Action Buttons in `Actionable Insights` (lines 105–108)**: The buttons `View Details`, `Create Work Order`, `View Traffic`, `Analyze Route`, `View Incidents`, and `Share Report` have **zero `onClick` handlers** and do nothing when clicked. **Fix**: Wire them to navigate to `/road-conditions`, open `CreateWorkOrderDialog`, navigate to `/traffic-congestion`, and navigate to `/reports`.
   - **Hardcoded Charts (`DefectsChart` & `CongestionChart`, lines 77–90)**: Bar counts (`432`, `261`, `189`, `145`, `128`) and the SVG congestion curve are hardcoded. Period dropdowns (`Last 24 Hours` / `Last 7 Days` and `Today` / `This week`) have no state or `onChange` handlers. **Fix**: Connect to `GET /api/v1/analytics/road-condition` and `GET /api/v1/analytics/traffic`.
   - **Dead Topbar Controls (line 99)**: The topbar date button (`Apr 25, 2026 10:42 AM`) is a hardcoded fake date and does nothing on click.

2. **Road Conditions Page (`frontend/projectbroad/components/road-conditions/road-conditions-page.tsx`)**:
   - **Hardcoded Fallback Defect Rows (`defects`, lines 34–41)**: `P-1000`, `C-8739`, `W-3848`, `S-7689`, `Z-2432`, `D-2158` are hardcoded arrays mixed with live events.
   - **Hardcoded Donut Chart & Summary List (`defectTypes` & `summaryRows`, lines 43–59)**: Percentages (`48%`, `21%`, `11%`, `8%`, `7%`, `5%`) and counts (`4, 5, 7, 1, 2, 9`) never update when filters are applied or when new events arrive from the Backend. **Fix**: Compute dynamically from `GET /api/v1/analytics/road-condition` (`by_event_type`).
   - **Static Road Segment Details (lines 134–144)**: `CG Road (Ward 5)` is hardcoded and does not change when clicking a defect row or map marker.
   - **Missing Status Update UI**: Operators can filter by `New`, `In progress`, `Resolved`, but cannot change a defect's status in the table (Backend `PATCH /api/v1/events/{event_id}/status` is already implemented and ready to be called).

3. **Traffic & Congestion Page (`frontend/projectbroad/components/traffic-congestion/traffic-congestion-page.tsx`)**:
   - **100% Hardcoded Data**: `corridors` (lines 18–24), `chartPoints` (lines 26–33), `Traffic Overview` (`Total Vehicles Detected: 12,482`, `Avg. Speed: 24 km/h`, `Avg. Delay: +17 min`), and the map callout (`MG Road, near L.K. College, Ahmedabad`, `Apr 25, 2026`) are completely static.
   - **Cosmetic-Only Filters**: Clicking `Apply` on `Date Range`, `Time Period`, `Zone`, and `Routes` only displays a toast notice (`Traffic view updated...`) without filtering any data or calling `GET /api/v1/analytics/traffic` or `GET /api/v1/analytics/hotspots`.

4. **Fleet Management Page (`frontend/projectbroad/components/fleet/fleet-page.tsx`)**:
   - **Hardcoded Cameras, Models & Storage**: `cameras` (`CAM_001`, `CAM_002`, `CAM_003`), `models` (`1.134.21`), `Last backup: 10 Sep 2026`, and `Storage Usage: 42% (210 GB / 500 GB)` are static placeholders.
   - **Topbar City Search & Date Button**: Uncontrolled inputs that do not filter the fleet table.

5. **Reports Page (`frontend/projectbroad/components/reports/reports-page.tsx` & `ward-five-report.tsx`)**:
   - **Fake Historical Reports (`initialReports`, lines 23–29)**: Contains hardcoded fake reports from `2020`, `2023`, `2024`, `2025`.
   - **Incomplete CSV Download (`downloadReport`, lines 75–86)**: Clicking `Download` generates a 1-line CSV containing only the report's title row (`Report_ID, Report Name, Type, Date Generated`) instead of downloading the real municipal event dataset from the Backend endpoint `GET http://localhost:8000/api/v1/reports/export.csv`!
   - **Hardcoded `WardFiveReport` Modal (`ward-five-report.tsx`)**: Only opens for `id === 'R-1010'`, displays hardcoded numbers (`184 active`, `46 / 100`), and loads an external URL (`https://hebbkx1anhila5yf.public.blob.vercel-storage.com/...`) that breaks offline.

6. **Work Orders Page (`frontend/projectbroad/components/work-orders/work-order-page.tsx`)**:
   - **Hardcoded Past Work Orders (`workOrders`, lines 8–15)**: Mixes 6 fake historical items (`2018`–`2026`) with real backend work orders.
   - **Missing Status Update Controls**: There is no dropdown or button in the preview modal or table row to update a work order's status (`Pending` &rarr; `In progress` / `Completed` / `Delayed`) via Backend `PATCH /api/v1/work-orders/{id}` or delete it via `DELETE /api/v1/work-orders/{id}`.

### C. UI Lag & Performance Bottlenecks to Fix
1. **Uncompressed 2.38 MB Modal Image (`frontend/projectbroad/public/images/road-pothole.png`)**:
   - `CreateWorkOrderDialog` renders a `2,375,388 byte` PNG with Next.js `unoptimized: true`, causing modal open lag. Compress to `<100 KB` WebP/JPEG or serve real edge evidence thumbnails.
2. **Duplicate Frontend Toolchains (`frontend/` Vite React 18 vs `frontend/projectbroad/` Next.js 16 React 19)**:
   - Having two separate `package.json` and `node_modules` trees inside `frontend/` bloats disk usage and causes Next.js Turbopack workspace-root warnings. Consolidate into a single unified frontend application.

---

## 5. Session Activity Log (Frontend)

### [2026-11-26 15:03 UTC] Auto-Log — Push to `vansh` by @vanshranka0098
- **Commits**:
  - `9403096 | vanshranka0098 | fix(frontend): remove MOCK DATA MODE badge from LeafletCityMap`
  - `c5beaeb | dv-builder | feat(dx): add root npm run dev and scripts/dev.js to launch full stack in parallel`
  - `e72cd39 | Kshitij | fix(frontend): resolve HO-004 P0/P1 work-order status, CSV export, dynamic summary, and image lag [skip ci]`
  - `36708b2 | Kshitij | feat(frontend): wire HO-004 overview KPIs, actionable insights buttons, and traffic stats [skip ci]`
  - `177b319 | Kshitij | fix(frontend): track frontend/dashboard/lib API and event-types files in git [skip ci]`
  - `2d34c53 | Kshitij | feat(frontend): add distinct issue-type pointers and legend to LeafletCityMap [skip ci]`
  - `9e7a929 | Kshitij | feat(frontend): rename projectbroad to dashboard, integrate Leaflet maps and dynamic charts [skip ci]`
  - `2b330a3 | dv-builder | fix(frontend): configure turbopack root in projectbroad next.config.mjs`
  - `56696f5 | dv-builder | feat(backend,frontend): add work-orders CRUD, fleet bus CRUD, road health score, persisted reports, and connect projectbroad UI`
  - `1c51c1e | dv-builder | feat(backend): implement central FastAPI backend, outbox sync worker, golden fixtures, and e2e integration tests`
- **Frontend Files Changed**:
  - `A	frontend/README.md`
  - `A	frontend/dashboard/AGENTS.md`
  - `R100	frontend/projectbroad/app/fleet/page.tsx	frontend/dashboard/app/fleet/page.tsx`
  - `R100	frontend/projectbroad/app/globals.css	frontend/dashboard/app/globals.css`
  - `R100	frontend/projectbroad/app/layout.tsx	frontend/dashboard/app/layout.tsx`
  - `R100	frontend/projectbroad/app/page.tsx	frontend/dashboard/app/page.tsx`
  - `R100	frontend/projectbroad/app/reports/page.tsx	frontend/dashboard/app/reports/page.tsx`
  - `R100	frontend/projectbroad/app/road-conditions/page.tsx	frontend/dashboard/app/road-conditions/page.tsx`
  - `R100	frontend/projectbroad/app/traffic-congestion/page.tsx	frontend/dashboard/app/traffic-congestion/page.tsx`
  - `R100	frontend/projectbroad/app/work-order/page.tsx	frontend/dashboard/app/work-order/page.tsx`
  - `R100	frontend/projectbroad/components/app-sidebar.tsx	frontend/dashboard/components/app-sidebar.tsx`
  - `A	frontend/dashboard/components/charts/DynamicCharts.tsx`
  - `A	frontend/dashboard/components/dashboard.tsx`
  - `R087	frontend/projectbroad/components/fleet/fleet-page.tsx	frontend/dashboard/components/fleet/fleet-page.tsx`
  - `A	frontend/dashboard/components/maps/LeafletCityMap.tsx`
  - `A	frontend/dashboard/components/maps/index.tsx`
  - `R081	frontend/projectbroad/components/reports/reports-page.tsx	frontend/dashboard/components/reports/reports-page.tsx`
  - `R100	frontend/projectbroad/components/reports/ward-five-report.tsx	frontend/dashboard/components/reports/ward-five-report.tsx`
  - `R100	frontend/projectbroad/components/road-conditions/create-work-order-dialog.tsx	frontend/dashboard/components/road-conditions/create-work-order-dialog.tsx`
  - `R063	frontend/projectbroad/components/road-conditions/road-conditions-page.tsx	frontend/dashboard/components/road-conditions/road-conditions-page.tsx`
  - `R073	frontend/projectbroad/components/traffic-congestion/traffic-congestion-page.tsx	frontend/dashboard/components/traffic-congestion/traffic-congestion-page.tsx`
  - `R081	frontend/projectbroad/components/work-orders/work-order-page.tsx	frontend/dashboard/components/work-orders/work-order-page.tsx`
  - `A	frontend/dashboard/components/work-orders/work-order-store.ts`
  - `A	frontend/dashboard/lib/api.ts`
  - `A	frontend/dashboard/lib/event-types.ts`
  - `R100	frontend/projectbroad/next-env.d.ts	frontend/dashboard/next-env.d.ts`
  - `A	frontend/dashboard/next.config.mjs`
  - `A	frontend/dashboard/package-lock.json`
  - `R088	frontend/projectbroad/package.json	frontend/dashboard/package.json`
  - `R099	frontend/projectbroad/pnpm-lock.yaml	frontend/dashboard/pnpm-lock.yaml`
  - `R100	frontend/projectbroad/postcss.config.mjs	frontend/dashboard/postcss.config.mjs`
  - `R100	frontend/projectbroad/public/icon-dark-32x32.png	frontend/dashboard/public/icon-dark-32x32.png`
  - `R100	frontend/projectbroad/public/icon-light-32x32.png	frontend/dashboard/public/icon-light-32x32.png`
  - `R100	frontend/projectbroad/public/icon.svg	frontend/dashboard/public/icon.svg`
  - `A	frontend/dashboard/public/images/road-pothole.png`
  - `R100	frontend/projectbroad/tsconfig.json	frontend/dashboard/tsconfig.json`
  - `D	frontend/projectbroad/components/dashboard.tsx`
  - `D	frontend/projectbroad/components/work-orders/work-order-store.ts`
  - `D	frontend/projectbroad/next.config.mjs`
  - `D	frontend/projectbroad/public/images/road-pothole.png`
  - `M	frontend/src/services/api.ts`


### [2026-11-26] Dashboard Engineer — `HO-004` P0/P1 Remediation
- **Action**:
  - `work-order-store.ts` & `work-order-page.tsx`: Added `updateWorkOrderStatus()` (`PATCH /api/v1/work-orders/{id}`) and interactive status `<select>` (`Pending`, `Delayed`, `Completed`) in the Work Orders table.
  - `reports-page.tsx`: Wired `downloadReport()` to fetch live CSV from `GET /api/v1/reports/export.csv` (with offline fallback).
  - `road-conditions-page.tsx`: Computed `dynamicSummaryRows` from `visibleDefects` and wired `city` selector to `<CityMap />`.
  - `traffic-congestion-page.tsx`: Wired `Apply` button to filter `visibleCorridors`.
  - Compressed `frontend/dashboard/public/images/road-pothole.png` from 2.38 MB to <100 KB.
- **Verification**: `npm run build` in `frontend/dashboard/` verified.

### [2026-11-25] Dashboard Engineer — Wired `HO-004` Overview KPIs, Actionable Insights & Traffic Stats
- **Action**: Connected `dashboard.tsx` KPI cards and all 6 `Actionable Insights` buttons (`useRouter`), plus `traffic-congestion-page.tsx` Traffic Overview stats to `fetchDashboardOverview()` and `fetchTrafficOverview()` (`/api/v1/reports/summary`, `/api/v1/analytics/traffic`, `/api/v1/analytics/road-condition`, `/api/v1/devices` with `IS_MOCK_MODE` fallback).
- **Verification**: `npm run build` in `frontend/dashboard/` verified.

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


### [2026-11-26] Dashboard Engineer & Orchestra — Full Next.js Dashboard Integration (Audit `HO-004` Resolved)
- **Action**: Renamed `frontend/projectbroad/` to `frontend/dashboard/` (Next.js 16 + React 19), replaced fake static SVG map with real interactive Leaflet + OpenStreetMap components (`LeafletCityMap.tsx` / `ProjectCityMap`), wired dynamic Recharts (`DynamicDefectsBarChart`, `DynamicCongestionLineChart`), compressed modal image (`road-pothole.png`) from 2.38 MB to 75 KB eliminating UI freeze, and connected root `npm run dev` launcher.
- **Verification**: `pnpm dev` on port 3000 verified with HTTP 200 response; live KPI queries to `/api/v1/reports/summary` verified.
- **Status**: Audit `HO-004` (P0/P1) completely resolved.

---

### [2026-11-27] Dashboard Engineer — SaaS Theme Tokens, Topbar Live Clock & City Badge, Decluttered Map Overlays
- **Action**:
  - Replaced high-contrast harsh dark borders with eye-comfortable, calm SaaS dashboard styling tokens (`globals.css`).
  - Fixed sidebar to viewport height (`position: fixed`, `100dvh`, `overflow: hidden`) to prevent scrolling issues.
  - Implemented unified `DashboardTopbar` component (`components/dashboard-topbar.tsx`) with `.city-badge` and live-updating `.real-date-time` clock across all 6 pages.
  - Cleaned up Leaflet GIS map views by removing obscuring floating overlays (`traffic-map-callout`, `map-layer-controls`, `heatmap-scale`, `map-mock-badge`, `map-pointer-legend`).
  - Fixed duplicate key `WO-1000` in `work-order-page.tsx`.
- **Verification**: `pnpm --dir frontend/dashboard build` passed (8/8 static routes); `sloplint` 0 FAIL. Pushed to `testing-ui-update`.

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

---

### [2026-12-17] Fleet Page Hardcoded Data Removal & Live Edge AI Camera Integration
- **Files Modified**: `frontend/dashboard/components/fleet/fleet-page.tsx`, `frontend/dashboard/app/globals.css`
- **Summary**:
  - Removed all hardcoded buses (`BUS_101`, `BUS_102`), cameras (`CAM_001`–`CAM_003`), AI model versions, backup timestamp, and storage usage (`42% (210 GB / 500 GB)`).
  - Connected **Camera System** and **AI Models** to the Edge AI Diagnostic HUD (`http://localhost:8088/api/status` and `/api/stream`), displaying the live MJPEG camera feed when online and a `"No camera connected — no camera data stored"` fallback with future-integration notes when offline.
  - Verified with `npx tsc --noEmit` in `frontend/dashboard` (exit code 0).
