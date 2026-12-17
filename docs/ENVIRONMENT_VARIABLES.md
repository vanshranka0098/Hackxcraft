# MargDarshak — Environment Variables Reference

Never commit `.env` files or real credentials. Use `.env.example` as a template.

## 1. Frontend (Vercel — `frontend/dashboard/`)

| Variable | Required | Example / Default | Notes |
|---|---|---|---|
| `NEXT_PUBLIC_API_URL` | **Yes (Prod)** | `https://api.margdarshak.example.com/api/v1` | Primary backend API URL used by `lib/config.ts`. `/api/v1` is appended automatically if omitted. |
| `NEXT_PUBLIC_API_BASE_URL` | Optional | `http://localhost:8000/api/v1` | Legacy alias supported by `lib/config.ts` if `NEXT_PUBLIC_API_URL` is unset. |
| `NEXT_PUBLIC_USE_MOCK_DATA` | Optional | `false` | Set `true` only to force offline mock fixtures. |
| `NEXT_PUBLIC_EDGE_HUD_URL` | Optional | `http://localhost:8088` | Local Edge AI Diagnostic HUD URL (only used in local/edge dev). |

## 2. Backend (Render / Railway — `backend/`)

| Variable | Required | Example / Default | Notes |
|---|---|---|---|
| `DATABASE_URL` | **Yes (Prod)** | `postgresql://user:pass@host:5432/db` | Render/Railway `postgres://` URLs are auto-normalized to `postgresql://`. Defaults to local SQLite in dev. |
| `CORS_ORIGINS` | **Yes (Prod)** | `https://your-app.vercel.app,http://localhost:3000` | Comma-separated allowed origins (also reads `ALLOWED_ORIGINS`). |
| `ENVIRONMENT` | Recommended | `production` | Set `development` locally, `production` on Render/Railway. |
| `APP_DEBUG` | Recommended | `false` | Disables uvicorn auto-reload in production. |
| `PORT` | Managed | `8000` | Injected automatically by Render and Railway. |
| `REQUIRE_DEVICE_AUTH` | Recommended | `true` | Enforce `DEVICE_API_KEY` on Edge AI ingestion endpoints in production. |
| `DEVICE_API_KEY` | Conditional | `<random-secret>` | Required when `REQUIRE_DEVICE_AUTH=true`. |
| `HOTSPOT_CLUSTER_RADIUS_M` | Optional | `25.0` | Spatial clustering radius in meters for `/api/v1/analytics/hotspots`. |
| `MAX_BATCH_SIZE` | Optional | `500` | Maximum events accepted per `/api/v1/events/batch` request. |

## 3. Edge AI / Python Inference (`edge-ai/`) — 4 Deployed Models

| Variable | Required | Example / Default | Notes |
|---|---|---|---|
| `MODEL_STORAGE_BASE_URL` | Recommended | `https://storage.example.com/models` | Base URL for fetching model weights at provision time. |
| `MODEL_POTHOLE_PATH` | Yes | `./projects/pothole-computer-vision/best.pt` | Local path to Pothole YOLO weights. |
| `MODEL_FOOTPATH_PATH` | Yes | `./edge-ai/models/pretrained/footpath-yolo11s-seg-v1.0.pt` | Local path to Footpath YOLO11-Seg weights. |
| `MODEL_ZEBRA_CROSSING_PATH` | Yes | `./annotation-studio/models/zebra_crossing/best.pt` | Local path to Zebra Crossing YOLO weights. |
| `MODEL_SIGNBOARD_PATH` | Yes | `./models/signboard_yolov8n_v2.pt` | Local path to Signboard YOLO weights. |
| `EDGE_DEVICE` | Optional | `auto` | `auto`, `cpu`, or `cuda:0`. |
