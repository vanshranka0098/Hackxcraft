"""
MargDarshak Backend - Events REST Router (`/api/v1/events`)

Implements:
- `POST /api/v1/events` (Single event ingestion with idempotency by `event_id`)
- `POST /api/v1/events/batch` (Batch ingestion for Edge AI SQLiteOutbox sync)
- `GET /api/v1/events` (Paginated & filtered query endpoint for Dashboard)
- `GET /api/v1/events/{event_id}` (Single event lookup for EventDetailsModal)
- `PATCH /api/v1/events/{event_id}/status` (Update municipal defect review_status: New / In progress / Resolved)
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Response, status
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.schemas.event import (
    BatchIngestionRequestSchema,
    BatchIngestionResponseSchema,
    ErrorDetailSchema,
    EventRejectionResponseSchema,
    EventStatusUpdateRequestSchema,
    PaginatedEventsResponseSchema,
)
from app.services.event_service import (
    get_event_by_id,
    ingest_event_batch,
    ingest_single_event,
    query_events,
    update_event_review_status,
)

router = APIRouter(prefix="/events", tags=["Events"])


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Ingest a single Edge AI event envelope (idempotent by event_id)",
)
def post_event(
    response: Response,
    payload: Dict[str, Any] = Body(...),
    idempotency_key: Optional[str] = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
) -> Any:
    """
    Ingest a single event conforming to API Contract v1.0.0.
    Returns HTTP 201 on first ingestion and HTTP 200 if the event_id was already processed.
    Returns HTTP 422 with structured `EventRejectionResponseSchema` on validation failure.
    """
    candidate_event_id = payload.get("event_id") if isinstance(payload, dict) else None
    try:
        ack, is_new = ingest_single_event(db, payload, idempotency_key=idempotency_key)
        response.status_code = status.HTTP_201_CREATED if is_new else status.HTTP_200_OK
        return ack.model_dump(mode="json")
    except (ValidationError, ValueError) as exc:
        db.rollback()
        rejection = EventRejectionResponseSchema(
            status="rejected",
            error=ErrorDetailSchema(
                code="SCHEMA_VALIDATION_FAILED",
                message=str(exc),
                retryable=False,
            ),
            event_id=str(candidate_event_id) if candidate_event_id else None,
        )
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            content=rejection.model_dump(mode="json"),
        )


@router.post(
    "/batch",
    response_model=BatchIngestionResponseSchema,
    status_code=status.HTTP_200_OK,
    summary="Ingest a batch of offline-queued Edge AI events",
)
def post_event_batch(
    batch_request: BatchIngestionRequestSchema,
    db: Session = Depends(get_db),
) -> BatchIngestionResponseSchema:
    """
    Ingest multiple events from an Edge AI outbox flush.
    Validates and commits each event independently so one invalid event never blocks others.
    """
    settings = get_settings()
    if len(batch_request.events) > settings.max_batch_size:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"Batch size {len(batch_request.events)} exceeds maximum {settings.max_batch_size}",
        )
    return ingest_event_batch(db, batch_request.events)


@router.get(
    "",
    response_model=PaginatedEventsResponseSchema,
    summary="Query events with filtering, spatial bounding box, and pagination",
)
def get_events(
    event_type: Optional[str] = Query(default=None, description="Filter by exact event_type"),
    module: Optional[str] = Query(default=None, description="Filter by AI module"),
    severity: Optional[str] = Query(default=None, description="Filter by severity level"),
    bus_id: Optional[str] = Query(default=None, description="Case-insensitive bus_id filter"),
    device_id: Optional[str] = Query(default=None, description="Filter by exact device_id"),
    review_status: Optional[str] = Query(
        default=None, description="Filter by review status ('New', 'In progress', 'Resolved')"
    ),
    min_confidence: Optional[float] = Query(
        default=None, ge=0.0, le=1.0, description="Minimum confidence threshold"
    ),
    from_time: Optional[str] = Query(default=None, description="ISO-8601 UTC start timestamp"),
    to_time: Optional[str] = Query(default=None, description="ISO-8601 UTC end timestamp"),
    min_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    max_lat: Optional[float] = Query(default=None, ge=-90.0, le=90.0),
    min_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    max_lon: Optional[float] = Query(default=None, ge=-180.0, le=180.0),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> PaginatedEventsResponseSchema:
    """
    Return paginated events matching the dashboard's active filters.
    """
    items, total = query_events(
        db,
        event_type=event_type,
        module=module,
        severity=severity,
        bus_id=bus_id,
        device_id=device_id,
        review_status=review_status,
        min_confidence=min_confidence,
        from_time=from_time,
        to_time=to_time,
        min_lat=min_lat,
        max_lat=max_lat,
        min_lon=min_lon,
        max_lon=max_lon,
        limit=limit,
        offset=offset,
    )
    return PaginatedEventsResponseSchema(
        items=items,
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{event_id}",
    summary="Retrieve a single event envelope by event_id",
)
def get_single_event(
    event_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Retrieve complete event details for `EventDetailsModal`."""
    item = get_event_by_id(db, event_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event '{event_id}' not found",
        )
    return item


@router.patch(
    "/{event_id}/status",
    summary="Update municipal review/repair status for an event ('New', 'In progress', 'Resolved')",
)
def patch_event_status(
    event_id: str,
    payload: EventStatusUpdateRequestSchema,
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    """Update defect status on `RoadConditionsPage`."""
    updated = update_event_review_status(db, event_id, payload.review_status)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Event '{event_id}' not found",
        )
    return updated
