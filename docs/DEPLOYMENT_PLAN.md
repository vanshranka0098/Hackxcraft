# MargDarshak — Step-by-Step Production Deployment Plan (4-Model Scope)

This deployment covers **four AI models**: **Pothole**, **Footpath**, **Zebra Crossing**, and **Signboard**.

Follow these steps in exact order to deploy MargDarshak safely.

---

## Step 1: Prepare GitHub Repository

1. Ensure `.env` and local runtime databases (`*.db`, `*.sqlite`) are **not** tracked (`git status`).
2. Confirm the 4 model weights are available either in your deployment artifacts or external object storage (see `docs/MODEL_DEPLOYMENT.md`).
3. Push the latest `final` (or `main`) branch to GitHub.

---

## Step 2: Deploy Backend (Render or Railway)

### Option A — Render (Docker or Native Python)
- **Root Directory**: `backend`
- **Environment**: `Docker` (uses `backend/Dockerfile`) **or** `Python 3.11`
- **Build Command** (if Native Python): `pip install -r requirements.txt`
- **Start Command** (if Native Python): `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Health Check Path**: `/health`
- **Database**: Attach a managed PostgreSQL instance and link its `DATABASE_URL`.

### Option B — Railway
- **Root Directory**: `backend`
- **Builder**: Dockerfile (`backend/Dockerfile`)
- **Start Command**: Automatically uses `CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]`
- **Database**: Add a Railway PostgreSQL service and reference `${{Postgres.DATABASE_URL}}`.

---

## Step 3: Configure Backend Environment Variables & Model Files

In your Render/Railway service settings, configure:
- `ENVIRONMENT=production`
- `APP_DEBUG=false`
- `DATABASE_URL=<managed-postgres-connection-string>`
- `CORS_ORIGINS=http://localhost:3000` (update with your Vercel URL after Step 5)
- `REQUIRE_DEVICE_AUTH=true`
- `DEVICE_API_KEY=<strong-random-key>`

In your Python inference environment (`edge-ai/`), configure the 4 model weight paths (see `docs/MODEL_DEPLOYMENT.md`).

---

## Step 4: Test Backend Health and Model Inference

1. Verify the deployed backend root and health endpoints:
   ```bash
   curl https://<your-backend-domain>/health
   ```
   Expected JSON: `{"status": "healthy", "database": "connected", ...}`
2. Verify `/docs` (OpenAPI UI) loads and `/api/v1/events` returns a paginated JSON response.
3. On the Python inference environment, run the unit tests for the deployed detectors:
   ```bash
   PYTHONPATH=edge-ai python -m unittest \
     edge-ai/tests/test_road_defect_detector.py \
     edge-ai/tests/test_footpath_detector.py \
     edge-ai/tests/test_infrastructure_detector.py -v
   ```

---

## Step 5: Deploy Frontend on Vercel

1. Import the GitHub repository into Vercel.
2. Set **Root Directory** to `frontend/dashboard`.
3. Set **Framework Preset** to `Next.js`.
4. **Install Command**: `pnpm install`
5. **Build Command**: `pnpm build` (runs `next build`).
6. **Output Directory**: `.next` (default for Next.js).

---

## Step 6: Configure Frontend Environment Variables

In **Vercel Project Settings -> Environment Variables**, add:
- `NEXT_PUBLIC_API_URL=https://<your-backend-domain>/api/v1`
- `NEXT_PUBLIC_USE_MOCK_DATA=false`

Trigger a Vercel redeploy so the `NEXT_PUBLIC_*` build-time variables are baked into the client bundle.

---

## Step 7: Connect Frontend to Backend

1. Copy your deployed Vercel origin (e.g., `https://margdarshak-dashboard.vercel.app`).
2. Update `CORS_ORIGINS` on Render/Railway to include your Vercel origin (no trailing slash):
   ```text
   CORS_ORIGINS=https://margdarshak-dashboard.vercel.app,http://localhost:3000
   ```
3. Restart/redeploy the backend if required by your host.
4. Open the Vercel URL and verify the sidebar footer shows `All systems operational`.

---

## Step 8: Test All Four Models Through the Deployed Website

1. Run `edge-ai/main.py` pointing `--backend-url` at `https://<your-backend-domain>/api/v1/events/batch` with `DEVICE_API_KEY` and all 4 model flags:
   - `--pothole-model projects/pothole-computer-vision/best.pt`
   - `--footpath-model edge-ai/models/pretrained/footpath-yolo11s-seg-v1.0.pt`
   - `--zebra-model annotation-studio/models/zebra_crossing/best.pt`
   - `--infra-model models/signboard_yolov8n_v2.pt`
2. Verify **Pothole**, **Footpath**, **Zebra Crossing**, and **Signboard** detections appear on `/road-conditions` and the Leaflet GIS map on `/`.
