"""
MargDarshak - Central Backend API Application Entry Point

FastAPI application wiring:
- Lifespan database initialization (`init_db`) + baseline seed for persistent local DB
- CORS middleware for Frontend Dashboard integration (`localhost:5173` & `localhost:3000`)
- `/health` readiness probe
- `/api/v1/events` (Ingestion, batch sync, filtered queries, event details, review status PATCH)
- `/api/v1/devices` (Fleet status, device heartbeats, bus edit PATCH & delete DELETE)
- `/api/v1/work-orders` (Municipal maintenance work orders CRUD)
- `/api/v1/analytics/*` & `/api/v1/reports/*` (Hotspots, traffic, road-condition + Health Score, persisted reports CRUD, CSV/JSON reports)
"""

from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.v1.analytics import router as analytics_router
from app.api.v1.devices import router as devices_router
from app.api.v1.events import router as events_router
from app.api.v1.work_orders import router as work_orders_router
from app.core.config import get_settings
from app.database.session import get_session_factory, init_db
from app.schemas.event import CONTRACT_VERSION, utc_now_iso
from app.services.event_service import seed_initial_data_if_empty


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Initialize database schema on startup and seed persistent DB if empty."""
    settings = get_settings()
    init_db(settings.database_url)
    if ":memory:" not in settings.database_url:
        session_factory = get_session_factory(settings.database_url)
        with session_factory() as db:
            seed_initial_data_if_empty(db)
    yield


def get_app() -> FastAPI:
    """Create and configure the FastAPI application instance."""
    settings = get_settings()

    application = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description=(
            "MargDarshak Central Urban Intelligence Platform API. "
            "Ingests validated Edge AI bus observations and serves GIS dashboard queries, "
            "spatial hotspots, road health score, fleet CRUD, work orders CRUD, and municipal reports."
        ),
        lifespan=lifespan,
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/", tags=["System"])
    def root() -> Dict[str, Any]:
        return {
            "service": settings.app_name,
            "version": settings.app_version,
            "health": "/health",
            "docs": "/docs",
        }

    @application.get("/health", tags=["System"])
    def health_check() -> Dict[str, Any]:
        db_status = "connected"
        try:
            session_factory = get_session_factory(settings.database_url)
            with session_factory() as db:
                db.execute(text("SELECT 1"))
        except Exception as exc:
            logging.getLogger("margdarshak.backend").warning("Health check DB error: %s", exc)
            db_status = "unavailable"

        return {
            "status": "healthy" if db_status == "connected" else "degraded",
            "database": db_status,
            "service": settings.app_name,
            "version": settings.app_version,
            "contract_version": CONTRACT_VERSION,
            "timestamp": utc_now_iso(),
        }

    application.include_router(events_router, prefix=settings.api_v1_prefix)
    application.include_router(devices_router, prefix=settings.api_v1_prefix)
    application.include_router(work_orders_router, prefix=settings.api_v1_prefix)
    application.include_router(analytics_router, prefix=settings.api_v1_prefix)

    return application


app = get_app()


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", os.getenv("APP_PORT", "8000")))
    reload_enabled = os.getenv("APP_DEBUG", "false").lower() == "true"
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=reload_enabled)
