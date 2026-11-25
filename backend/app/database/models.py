"""
MargDarshak Backend - SQLAlchemy Database Models

Supports both local SQLite (for zero-config development & integration testing)
and PostgreSQL / PostGIS (for municipal production deployments).
Preserves the full JSON envelope alongside indexed relational and spatial columns
so future Edge AI fields in `attributes` or extended payloads are never lost.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    """SQLAlchemy 2.0 declarative base."""


class DeviceRecord(Base):
    """
    Registered or auto-discovered Edge AI bus devices.
    Maps to Frontend `DeviceSummary`.
    """

    __tablename__ = "devices"

    device_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    bus_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    last_seen: Mapped[str] = mapped_column(String(64), nullable=False)
    pending_queue_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    speed_kmh: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    heading_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    camera_preview_url: Mapped[Optional[str]] = mapped_column(String(512), nullable=True)
    metadata_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    registered_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )


class EventRecord(Base):
    """
    Central event persistence table.

    Enforces idempotency via primary key on `event_id` (API Contract Section 10).
    Indexes key filter dimensions (`event_type`, `module`, `severity`, `bus_id`,
    `event_time`, `latitude`, `longitude`, `confidence`) for fast dashboard queries
    while storing the complete validated JSON envelope in `raw_envelope_json`
    to guarantee 100% fidelity for arbitrary future extension fields.
    """

    __tablename__ = "events"

    event_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    schema_version: Mapped[str] = mapped_column(String(32), nullable=False, default="1.0.0")
    event_type: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    event_time: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    received_at: Mapped[str] = mapped_column(String(64), nullable=False)

    device_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    bus_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)

    camera_id: Mapped[str] = mapped_column(String(64), nullable=False)
    module: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    model_name: Mapped[str] = mapped_column(String(128), nullable=False)
    model_version: Mapped[str] = mapped_column(String(64), nullable=False)

    latitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    longitude: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    accuracy_m: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    speed_kmh: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    heading_deg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    severity: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False, index=True)

    attributes_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    evidence_available: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    contains_license_plate: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    contains_personal_data: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    # Full validated JSON payload for round-trip schema guarantees and future fields
    raw_envelope_json: Mapped[str] = mapped_column(Text, nullable=False)

    detections: Mapped[list["DetectionRecord"]] = relationship(
        "DetectionRecord",
        back_populates="event",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    __table_args__ = (
        Index("idx_events_spatial", "latitude", "longitude"),
        Index("idx_events_module_severity", "module", "severity"),
        Index("idx_events_time_desc", "event_time"),
    )


class DetectionRecord(Base):
    """Individual model detections attached to an event."""

    __tablename__ = "detections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(
        String(128), ForeignKey("events.event_id", ondelete="CASCADE"), nullable=False, index=True
    )
    detection_id: Mapped[str] = mapped_column(String(128), nullable=False)
    class_name: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    bbox_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    track_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)

    event: Mapped[EventRecord] = relationship("EventRecord", back_populates="detections")
