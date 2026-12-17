"""
MargDarshak Backend - Core Configuration & Environment Settings

Manages all runtime configuration via environment variables with safe defaults
for local development and seamless promotion to PostgreSQL/PostGIS production.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import List


def _parse_cors_origins(raw: str) -> List[str]:
    if not raw or not raw.strip():
        return [
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:3000",
            "http://127.0.0.1:3000",
        ]
    if raw.strip() == "*":
        return ["*"]
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


def _normalize_database_url(raw: str) -> str:
    """Normalize Render/Railway postgres:// URLs for SQLAlchemy 2.0 compatibility."""
    if raw.startswith("postgres://"):
        return "postgresql://" + raw[len("postgres://") :]
    return raw


@dataclass(frozen=True)
class Settings:
    """Centralized application settings loaded from environment variables."""

    app_name: str = field(
        default_factory=lambda: os.getenv("APP_NAME", "MargDarshak Central Platform API")
    )
    app_version: str = field(
        default_factory=lambda: os.getenv("APP_VERSION", "1.0.0")
    )
    api_v1_prefix: str = "/api/v1"
    environment: str = field(
        default_factory=lambda: os.getenv("ENVIRONMENT", "development")
    )
    database_url: str = field(
        default_factory=lambda: _normalize_database_url(
            os.getenv(
                "DATABASE_URL",
                f"sqlite:///{(Path(__file__).resolve().parents[2] / 'margdarshak_backend.db').as_posix()}",
            )
        )
    )
    cors_origins: List[str] = field(
        default_factory=lambda: _parse_cors_origins(
            os.getenv("CORS_ORIGINS") or os.getenv("ALLOWED_ORIGINS", "")
        )
    )
    device_api_key: str = field(
        default_factory=lambda: os.getenv("DEVICE_API_KEY", "")
    )
    require_device_auth: bool = field(
        default_factory=lambda: os.getenv("REQUIRE_DEVICE_AUTH", "false").lower() == "true"
    )
    hotspot_cluster_radius_m: float = field(
        default_factory=lambda: float(os.getenv("HOTSPOT_CLUSTER_RADIUS_M", "25.0"))
    )
    max_batch_size: int = field(
        default_factory=lambda: int(os.getenv("MAX_BATCH_SIZE", "500"))
    )


def get_settings() -> Settings:
    """Return a fresh Settings instance reflecting current environment variables."""
    return Settings()
