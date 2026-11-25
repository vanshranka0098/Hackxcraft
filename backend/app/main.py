"""
MargDarshak - Central Backend API Application Entry Point

FastAPI application wiring:
- Lifespan database initialization (`init_db`)
- CORS middleware for Frontend Dashboard integration
- `/health` readiness probe
- `/api/v1/events` (Ingestion, batch sync, filtered queries, event details)
- `/api/v1/devices` (Fleet status & device heartbeats)
- `/api/v1/analytics/*` & `/api/v1/reports/*` (Hotspots, traffic, road-condition, CSV/JSON reports)
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.analytics import router as analytics_router
from app.api.v1.devices import router as devices_router
from app.api.v1.events import router as events_router
from app.core.config import get_settings
from app.database.session import init_db
from app.schemas.event import CONTRACT_VERSION, utc_now_iso


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """Initialize database schema on startup."""
    init_db()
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
            "spatial hotspots, fleet telemetry, and municipal reports."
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

    @application.get("/health", tags=["System"])
    def health_check() -> Dict[str, Any]:
        return {
            "status": "healthy",
            "service": settings.app_name,
            "version": settings.app_version,
            "contract_version": CONTRACT_VERSION,
            "timestamp": utc_now_iso(),
        }

    application.include_router(events_router, prefix=settings.api_v1_prefix)
    application.include_router(devices_router, prefix=settings.api_v1_prefix)
    application.include_router(analytics_router, prefix=settings.api_v1_prefix)

    return application


app = get_app()


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
