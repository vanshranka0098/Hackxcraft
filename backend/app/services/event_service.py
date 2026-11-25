"""
MargDarshak Backend - Core Business Services

Implements:
1. Idempotent event ingestion (single & batch) with automatic device state tracking.
2. Multi-dimensional & geospatial bounding-box event querying.
3. Spatial hotspot clustering (Haversine distance clustering across multiple buses).
4. Traffic, road-condition, and municipal report generation (JSON & CSV).
"""

from __future__ import annotations

import csv
import io
import json
import math
import uuid
from typing import Any, Dict, List, Optional, Tuple

from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import DetectionRecord, DeviceRecord, EventRecord
from app.schemas.event import (
    BatchIngestionResponseSchema,
    BatchItemResultSchema,
    DashboardOverviewReportSchema,
    DeviceHeartbeatRequestSchema,
    DeviceSummarySchema,
    ErrorDetailSchema,
    EventEnvelopeSchema,
    EventIngestionAckSchema,
    HotspotClusterSchema,
    LocationSchema,
    RoadConditionAnalyticsResponseSchema,
    TrafficAnalyticsResponseSchema,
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


def _upsert_device_from_event(
    db: Session,
    envelope: EventEnvelopeSchema,
    received_at: str,
) -> None:
    """Create or update DeviceRecord when an event arrives from an edge unit."""
    device = db.get(DeviceRecord, envelope.device.device_id)
    if device is None:
        device = DeviceRecord(
            device_id=envelope.device.device_id,
            bus_id=envelope.device.bus_id,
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

    Returns:
        (EventIngestionAckSchema, is_newly_created)

    Raises:
        ValueError: If Idempotency-Key header conflicts with payload event_id.
        ValidationError: If payload violates API Contract v1.0.0.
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
    One invalid event never aborts valid events in the same batch.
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


def query_events(
    db: Session,
    *,
    event_type: Optional[str] = None,
    module: Optional[str] = None,
    severity: Optional[str] = None,
    bus_id: Optional[str] = None,
    device_id: Optional[str] = None,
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
    and geospatial bounding-box queries.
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
    items = [json.loads(row.raw_envelope_json) for row in rows]
    return items, total


def get_event_by_id(db: Session, event_id: str) -> Optional[Dict[str, Any]]:
    """Retrieve a single event envelope by event_id."""
    row = db.get(EventRecord, event_id)
    if row is None:
        return None
    return json.loads(row.raw_envelope_json)


def record_device_heartbeat(
    db: Session,
    payload: DeviceHeartbeatRequestSchema,
) -> DeviceSummarySchema:
    """Update or register an Edge AI device heartbeat."""
    now_iso = utc_now_iso()
    device = db.get(DeviceRecord, payload.device_id)
    if device is None:
        device = DeviceRecord(
            device_id=payload.device_id,
            bus_id=payload.bus_id,
            status=payload.status,
            last_seen=now_iso,
            pending_queue_count=payload.pending_queue_count,
        )
        db.add(device)
    else:
        device.bus_id = payload.bus_id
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
        status=row.status,  # type: ignore[arg-type]
        last_seen=row.last_seen,
        pending_queue_count=row.pending_queue_count,
        location=location,
        camera_preview_url=row.camera_preview_url,
        metadata=metadata,
    )


def compute_spatial_hotspots(
    db: Session,
    radius_m: float = 25.0,
    module: Optional[str] = None,
    event_type: Optional[str] = None,
    min_reports: int = 1,
) -> List[HotspotClusterSchema]:
    """
    Spatially cluster nearby events of the same event_type within `radius_m` meters.
    Enables multi-bus hazard confirmation and hotspot heatmap overlays on the dashboard.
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

    return TrafficAnalyticsResponseSchema(
        total_traffic_events=len(rows),
        total_vehicles_counted=total_vehicles,
        congestion_events_count=congestion_count,
        pedestrian_risk_count=pedestrian_risk_count,
        incident_candidate_count=incident_candidate_count,
        vehicle_breakdown=vehicle_breakdown,
        by_bus=by_bus,
        generated_at=utc_now_iso(),
    )


def compute_road_condition_analytics(db: Session) -> RoadConditionAnalyticsResponseSchema:
    """Aggregate road defect & infrastructure observations for municipal maintenance."""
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
    high_priority = 0

    for row in rows:
        if row.module == "road_defect":
            road_defects += 1
        else:
            infra_defects += 1
        by_event_type[row.event_type] = by_event_type.get(row.event_type, 0) + 1
        by_severity[row.severity] = by_severity.get(row.severity, 0) + 1
        if row.severity in ("high", "critical"):
            high_priority += 1

    return RoadConditionAnalyticsResponseSchema(
        total_road_defects=road_defects,
        total_infrastructure_defects=infra_defects,
        by_event_type=by_event_type,
        by_severity=by_severity,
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
        by_module=by_module,
        by_severity=by_severity,
        by_event_type=by_event_type,
        hotspots=hotspots,
        recent_critical_events=recent_critical,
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
