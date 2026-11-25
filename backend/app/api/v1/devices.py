"""
MargDarshak Backend - Fleet & Devices REST Router (`/api/v1/devices`)

Implements:
- `GET /api/v1/devices` (List all active/degraded/offline bus edge devices for FleetStatusPanel, LiveBusLayer & FleetPage)
- `POST /api/v1/devices/heartbeat` (Receive heartbeat & live GPS telemetry from Edge AI units)
- `PATCH /api/v1/devices/{device_id}` (Edit bus license plate, route, or status from FleetPage)
- `DELETE /api/v1/devices/{device_id}` (Remove bus from fleet registry from FleetPage)
"""

from __future__ import annotations

from typing import Dict, List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.event import (
    DeviceHeartbeatRequestSchema,
    DeviceSummarySchema,
    DeviceUpdateRequestSchema,
)
from app.services.event_service import (
    delete_device_record,
    list_devices,
    record_device_heartbeat,
    update_device_details,
)

router = APIRouter(prefix="/devices", tags=["Devices"])


@router.get(
    "",
    response_model=List[DeviceSummarySchema],
    summary="List all registered and discovered Edge AI bus devices",
)
def get_devices(db: Session = Depends(get_db)) -> List[DeviceSummarySchema]:
    """Return fleet telemetry list consumed by Frontend `fetchDevices()` and `FleetPage`."""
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


@router.patch(
    "/{device_id}",
    response_model=DeviceSummarySchema,
    summary="Update bus license plate, route, or status (FleetPage bus editor)",
)
def patch_device(
    device_id: str,
    payload: DeviceUpdateRequestSchema,
    db: Session = Depends(get_db),
) -> DeviceSummarySchema:
    updated = update_device_details(db, device_id, payload)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device or Bus '{device_id}' not found",
        )
    return updated


@router.delete(
    "/{device_id}",
    summary="Delete a bus device record from the fleet registry (FleetPage delete dialog)",
)
def delete_device(
    device_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, str]:
    deleted = delete_device_record(db, device_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Device or Bus '{device_id}' not found",
        )
    return {"status": "deleted", "device_id": device_id}
