"""
MargDarshak Backend - Fleet & Devices REST Router (`/api/v1/devices`)

Implements:
- `GET /api/v1/devices` (List all active/degraded/offline bus edge devices for FleetStatusPanel & LiveBusLayer)
- `POST /api/v1/devices/heartbeat` (Receive heartbeat & live GPS telemetry from Edge AI units)
"""

from __future__ import annotations

from typing import List

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.event import DeviceHeartbeatRequestSchema, DeviceSummarySchema
from app.services.event_service import list_devices, record_device_heartbeat

router = APIRouter(prefix="/devices", tags=["Devices"])


@router.get(
    "",
    response_model=List[DeviceSummarySchema],
    summary="List all registered and discovered Edge AI bus devices",
)
def get_devices(db: Session = Depends(get_db)) -> List[DeviceSummarySchema]:
    """Return fleet telemetry list consumed by Frontend `fetchDevices()`."""
    return list_devices(db)


@router.post(
    "/heartbeat",
    response_model=DeviceSummarySchema,
    status_code=status.HTTP_200_OK,
    summary="Record Edge AI device heartbeat, queue depth, and live GPS position",
)
def post_device_heartbeat(
    payload: DeviceHeartbeatRequestSchema,
    db: Session = Depends(get_db),
) -> DeviceSummarySchema:
    """Upsert device health, outbox queue count, and current bus location."""
    return record_device_heartbeat(db, payload)
