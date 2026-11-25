# Dashboard Status & Specification

**Role Owner:** Dashboard Engineer (Kshitij & Vansh)  
**Target Module:** `frontend/` (`frontend/src/` Vite GIS app & `frontend/projectbroad/` Next.js UI shell)  
**Last Updated:** 2026-11-25  
**Current Baseline:** Two separate apps currently exist in `frontend/` — Kshitij's real Leaflet GIS Map (`frontend/src/`) and Vansh's 6-page Next.js Municipal Dashboard UI (`frontend/projectbroad/`). Backend APIs are 100% implemented, tested, and ready; Frontend now requires **GIS Map unification, removal of hardcoded fake arrays, fixing dead buttons, and resolving UI lag**.

> **Multi-Developer Coordination:** Two developers share `frontend/`. All AI agents **must** read [`frontend/LOG.md`](../../frontend/LOG.md) (especially **Section 4.1: Critical Tech Lead Audit**) before editing any file in `frontend/` and update it at the end of each session.

---

## 1. Feature Implementation Status

| Feature Area | Components / Directory | Description | Status | Integration & Bug Audit Status |
|---|---|---|---|---|
| **Real Leaflet GIS Map Engine** | `frontend/src/components/map/`, `frontend/src/maps/` (`OperationsMap`, `AnalyticsMap`, `FleetMap`) | Real interactive Leaflet + OpenStreetMap GIS map with clustering, module layer toggles, severity markers, and live bus layer (Built by Kshitij) | `IMPLEMENTED IN VITE APP` | **NOT YET EMBEDDED IN `projectbroad/`** — `projectbroad` still renders a fake static SVG (`CityMap`)! |
| **Executive Overview Page** | `frontend/projectbroad/components/dashboard.tsx` | KPI cards, map slot, actionable insights, defect & congestion charts (Built by Vansh) | `BUGGY / HARDCODED` | Fake SVG map (`CityMap`), hardcoded KPI numbers (`1,247`), hardcoded charts, 6 dead buttons in `Actionable Insights` with no `onClick` |
| **Road Conditions Page** | `frontend/projectbroad/components/road-conditions/` | Defect filters, Road Segment Health Score, donut chart, defect list, Create Work Order dialog | `PARTIALLY CONNECTED` | Health score & live events connected to Backend, but donut chart (`48%`), summary list, segment title (`CG Road`), and fallback rows (`P-1000`) are still hardcoded; 2.38 MB modal PNG causes lag |
| **Traffic & Congestion Page** | `frontend/projectbroad/components/traffic-congestion/` | Traffic filters, map layers, overview stats, top congested corridors, time-of-day chart | `BUGGY / HARDCODED` | 100% hardcoded numbers (`12,482` vehicles, `24 km/h`), static SVG map, and cosmetic-only `Apply` filter button |
| **Fleet Management Page** | `frontend/projectbroad/components/fleet/fleet-page.tsx` | Bus management (Edit/Delete), camera status table, AI models, alert settings, data management | `PARTIALLY CONNECTED` | Bus table & Edit/Delete connected to Backend `/api/v1/devices`, but cameras (`CAM_001`), AI model versions (`1.134.21`), and storage (`42%`) are hardcoded |
| **Reports Generator Page** | `frontend/projectbroad/components/reports/` | Report generator by category/city/ward, table, modal preview, CSV download | `PARTIALLY CONNECTED` | Report creation connected to `POST /api/v1/reports`, but CSV download only exports a 1-line title row instead of Backend `/api/v1/reports/export.csv`; fake 2020–2025 rows & hardcoded `WardFiveReport` remain |
| **Work Orders Page** | `frontend/projectbroad/components/work-orders/` | Work order table, status filter, search, preview modal | `PARTIALLY CONNECTED` | Connected to `GET/POST /api/v1/work-orders`, but mixes 6 fake 2018–2026 rows and lacks UI controls to mark orders `Completed` (`PATCH /api/v1/work-orders/{id}`) |

---

## 2. Backend Endpoints Available for Dashboard Consumption (100% Live)

All required Backend endpoints are **IMPLEMENTED and VERIFIED** in `backend/app/api/v1/`:

| Method | Endpoint | Purpose | Backend Status |
|---|---|---|---|
| `GET` | `/api/v1/events` | Paginated events with `event_type`, `module`, `severity`, `bus_id`, `review_status`, `min_confidence`, `from_time`, `to_time`, spatial `min_lat`/`max_lat`/`min_lon`/`max_lon` | `IMPLEMENTED` |
| `GET` | `/api/v1/events/{event_id}` | Single event envelope with detections & evidence refs | `IMPLEMENTED` |
| `PATCH` | `/api/v1/events/{event_id}/status` | Update defect `review_status` (`New`, `In progress`, `Resolved`) | `IMPLEMENTED` |
| `GET` | `/api/v1/devices` | Active bus fleet list (`bus_id`, `device_id`, `route`, `license_plate`, `status`, `last_seen`, `pending_queue_count`, `location`) | `IMPLEMENTED` |
| `PATCH` | `/api/v1/devices/{device_id}` | Update bus `license_plate`, `route`, or `status` | `IMPLEMENTED` |
| `DELETE` | `/api/v1/devices/{device_id}` | Delete bus from fleet registry | `IMPLEMENTED` |
| `GET` | `/api/v1/work-orders` | List municipal maintenance work orders (`status`, `search`) | `IMPLEMENTED` |
| `POST` | `/api/v1/work-orders` | Create new work order (automatically sets linked event to `In progress`) | `IMPLEMENTED` |
| `PATCH` | `/api/v1/work-orders/{id}` | Update work order status (`Pending`, `Delayed`, `Completed` — auto-resolves linked event) | `IMPLEMENTED` |
| `DELETE` | `/api/v1/work-orders/{id}` | Delete work order | `IMPLEMENTED` |
| `GET` | `/api/v1/analytics/traffic` | Live traffic vehicle counts, congestion counts, pedestrian risk, avg speed, class breakdown | `IMPLEMENTED` |
| `GET` | `/api/v1/analytics/hotspots` | Spatial multi-bus Haversine hotspot clusters (`centroid`, `report_count`, `distinct_buses`, `max_severity`) | `IMPLEMENTED` |
| `GET` | `/api/v1/analytics/road-condition` | Road & infrastructure defect counts + computed 0–100 `health_score` & `health_rating` (`Good`/`Fair`/`Poor`) | `IMPLEMENTED` |
| `GET` / `POST` / `DELETE` | `/api/v1/reports` | List, generate, and delete persisted municipal reports | `IMPLEMENTED` |
| `GET` | `/api/v1/reports/summary` | Full JSON executive overview (total events, active devices, health score, work orders count, hotspots) | `IMPLEMENTED` |
| `GET` | `/api/v1/reports/export.csv` | Downloadable CSV work-order & defect dataset | `IMPLEMENTED` |

---

## 3. Mandatory Remediation Checklist for Dashboard Engineers (Blocking Issues)

1. **[P0] Replace Fake Static SVG `<CityMap />` with Kshitij's Real Leaflet GIS Map**:
   - Remove the hardcoded SVG `CityMap` in `frontend/projectbroad/components/dashboard.tsx` (which currently has dead `+`/`-` zoom buttons and fake New Delhi coordinates `28.6139, 77.2090`).
   - Embed the real interactive Leaflet + OpenStreetMap components (`OperationsMap`, `AnalyticsMap`, `FleetMap` / `DashboardMapPanel` from `frontend/src/components/map/`) across `Dashboard`, `RoadConditionsPage`, and `TrafficCongestionPage`.
2. **[P0] Remove All Hardcoded Fake Arrays & Dead Buttons**:
   - Remove fake hardcoded arrays (`metrics`, `defects`, `defectTypes`, `summaryRows`, `corridors`, `chartPoints`, `initialReports`, `workOrders` from 2018–2025) and bind all tables, KPI cards, and charts directly to the live FastAPI endpoints listed in Section 2.
   - Add working `onClick` handlers to all 6 buttons in `Actionable Insights` (`dashboard.tsx`), the topbar date/city filters, and add a status update control (`Pending` &rarr; `Completed`) in `WorkOrderPage` and `RoadConditionsPage`.
   - Update `downloadReport` in `reports-page.tsx` to download real event data from `GET /api/v1/reports/export.csv`.
3. **[P1] Fix UI Lag & Consolidate Duplicate Frontend Apps**:
   - Compress `frontend/projectbroad/public/images/road-pothole.png` (currently `2.38 MB`) to `<100 KB`.
   - Consolidate `frontend/` (Vite React 18) and `frontend/projectbroad/` (Next.js 16 React 19) into a single unified frontend build so developers don't maintain two conflicting `node_modules` and lockfiles.
