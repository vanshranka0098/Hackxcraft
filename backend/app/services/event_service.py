"""
MargDarshak Backend - Core Business Services

Implements:
1. Idempotent event ingestion (single & batch) with automatic device state tracking.
2. Multi-dimensional & geospatial bounding-box event querying + defect status updates.
3. Fleet device management (heartbeats, PATCH bus metadata/license plate/route, DELETE bus).
4. Work Orders CRUD (`create_work_order`, `list_work_orders`, `update_work_order`, `delete_work_order`).
5. Spatial hotspot clustering, Road Health Score (0-100), and Persisted Reports CRUD + CSV export.
"""

from __future__ import annotations

import csv
import io
import json
import math
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    DetectionRecord,
    DeviceRecord,
    EventRecord,
    GeneratedReportRecord,
    WorkOrderRecord,
)
from app.schemas.event import (
    BatchIngestionResponseSchema,
    BatchItemResultSchema,
    DashboardOverviewReportSchema,
    DeviceHeartbeatRequestSchema,
    DeviceSummarySchema,
    DeviceUpdateRequestSchema,
    ErrorDetailSchema,
    EventEnvelopeSchema,
    EventIngestionAckSchema,
    GeneratedReportCreateRequestSchema,
    GeneratedReportResponseSchema,
    HotspotClusterSchema,
    LocationSchema,
    RoadConditionAnalyticsResponseSchema,
    TrafficAnalyticsResponseSchema,
    WorkOrderCreateRequestSchema,
    WorkOrderResponseSchema,
    WorkOrderUpdateRequestSchema,
    utc_now_iso,
)

SEVERITY_RANK: Dict[str, int] = {
    "info": 1,
    "low": 2,
    "medium": 3,
    "high": 4,
    "critical": 5,
}
RANK_TO_SEVERITY: Dict[int, str] = {v: k for k, v in SEVERITY_RANK.items()}

DEFAULT_BUS_METADATA: Dict[str, Tuple[str, str]] = {
    "BUS-102": ("Route 1 - City Center", "GJ05 LC 3525"),
    "BUS-204": ("Route 2 - SG Highway", "GJ05 LM 1728"),
    "BUS-309": ("Route 3 - Sabarmati Ring", "GJ01 BV 8841"),
}


def haversine_distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Return distance in meters between two WGS84 coordinates."""
    earth_radius_m = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    return 2.0 * earth_radius_m * math.atan2(math.sqrt(a), math.sqrt(1.0 - a))


def compute_health_score_and_rating(
    unresolved_weights: float,
) -> Tuple[int, Literal["Good", "Fair", "Poor"]]:
    """
    Compute a 0-100 municipal Road Health Score from unresolved defect severity weights.
    """
    score = max(15, min(100, int(round(100.0 - unresolved_weights))))
    if score >= 75:
        rating: Literal["Good", "Fair", "Poor"] = "Good"
    elif score >= 50:
        rating = "Fair"
    else:
        rating = "Poor"
    return score, rating


def _upsert_device_from_event(
    db: Session,
    envelope: EventEnvelopeSchema,
    received_at: str,
) -> None:
    """Create or update DeviceRecord when an event arrives from an edge unit."""
    device = db.get(DeviceRecord, envelope.device.device_id)
    default_route, default_plate = DEFAULT_BUS_METADATA.get(
        envelope.device.bus_id,
        (f"Route - {envelope.device.bus_id}", f"GJ01 {envelope.device.bus_id.replace('-', ' ')}"),
    )
    if device is None:
        device = DeviceRecord(
            device_id=envelope.device.device_id,
            bus_id=envelope.device.bus_id,
            route=default_route,
            license_plate=default_plate,
            status="active",
            last_seen=received_at,
            pending_queue_count=0,
        )
        db.add(device)
    else:
        device.bus_id = envelope.device.bus_id
        device.last_seen = received_at
        if device.status == "offline":
            device.status = "active"

    if envelope.location is not None:
        device.latitude = envelope.location.latitude
        device.longitude = envelope.location.longitude
        device.accuracy_m = envelope.location.accuracy_m
        device.speed_kmh = envelope.location.speed_kmh
        device.heading_deg = envelope.location.heading_deg


def ingest_single_event(
    db: Session,
    raw_payload: Dict[str, Any],
    idempotency_key: Optional[str] = None,
) -> Tuple[EventIngestionAckSchema, bool]:
    """
    Validate and persist a single event with idempotency enforcement.
    """
    envelope = EventEnvelopeSchema.model_validate(raw_payload)

    if idempotency_key and idempotency_key.strip():
        try:
            normalized_header_key = str(uuid.UUID(idempotency_key.strip()))
        except ValueError as exc:
            raise ValueError(
                f"Idempotency-Key header '{idempotency_key}' must be a valid UUID"
            ) from exc
        if normalized_header_key != envelope.event_id:
            raise ValueError(
                f"Idempotency-Key header '{normalized_header_key}' does not match "
                f"payload event_id '{envelope.event_id}'"
            )

    existing = db.get(EventRecord, envelope.event_id)
    if existing is not None:
        return (
            EventIngestionAckSchema(
                status="accepted",
                event_id=existing.event_id,
                duplicate=True,
                received_at=existing.received_at,
            ),
            False,
        )

    received_at = utc_now_iso()
    serialized_dict = envelope.model_dump(mode="json")

    raw_status = (
        envelope.attributes.get("review_status")
        if isinstance(envelope.attributes, dict)
        else None
    )
    review_status = (
        raw_status if raw_status in ("New", "In progress", "Resolved") else "New"
    )

    event_row = EventRecord(
        event_id=envelope.event_id,
        schema_version=envelope.schema_version,
        event_type=envelope.event_type,
        event_time=envelope.event_time,
        received_at=received_at,
        device_id=envelope.device.device_id,
        bus_id=envelope.device.bus_id,
        camera_id=envelope.source.camera_id,
        module=envelope.source.module,
        model_name=envelope.source.model_name,
        model_version=envelope.source.model_version,
        latitude=envelope.location.latitude if envelope.location else None,
        longitude=envelope.location.longitude if envelope.location else None,
        accuracy_m=envelope.location.accuracy_m if envelope.location else None,
        speed_kmh=envelope.location.speed_kmh if envelope.location else None,
        heading_deg=envelope.location.heading_deg if envelope.location else None,
        severity=envelope.severity,
        confidence=envelope.confidence,
        review_status=review_status,
        attributes_json=(
            json.dumps(envelope.attributes) if envelope.attributes is not None else None
        ),
        evidence_available=envelope.evidence.available,
        contains_license_plate=envelope.privacy.contains_license_plate,
        contains_personal_data=envelope.privacy.contains_personal_data,
        raw_envelope_json=json.dumps(serialized_dict),
    )

    for det in envelope.detections:
        event_row.detections.append(
            DetectionRecord(
                event_id=envelope.event_id,
                detection_id=det.detection_id,
                class_name=det.class_name,
                confidence=det.confidence,
                bbox_json=json.dumps(det.bbox.model_dump(mode="json")) if det.bbox else None,
                track_id=det.track_id,
            )
        )

    db.add(event_row)
    _upsert_device_from_event(db, envelope, received_at)
    db.commit()

    return (
        EventIngestionAckSchema(
            status="accepted",
            event_id=envelope.event_id,
            duplicate=False,
            received_at=received_at,
        ),
        True,
    )


def ingest_event_batch(
    db: Session,
    events: List[Dict[str, Any]],
) -> BatchIngestionResponseSchema:
    """
    Process a batch of offline-queued events individually (API Contract Section 10).
    """
    results: List[BatchItemResultSchema] = []
    accepted_count = 0
    duplicate_count = 0
    rejected_count = 0

    for item in events:
        candidate_id = item.get("event_id") if isinstance(item, dict) else None
        try:
            ack, is_new = ingest_single_event(db, item)
            accepted_count += 1
            if not is_new:
                duplicate_count += 1
            results.append(
                BatchItemResultSchema(
                    event_id=ack.event_id,
                    status="accepted",
                    duplicate=ack.duplicate,
                    received_at=ack.received_at,
                )
            )
        except (ValidationError, ValueError) as exc:
            db.rollback()
            rejected_count += 1
            results.append(
                BatchItemResultSchema(
                    event_id=str(candidate_id) if candidate_id else None,
                    status="rejected",
                    duplicate=False,
                    error=ErrorDetailSchema(
                        code="SCHEMA_VALIDATION_FAILED",
                        message=str(exc),
                        retryable=False,
                    ),
                )
            )

    return BatchIngestionResponseSchema(
        total_submitted=len(events),
        accepted_count=accepted_count,
        duplicate_count=duplicate_count,
        rejected_count=rejected_count,
        results=results,
    )


def _deserialize_event_row(row: EventRecord) -> Dict[str, Any]:
    data = json.loads(row.raw_envelope_json)
    attrs = dict(data.get("attributes") or {})
    attrs["review_status"] = row.review_status
    data["attributes"] = attrs
    data["review_status"] = row.review_status
    return data


def query_events(
    db: Session,
    *,
    event_type: Optional[str] = None,
    module: Optional[str] = None,
    severity: Optional[str] = None,
    bus_id: Optional[str] = None,
    device_id: Optional[str] = None,
    review_status: Optional[str] = None,
    min_confidence: Optional[float] = None,
    from_time: Optional[str] = None,
    to_time: Optional[str] = None,
    min_lat: Optional[float] = None,
    max_lat: Optional[float] = None,
    min_lon: Optional[float] = None,
    max_lon: Optional[float] = None,
    limit: int = 50,
    offset: int = 0,
) -> Tuple[List[Dict[str, Any]], int]:
    """
    Query events with full support for Frontend filter parameters, pagination,
    review_status, and geospatial bounding-box queries.
    """
    conditions = []
    if event_type:
        conditions.append(EventRecord.event_type == event_type)
    if module:
        conditions.append(EventRecord.module == module)
    if severity:
        conditions.append(EventRecord.severity == severity)
    if bus_id:
        conditions.append(func.lower(EventRecord.bus_id).contains(bus_id.lower()))
    if device_id:
        conditions.append(EventRecord.device_id == device_id)
    if review_status:
        conditions.append(EventRecord.review_status == review_status)
    if min_confidence is not None:
        conditions.append(EventRecord.confidence >= min_confidence)
    if from_time:
        conditions.append(EventRecord.event_time >= from_time)
    if to_time:
        conditions.append(EventRecord.event_time <= to_time)
    if min_lat is not None:
        conditions.append(EventRecord.latitude.is_not(None))
        conditions.append(EventRecord.latitude >= min_lat)
    if max_lat is not None:
        conditions.append(EventRecord.latitude.is_not(None))
        conditions.append(EventRecord.latitude <= max_lat)
    if min_lon is not None:
        conditions.append(EventRecord.longitude.is_not(None))
        conditions.append(EventRecord.longitude >= min_lon)
    if max_lon is not None:
        conditions.append(EventRecord.longitude.is_not(None))
        conditions.append(EventRecord.longitude <= max_lon)

    count_stmt = select(func.count()).select_from(EventRecord)
    if conditions:
        count_stmt = count_stmt.where(*conditions)
    total = int(db.execute(count_stmt).scalar_one())

    data_stmt = (
        select(EventRecord)
        .order_by(EventRecord.event_time.desc(), EventRecord.received_at.desc())
        .limit(limit)
        .offset(offset)
    )
    if conditions:
        data_stmt = data_stmt.where(*conditions)

    rows = db.execute(data_stmt).scalars().all()
    items = [_deserialize_event_row(row) for row in rows]
    return items, total


def get_event_by_id(db: Session, event_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve a single event envelope by event_id."""
    row = db.get(EventRecord, event_id)
    if row is None:
        return None
    return _deserialize_event_row(row)


def update_event_review_status(
    db: Session,
    event_id: str,
    review_status: str,
) -> Optional[Dict[str, Any]]:
    """Update municipal defect review status ('New', 'In progress', 'Resolved')."""
    row = db.get(EventRecord, event_id)
    if row is None:
        return None
    row.review_status = review_status
    db.commit()
    db.refresh(row)
    return _deserialize_event_row(row)


def record_device_heartbeat(
    db: Session,
    payload: DeviceHeartbeatRequestSchema,
) -> DeviceSummarySchema:
    """Update or register an Edge AI device heartbeat."""
    now_iso = utc_now_iso()
    device = db.get(DeviceRecord, payload.device_id)
    default_route, default_plate = DEFAULT_BUS_METADATA.get(
        payload.bus_id,
        (f"Route - {payload.bus_id}", f"GJ01 {payload.bus_id.replace('-', ' ')}"),
    )
    if device is None:
        device = DeviceRecord(
            device_id=payload.device_id,
            bus_id=payload.bus_id,
            route=payload.route or default_route,
            license_plate=payload.license_plate or default_plate,
            status=payload.status,
            last_seen=now_iso,
            pending_queue_count=payload.pending_queue_count,
        )
        db.add(device)
    else:
        device.bus_id = payload.bus_id
        if payload.route:
            device.route = payload.route
        if payload.license_plate:
            device.license_plate = payload.license_plate
        device.status = payload.status
        device.last_seen = now_iso
        device.pending_queue_count = payload.pending_queue_count

    if payload.location is not None:
        device.latitude = payload.location.latitude
        device.longitude = payload.location.longitude
        device.accuracy_m = payload.location.accuracy_m
        device.speed_kmh = payload.location.speed_kmh
        device.heading_deg = payload.location.heading_deg

    if payload.camera_preview_url is not None:
        device.camera_preview_url = payload.camera_preview_url

    if payload.metadata is not None:
        device.metadata_json = json.dumps(payload.metadata)

    db.commit()
    db.refresh(device)
    return _device_row_to_schema(device)


def update_device_details(
    db: Session,
    device_id: str,
    payload: DeviceUpdateRequestSchema,
) -> Optional[DeviceSummarySchema]:
    """Update bus metadata (license_plate, route, status) from FleetPage edit dialog."""
    device = db.get(DeviceRecord, device_id)
    if device is None:
        # Also allow lookup by bus_id so FleetPage can pass either device_id or bus_id
        stmt = select(DeviceRecord).where(DeviceRecord.bus_id == device_id)
        device = db.execute(stmt).scalars().first()
    if device is None:
        return None

    if payload.bus_id is not None:
        device.bus_id = payload.bus_id
    if payload.route is not None:
        device.route = payload.route
    if payload.license_plate is not None:
        device.license_plate = payload.license_plate
    if payload.status is not None:
        device.status = payload.status
    if payload.camera_preview_url is not None:
        device.camera_preview_url = payload.camera_preview_url

    db.commit()
    db.refresh(device)
    return _device_row_to_schema(device)


def delete_device_record(db: Session, device_id: str) -> bool:
    """Remove a bus/device from the fleet registry (FleetPage delete dialog)."""
    device = db.get(DeviceRecord, device_id)
    if device is None:
        stmt = select(DeviceRecord).where(DeviceRecord.bus_id == device_id)
        device = db.execute(stmt).scalars().first()
    if device is None:
        return False

    db.delete(device)
    db.commit()
    return True


def list_devices(db: Session) -> List[DeviceSummarySchema]:
    """List all registered/discovered Edge AI devices sorted by bus_id."""
    stmt = select(DeviceRecord).order_by(DeviceRecord.bus_id.asc())
    rows = db.execute(stmt).scalars().all()
    return [_device_row_to_schema(row) for row in rows]


def _device_row_to_schema(row: DeviceRecord) -> DeviceSummarySchema:
    location = None
    if row.latitude is not None and row.longitude is not None:
        location = LocationSchema(
            latitude=row.latitude,
            longitude=row.longitude,
            accuracy_m=row.accuracy_m,
            speed_kmh=row.speed_kmh,
            heading_deg=row.heading_deg,
        )
    metadata = json.loads(row.metadata_json) if row.metadata_json else None
    return DeviceSummarySchema(
        device_id=row.device_id,
        bus_id=row.bus_id,
        route=row.route,
        license_plate=row.license_plate,
        status=row.status,  # type: ignore[arg-type]
        last_seen=row.last_seen,
        pending_queue_count=row.pending_queue_count,
        location=location,
        camera_preview_url=row.camera_preview_url,
        metadata=metadata,
    )


# ---------------------------------------------------------------------------
# Work Orders CRUD Service
# ---------------------------------------------------------------------------


def _format_human_date(dt_or_str: datetime | str) -> str:
    if isinstance(dt_or_str, datetime):
        return dt_or_str.strftime("%b %d, %Y").replace(" 0", " ")
    try:
        parts = dt_or_str.strip().split("-")
        if len(parts) == 3 and len(parts[0]) == 4:
            dt = datetime(int(parts[0]), int(parts[1]), int(parts[2]))
            return dt.strftime("%b %d, %Y").replace(" 0", " ")
    except Exception:
        pass
    return dt_or_str


def _work_order_to_schema(row: WorkOrderRecord) -> WorkOrderResponseSchema:
    return WorkOrderResponseSchema(
        id=row.id,
        issue=row.issue,
        location=row.location,
        issueDate=row.issue_date,
        dueDate=row.due_date,
        status=row.status,  # type: ignore[arg-type]
        gps=row.gps,
        severity=row.severity,
        priority=row.priority,
        recommendedWork=row.recommended_work,
        assignedTo=row.assigned_to,
        notes=row.notes,
        related_event_id=row.related_event_id,
    )


def create_work_order(
    db: Session,
    payload: WorkOrderCreateRequestSchema,
) -> WorkOrderResponseSchema:
    """Create and persist a new municipal maintenance work order."""
    count = int(db.execute(select(func.count()).select_from(WorkOrderRecord)).scalar_one())
    now = datetime.now(timezone.utc)
    wo_id = f"WO-{now.year}-{1000 + count * 10:04d}"
    while db.get(WorkOrderRecord, wo_id) is not None:
        wo_id = f"WO-{now.year}-{uuid.uuid4().hex[:4].upper()}"

    issue_date_str = _format_human_date(now)
    due_date_str = _format_human_date(payload.dueDate)

    row = WorkOrderRecord(
        id=wo_id,
        issue=payload.issue,
        location=payload.location,
        gps=payload.gps,
        severity=payload.severity,
        recommended_work=payload.recommendedWork,
        priority=payload.priority,
        assigned_to=payload.assignedTo,
        issue_date=issue_date_str,
        due_date=due_date_str,
        status="Pending",
        notes=payload.notes,
        related_event_id=payload.related_event_id,
    )
    db.add(row)

    # If linked to an event, automatically advance event status to 'In progress'
    if payload.related_event_id:
        ev_row = db.get(EventRecord, payload.related_event_id)
        if ev_row and ev_row.review_status == "New":
            ev_row.review_status = "In progress"

    db.commit()
    db.refresh(row)
    return _work_order_to_schema(row)


def list_work_orders(
    db: Session,
    status: Optional[str] = None,
    search: Optional[str] = None,
) -> List[WorkOrderResponseSchema]:
    """List work orders sorted newest first."""
    stmt = select(WorkOrderRecord).order_by(WorkOrderRecord.created_at.desc())
    if status and status != "All statuses":
        stmt = stmt.where(WorkOrderRecord.status == status)
    rows = db.execute(stmt).scalars().all()
    items = [_work_order_to_schema(r) for r in rows]
    if search and search.strip():
        q = search.strip().lower()
        items = [
            w
            for w in items
            if q in f"{w.id} {w.issue} {w.location} {w.status}".lower()
        ]
    return items


def get_work_order(db: Session, work_order_id: str) -> Optional[WorkOrderResponseSchema]:
    row = db.get(WorkOrderRecord, work_order_id)
    return _work_order_to_schema(row) if row is not None else None


def update_work_order(
    db: Session,
    work_order_id: str,
    payload: WorkOrderUpdateRequestSchema,
) -> Optional[WorkOrderResponseSchema]:
    row = db.get(WorkOrderRecord, work_order_id)
    if row is None:
        return None
    if payload.status is not None:
        row.status = payload.status
        if row.related_event_id and payload.status == "Completed":
            ev = db.get(EventRecord, row.related_event_id)
            if ev is not None:
                ev.review_status = "Resolved"
    if payload.priority is not None:
        row.priority = payload.priority
    if payload.assignedTo is not None:
        row.assigned_to = payload.assignedTo
    if payload.dueDate is not None:
        row.due_date = _format_human_date(payload.dueDate)
    if payload.notes is not None:
        row.notes = payload.notes

    db.commit()
    db.refresh(row)
    return _work_order_to_schema(row)


def delete_work_order(db: Session, work_order_id: str) -> bool:
    row = db.get(WorkOrderRecord, work_order_id)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


# ---------------------------------------------------------------------------
# Spatial Hotspots, Analytics, Health Score & Reports Service
# ---------------------------------------------------------------------------


def compute_spatial_hotspots(
    db: Session,
    radius_m: float = 25.0,
    module: Optional[str] = None,
    event_type: Optional[str] = None,
    min_reports: int = 1,
) -> List[HotspotClusterSchema]:
    """
    Spatially cluster nearby events of the same event_type within `radius_m` meters.
    """
    stmt = select(EventRecord).where(
        EventRecord.latitude.is_not(None),
        EventRecord.longitude.is_not(None),
    )
    if module:
        stmt = stmt.where(EventRecord.module == module)
    if event_type:
        stmt = stmt.where(EventRecord.event_type == event_type)

    stmt = stmt.order_by(EventRecord.event_time.asc())
    rows = db.execute(stmt).scalars().all()

    clusters: List[Dict[str, Any]] = []

    for row in rows:
        assert row.latitude is not None and row.longitude is not None
        matched_cluster = None
        for cluster in clusters:
            if cluster["event_type"] != row.event_type:
                continue
            dist = haversine_distance_m(
                cluster["lat_sum"] / cluster["count"],
                cluster["lon_sum"] / cluster["count"],
                row.latitude,
                row.longitude,
            )
            if dist <= radius_m:
                matched_cluster = cluster
                break

        if matched_cluster is None:
            clusters.append(
                {
                    "event_type": row.event_type,
                    "module": row.module,
                    "lat_sum": row.latitude,
                    "lon_sum": row.longitude,
                    "count": 1,
                    "buses": {row.bus_id},
                    "max_sev_rank": SEVERITY_RANK.get(row.severity, 1),
                    "conf_sum": row.confidence,
                    "first_seen": row.event_time,
                    "last_seen": row.event_time,
                    "event_ids": [row.event_id],
                }
            )
        else:
            matched_cluster["lat_sum"] += row.latitude
            matched_cluster["lon_sum"] += row.longitude
            matched_cluster["count"] += 1
            matched_cluster["buses"].add(row.bus_id)
            matched_cluster["max_sev_rank"] = max(
                matched_cluster["max_sev_rank"],
                SEVERITY_RANK.get(row.severity, 1),
            )
            matched_cluster["conf_sum"] += row.confidence
            if row.event_time < matched_cluster["first_seen"]:
                matched_cluster["first_seen"] = row.event_time
            if row.event_time > matched_cluster["last_seen"]:
                matched_cluster["last_seen"] = row.event_time
            matched_cluster["event_ids"].append(row.event_id)

    result: List[HotspotClusterSchema] = []
    for idx, c in enumerate(clusters, start=1):
        if c["count"] < min_reports:
            continue
        result.append(
            HotspotClusterSchema(
                cluster_id=f"HS-{idx:04d}",
                event_type=c["event_type"],
                module=c["module"],
                centroid=LocationSchema(
                    latitude=round(c["lat_sum"] / c["count"], 6),
                    longitude=round(c["lon_sum"] / c["count"], 6),
                ),
                radius_m=radius_m,
                report_count=c["count"],
                distinct_buses=len(c["buses"]),
                max_severity=RANK_TO_SEVERITY[c["max_sev_rank"]],  # type: ignore[arg-type]
                avg_confidence=round(c["conf_sum"] / c["count"], 4),
                first_seen=c["first_seen"],
                last_seen=c["last_seen"],
                event_ids=c["event_ids"],
            )
        )

    result.sort(key=lambda item: (item.report_count, SEVERITY_RANK[item.max_severity]), reverse=True)
    return result


def compute_traffic_analytics(db: Session) -> TrafficAnalyticsResponseSchema:
    """Aggregate traffic & safety observations for dashboard charts."""
    stmt = select(EventRecord).where(EventRecord.module == "traffic_safety")
    rows = db.execute(stmt).scalars().all()

    total_vehicles = 0
    congestion_count = 0
    pedestrian_risk_count = 0
    incident_candidate_count = 0
    speed_values: List[float] = []
    vehicle_breakdown: Dict[str, int] = {
        "car": 0,
        "motorcycle": 0,
        "bus": 0,
        "truck": 0,
        "pedestrian": 0,
    }
    by_bus: Dict[str, int] = {}

    for row in rows:
        by_bus[row.bus_id] = by_bus.get(row.bus_id, 0) + 1
        if row.speed_kmh is not None:
            speed_values.append(row.speed_kmh)
        if row.event_type == "traffic.congestion.possible":
            congestion_count += 1
        elif row.event_type == "safety.pedestrian_crossing_risk":
            pedestrian_risk_count += 1
        elif row.event_type == "incident.candidate":
            incident_candidate_count += 1

        attrs = json.loads(row.attributes_json) if row.attributes_json else {}
        if isinstance(attrs, dict):
            if isinstance(attrs.get("count"), int):
                total_vehicles += attrs["count"]
            elif isinstance(attrs.get("vehicle_count"), int):
                total_vehicles += attrs["vehicle_count"]

            vc = attrs.get("vehicle_counts")
            if isinstance(vc, dict):
                for k, v in vc.items():
                    if isinstance(v, int):
                        vehicle_breakdown[k] = vehicle_breakdown.get(k, 0) + v

        for det in row.detections:
            vehicle_breakdown[det.class_name] = vehicle_breakdown.get(det.class_name, 0) + 1
            if "count" not in attrs and "vehicle_count" not in attrs:
                total_vehicles += 1

    avg_speed = round(sum(speed_values) / len(speed_values), 1) if speed_values else 24.0

    return TrafficAnalyticsResponseSchema(
        total_traffic_events=len(rows),
        total_vehicles_counted=total_vehicles,
        congestion_events_count=congestion_count,
        pedestrian_risk_count=pedestrian_risk_count,
        incident_candidate_count=incident_candidate_count,
        avg_speed_kmh=avg_speed,
        vehicle_breakdown=vehicle_breakdown,
        by_bus=by_bus,
        generated_at=utc_now_iso(),
    )


def compute_road_condition_analytics(db: Session) -> RoadConditionAnalyticsResponseSchema:
    """
    Aggregate road defect & infrastructure observations and calculate the 0-100
    Road Health Score for `RoadConditionsPage`.
    """
    stmt = select(EventRecord).where(
        EventRecord.module.in_(["road_defect", "infrastructure"])
    )
    rows = db.execute(stmt).scalars().all()

    road_defects = 0
    infra_defects = 0
    by_event_type: Dict[str, int] = {}
    by_severity: Dict[str, int] = {
        "critical": 0,
        "high": 0,
        "medium": 0,
        "low": 0,
        "info": 0,
    }
    by_status: Dict[str, int] = {
        "New": 0,
        "In progress": 0,
        "Resolved": 0,
    }
    high_priority = 0
    penalty_weights = 0.0

    severity_penalty = {
        "critical": 15.0,
        "high": 10.0,
        "medium": 6.0,
        "low": 3.0,
        "info": 1.0,
    }

    for row in rows:
        if row.module == "road_defect":
            road_defects += 1
        else:
            infra_defects += 1
        by_event_type[row.event_type] = by_event_type.get(row.event_type, 0) + 1
        by_severity[row.severity] = by_severity.get(row.severity, 0) + 1
        by_status[row.review_status] = by_status.get(row.review_status, 0) + 1
        if row.severity in ("high", "critical"):
            high_priority += 1
        if row.review_status != "Resolved":
            penalty_weights += severity_penalty.get(row.severity, 5.0)

    health_score, health_rating = compute_health_score_and_rating(penalty_weights)

    return RoadConditionAnalyticsResponseSchema(
        total_road_defects=road_defects,
        total_infrastructure_defects=infra_defects,
        health_score=health_score,
        health_rating=health_rating,
        by_event_type=by_event_type,
        by_severity=by_severity,
        by_status=by_status,
        high_priority_Action_items=high_priority,
        generated_at=utc_now_iso(),
    )


def generate_dashboard_report(
    db: Session,
    *,
    module: Optional[str] = None,
    severity: Optional[str] = None,
    bus_id: Optional[str] = None,
    from_time: Optional[str] = None,
    to_time: Optional[str] = None,
) -> DashboardOverviewReportSchema:
    """Generate a comprehensive municipal intelligence report (JSON structure)."""
    items, total = query_events(
        db,
        module=module,
        severity=severity,
        bus_id=bus_id,
        from_time=from_time,
        to_time=to_time,
        limit=1000,
        offset=0,
    )
    devices = list_devices(db)
    active_devices = sum(1 for d in devices if d.status == "active")
    road_cond = compute_road_condition_analytics(db)
    wo_count = int(db.execute(select(func.count()).select_from(WorkOrderRecord)).scalar_one())

    by_module: Dict[str, int] = {
        "road_defect": 0,
        "traffic_safety": 0,
        "infrastructure": 0,
        "alpr": 0,
    }
    by_severity: Dict[str, int] = {
        "critical": 0,
        "high": 0,
        "medium": 0,
        "low": 0,
        "info": 0,
    }
    by_event_type: Dict[str, int] = {}
    recent_critical: List[Dict[str, Any]] = []

    for ev in items:
        mod = ev["source"]["module"]
        sev = ev["severity"]
        etype = ev["event_type"]
        by_module[mod] = by_module.get(mod, 0) + 1
        by_severity[sev] = by_severity.get(sev, 0) + 1
        by_event_type[etype] = by_event_type.get(etype, 0) + 1
        if sev in ("high", "critical") and len(recent_critical) < 20:
            recent_critical.append(ev)

    hotspots = compute_spatial_hotspots(db, module=module)

    return DashboardOverviewReportSchema(
        report_id=f"RPT-{uuid.uuid4().hex[:8].upper()}",
        generated_at=utc_now_iso(),
        filters_applied={
            "module": module,
            "severity": severity,
            "bus_id": bus_id,
            "from_time": from_time,
            "to_time": to_time,
        },
        total_events=total,
        active_devices=active_devices,
        health_score=road_cond.health_score,
        health_rating=road_cond.health_rating,
        work_orders_count=wo_count,
        by_module=by_module,
        by_severity=by_severity,
        by_event_type=by_event_type,
        hotspots=hotspots,
        recent_critical_events=recent_critical,
    )


def create_persisted_report(
    db: Session,
    payload: GeneratedReportCreateRequestSchema,
) -> GeneratedReportResponseSchema:
    """Create and persist a report record for `ReportsPage`."""
    count = int(
        db.execute(select(func.count()).select_from(GeneratedReportRecord)).scalar_one()
    )
    report_id = f"R-{1000 + count * 10}"
    while db.get(GeneratedReportRecord, report_id) is not None:
        report_id = f"R-{uuid.uuid4().hex[:4].upper()}"

    now_str = _format_human_date(datetime.now(timezone.utc))
    overview = generate_dashboard_report(db)
    summary_dict = {
        "total_events": overview.total_events,
        "active_devices": overview.active_devices,
        "health_score": overview.health_score,
        "health_rating": overview.health_rating,
        "work_orders_count": overview.work_orders_count,
        "by_module": overview.by_module,
        "by_severity": overview.by_severity,
    }

    row = GeneratedReportRecord(
        id=report_id,
        name=f"{payload.city} ({payload.ward})",
        type=payload.type,
        city=payload.city,
        ward=payload.ward,
        date_range=payload.dateRange,
        date=now_str,
        health_score=overview.health_score,
        summary_json=json.dumps(summary_dict),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return _report_row_to_schema(row)


def list_persisted_reports(
    db: Session,
    report_type: Optional[str] = None,
) -> List[GeneratedReportResponseSchema]:
    stmt = select(GeneratedReportRecord).order_by(GeneratedReportRecord.created_at.desc())
    if report_type and report_type != "All Report Types":
        stmt = stmt.where(GeneratedReportRecord.type == report_type)
    rows = db.execute(stmt).scalars().all()
    return [_report_row_to_schema(r) for r in rows]


def delete_persisted_report(db: Session, report_id: str) -> bool:
    row = db.get(GeneratedReportRecord, report_id)
    if row is None:
        return False
    db.delete(row)
    db.commit()
    return True


def _report_row_to_schema(row: GeneratedReportRecord) -> GeneratedReportResponseSchema:
    return GeneratedReportResponseSchema(
        id=row.id,
        name=row.name,
        type=row.type,  # type: ignore[arg-type]
        date=row.date,
        city=row.city,
        ward=row.ward,
        dateRange=row.date_range,
        health_score=row.health_score,
        summary=json.loads(row.summary_json) if row.summary_json else None,
    )


def generate_events_csv(
    db: Session,
    *,
    module: Optional[str] = None,
    severity: Optional[str] = None,
    bus_id: Optional[str] = None,
    from_time: Optional[str] = None,
    to_time: Optional[str] = None,
) -> str:
    """Export filtered events as a CSV string for municipal work-order sheets."""
    items, _ = query_events(
        db,
        module=module,
        severity=severity,
        bus_id=bus_id,
        from_time=from_time,
        to_time=to_time,
        limit=5000,
        offset=0,
    )
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(
        [
            "event_id",
            "event_type",
            "module",
            "severity",
            "review_status",
            "confidence",
            "event_time",
            "bus_id",
            "device_id",
            "camera_id",
            "latitude",
            "longitude",
            "speed_kmh",
            "detections_count",
        ]
    )
    for ev in items:
        loc = ev.get("location") or {}
        writer.writerow(
            [
                ev.get("event_id"),
                ev.get("event_type"),
                ev.get("source", {}).get("module"),
                ev.get("severity"),
                ev.get("review_status", "New"),
                ev.get("confidence"),
                ev.get("event_time"),
                ev.get("device", {}).get("bus_id"),
                ev.get("device", {}).get("device_id"),
                ev.get("source", {}).get("camera_id"),
                loc.get("latitude", ""),
                loc.get("longitude", ""),
                loc.get("speed_kmh", ""),
                len(ev.get("detections", [])),
            ]
        )
    return buffer.getvalue()


def seed_initial_data_if_empty(db: Session) -> None:
    """
    Seed the 4 canonical event fixtures, baseline work orders, and reports when
    a persistent local database starts empty for the first time.
    """
    existing_events = int(
        db.execute(select(func.count()).select_from(EventRecord)).scalar_one()
    )
    if existing_events > 0:
        return

    examples_dir = Path(__file__).resolve().parents[3] / "shared" / "examples"
    for fname in [
        "pothole_event.json",
        "traffic_count_event.json",
        "infrastructure_defect_event.json",
        "alpr_event.json",
    ]:
        fpath = examples_dir / fname
        if fpath.exists():
            payload = json.loads(fpath.read_text(encoding="utf-8"))
            ingest_single_event(db, payload)

    existing_wos = int(
        db.execute(select(func.count()).select_from(WorkOrderRecord)).scalar_one()
    )
    if existing_wos == 0:
        sample_wos = [
            WorkOrderRecord(
                id="WO-1000",
                issue="Potholes",
                location="CG Road, Ward 5",
                gps="21.1702, 72.8311",
                severity="High",
                recommended_work="Repair / Fill Pothole",
                priority="High",
                assigned_to="Road Maintenance Dept",
                issue_date="Nov 24, 2026",
                due_date="Nov 28, 2026",
                status="Pending",
                notes="Repeated detection by BUS-102.",
                related_event_id="01935f2e-7c8a-7b11-9d2a-123456789abc",
            ),
            WorkOrderRecord(
                id="WO-1010",
                issue="Damaged Signboard",
                location="M.G. Road, A-09",
                gps="21.1625, 72.7924",
                severity="High",
                recommended_work="Install Warning Sign",
                priority="High",
                assigned_to="City Works Team",
                issue_date="Nov 23, 2026",
                due_date="Nov 26, 2026",
                status="Delayed",
                notes="Detected by BUS-309 side camera.",
                related_event_id="01935f2e-9b22-7d33-9a2c-fedcba654321",
            ),
        ]
        for wo in sample_wos:
            db.add(wo)
        db.commit()

    existing_reports = int(
        db.execute(select(func.count()).select_from(GeneratedReportRecord)).scalar_one()
    )
    if existing_reports == 0:
        create_persisted_report(
            db,
            GeneratedReportCreateRequestSchema(
                type="Road Condition",
                city="Ahmedabad",
                ward="Ward 5",
                dateRange="Last 30 days",
            ),
        )
