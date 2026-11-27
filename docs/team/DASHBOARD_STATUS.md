# Dashboard Status & Specification

**Role Owner:** Dashboard Engineer (Kshitij & Vansh)  
**Target Module:** `frontend/dashboard/` (Next.js 16 Main Municipal Dashboard) & `frontend/` (Vite GIS Prototype)  
**Last Updated:** 2026-11-27  
**Current Baseline:** Next.js Municipal Dashboard (`frontend/dashboard/`) is **100% runnable, verified, and pushed to `testing-ui-update`**. Features calm SaaS visual design tokens, fixed viewport-height sidebar, unified `DashboardTopbar` with live date/time clock and city badge, uncluttered Leaflet OpenStreetMap GIS maps (`LeafletCityMap.tsx`), live Backend API endpoints (`/api/v1/*`), dynamic Recharts, and compressed image assets. Single-command full-stack startup is enabled via `npm run dev` on port 3000.

---

## 1. Feature Implementation Status

| Feature Area | Components / Directory | Description | Status | Integration & Verification Status |
|---|---|---|---|---|
| **Real Leaflet GIS Map Engine** | `frontend/dashboard/components/maps/` (`LeafletCityMap.tsx`, `ProjectCityMap`) | Interactive Leaflet + OpenStreetMap GIS map with clean issue pointer pins, severity rings, live popups, and bus device markers; decluttered overlays (removed intrusive floating callouts, layers panel, mock badge, and heatmap scales) | `IMPLEMENTED & INTEGRATED` | Embedded in `Dashboard`, `RoadConditionsPage`, and `TrafficCongestionPage` (resolved `HO-004` P0; verified clean canvas) |
| **Unified Topbar & Live Date/Time** | `frontend/dashboard/components/dashboard-topbar.tsx` | Standardized header with selected city badge and SSR-safe live date/time clock across all 6 pages; replaced fake search and non-functional date dropdown | `IMPLEMENTED & INTEGRATED` | Shared across all pages (`/`, `/road-conditions`, `/traffic-congestion`, `/fleet`, `/reports`, `/work-order`) |
| **Executive Overview Page** | `frontend/dashboard/components/dashboard.tsx` | Dynamic KPI summary cards (`fetchDashboardOverview`), embedded Leaflet map, actionable insights, and dynamic charts | `CONNECTED TO BACKEND` | Consumes `GET /api/v1/reports/summary` and `GET /api/v1/events` |
| **Road Conditions Page** | `frontend/dashboard/components/road-conditions/` | Defect filters, 0–100 Road Segment Health Score, dynamic defect charts, defect list, Create Work Order dialog | `CONNECTED TO BACKEND` | Consumes `GET /api/v1/analytics/road-condition`; modal image compressed from 2.38 MB to 75 KB |
| **Traffic & Congestion Page** | `frontend/dashboard/components/traffic-congestion/` | Traffic filters, clean Leaflet congestion map, top corridor stats, dynamic hourly line chart | `CONNECTED TO BACKEND` | Consumes `GET /api/v1/analytics/traffic` with dynamic Recharts line chart |
| **Fleet Management Page** | `frontend/dashboard/components/fleet/` | Live bus device telemetry, route status, bus edit (PATCH) and delete (DELETE) controls | `CONNECTED TO BACKEND` | Consumes `GET/PATCH/DELETE /api/v1/devices` |
| **Work Orders Page** | `frontend/dashboard/components/work-orders/` | Municipal maintenance work orders table, status dropdown (`Pending` / `Delayed` / `Completed`), search, deduplicated keys | `CONNECTED TO BACKEND` | Consumes `GET/POST/PATCH /api/v1/work-orders`; resolved `WO-1000` duplicate key |
| **Reports Generator Page** | `frontend/dashboard/components/reports/` | Municipal report generation, report previews, and real CSV export | `CONNECTED TO BACKEND` | Wired to `GET /api/v1/reports/export.csv` and `POST /api/v1/reports` |

---

## 2. Backend Endpoints Consumed by Dashboard (100% Live)

All required Backend endpoints are **IMPLEMENTED and VERIFIED** in `backend/app/api/v1/`:

| Method | Endpoint | Purpose | Backend Status |
|---|---|---|---|
| `GET` | `/api/v1/events` | Paginated events with `event_type`, `module`, `severity`, `bus_id`, spatial bounding box | `LIVE` |
| `GET` | `/api/v1/events/{event_id}` | Single event envelope with detections & evidence refs | `LIVE` |
| `PATCH` | `/api/v1/events/{event_id}/status` | Update defect `review_status` (`New`, `In progress`, `Resolved`) | `LIVE` |
| `GET` | `/api/v1/devices` | Active bus fleet list (`bus_id`, `device_id`, `route`, `license_plate`, `status`, `location`) | `LIVE` |
| `PATCH` | `/api/v1/devices/{device_id}` | Update bus `license_plate`, `route`, or `status` | `LIVE` |
| `DELETE` | `/api/v1/devices/{device_id}` | Delete bus from fleet registry | `LIVE` |
| `GET` | `/api/v1/work-orders` | List municipal maintenance work orders | `LIVE` |
| `POST` | `/api/v1/work-orders` | Create new work order (automatically sets linked event to `In progress`) | `LIVE` |
| `PATCH` | `/api/v1/work-orders/{id}` | Update work order status (`Pending`, `Delayed`, `Completed`) | `LIVE` |
| `GET` | `/api/v1/analytics/traffic` | Live traffic vehicle counts, congestion counts, speed analytics | `LIVE` |
| `GET` | `/api/v1/analytics/hotspots` | Spatial multi-bus Haversine hotspot clusters | `LIVE` |
| `GET` | `/api/v1/analytics/road-condition` | Road & infrastructure defect counts + computed 0–100 `health_score` | `LIVE` |
| `GET` | `/api/v1/reports/summary` | Full JSON executive overview feeding dashboard KPI cards | `LIVE` |
| `GET` | `/api/v1/reports/export.csv` | Downloadable CSV work-order & defect dataset | `LIVE` |

---

## 3. How to Run the Dashboard

- **Full Stack (Backend + Next.js Dashboard + Auto-Open Browser)**:
  ```powershell
  npm run dev
  ```
- **Next.js Dashboard Alone**:
  ```powershell
  cd frontend/dashboard
  pnpm dev
  ```
  *(Opens on `http://localhost:3000`)*
- **Edge AI Diagnostic HUD**:
  *(Available when Edge AI runs on `http://localhost:8088`)*
