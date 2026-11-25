"""
MargDarshak Backend - SQLAlchemy Database Models

Supports both local SQLite (for zero-config development & integration testing)
and PostgreSQL / PostGIS (for municipal production deployments).
Includes:
- `DeviceRecord` (Fleet buses, routes, license plates, GPS location, queue health)
- `EventRecord` & `DetectionRecord` (Idempotent Edge AI observations + review status)
- `WorkOrderRecord` (Municipal repair work orders CRUD)
- `GeneratedReportRecord` (Persisted municipal reports CRUD)
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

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
    Maps to Frontend `DeviceSummary` and ProjectBroad `FleetPage` BusRecord.
    """

    __tablename__ = "devices"

    device_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    bus_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    route: Mapped[str] = mapped_column(
        String(256), nullable=False, default="Route 1 - City Center"
    )
    license_plate: Mapped[str] = mapped_column(
        String(64), nullable=False, default="GJ01 BUS 0102"
    )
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
    Tracks municipal review/repair lifecycle via `review_status` ('New', 'In progress', 'Resolved').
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
    review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="New", index=True
    )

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


class WorkOrderRecord(Base):
    """
    Municipal Maintenance Work Orders created from detected road/infrastructure defects.
    Backs `CreateWorkOrderDialog` and `WorkOrderPage`.
    """

    __tablename__ = "work_orders"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    issue: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    location: Mapped[str] = mapped_column(String(256), nullable=False)
    gps: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    severity: Mapped[str] = mapped_column(String(32), nullable=False, default="High")
    recommended_work: Mapped[str] = mapped_column(
        String(256), nullable=False, default="Repair / Fill Pothole"
    )
    priority: Mapped[str] = mapped_column(String(32), nullable=False, default="High")
    assigned_to: Mapped[str] = mapped_column(
        String(128), nullable=False, default="Road Maintenance Dept"
    )
    issue_date: Mapped[str] = mapped_column(String(64), nullable=False)
    due_date: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default="Pending", index=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    related_event_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )


class GeneratedReportRecord(Base):
    """
    Persisted Municipal Reports generated from the Dashboard `ReportsPage`.
    """

    __tablename__ = "generated_reports"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    city: Mapped[str] = mapped_column(String(128), nullable=False, default="Ahmedabad")
    ward: Mapped[str] = mapped_column(String(64), nullable=False, default="All Wards")
    date_range: Mapped[str] = mapped_column(String(64), nullable=False, default="Last 30 days")
    date: Mapped[str] = mapped_column(String(64), nullable=False)
    health_score: Mapped[int] = mapped_column(Integer, nullable=False, default=75)
    summary_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=_utc_now
    )
