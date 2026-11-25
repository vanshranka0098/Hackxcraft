"""
MargDarshak Backend - Analytics & Municipal Reports Router (`/api/v1/analytics` & `/api/v1/reports`)

Implements:
- `GET /api/v1/analytics/traffic` (Traffic & vehicle count summaries + avg speed)
- `GET /api/v1/analytics/hotspots` (Spatially clustered multi-bus hazard hotspots)
- `GET /api/v1/analytics/road-condition` (Road & infrastructure defect summaries + 0-100 Road Health Score)
- `GET /api/v1/reports` & `POST /api/v1/reports` & `DELETE /api/v1/reports/{report_id}` (Persisted Reports CRUD for ReportsPage)
- `GET /api/v1/reports/summary` (Full JSON executive dashboard report)
- `GET /api/v1/reports/export.csv` (Downloadable CSV report for municipal work orders)
"""

from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.session import get_db
from app.schemas.event import (
    DashboardOverviewReportSchema,
    GeneratedReportCreateRequestSchema,
    GeneratedReportResponseSchema,
    HotspotClusterSchema,
    RoadConditionAnalyticsResponseSchema,
    TrafficAnalyticsResponseSchema,
)
from app.services.event_service import (
    compute_road_condition_analytics,
    compute_spatial_hotspots,
    compute_traffic_analytics,
    create_persisted_report,
    delete_persisted_report,
    generate_dashboard_report,
    generate_events_csv,
    list_persisted_reports,
)

router = APIRouter(tags=["Analytics & Reports"])


@router.get(
    "/analytics/traffic",
    response_model=TrafficAnalyticsResponseSchema,
    summary="Retrieve aggregated traffic and safety analytics",
)
def get_traffic_analytics(
    db: Session = Depends(get_db),
) -> TrafficAnalyticsResponseSchema:
    return compute_traffic_analytics(db)


@router.get(
    "/analytics/hotspots",
    response_model=List[HotspotClusterSchema],
    summary="Retrieve spatially clustered incident and defect hotspots",
)
def get_hotspots(
    radius_m: Optional[float] = Query(
        default=None, gt=0.0, le=5000.0, description="Clustering radius in meters"
    ),
    module: Optional[str] = Query(default=None),
    event_type: Optional[str] = Query(default=None),
    min_reports: int = Query(default=1, ge=1),
    db: Session = Depends(get_db),
) -> List[HotspotClusterSchema]:
    effective_radius = radius_m or get_settings().hotspot_cluster_radius_m
    return compute_spatial_hotspots(
        db,
        radius_m=effective_radius,
        module=module,
        event_type=event_type,
        min_reports=min_reports,
    )


@router.get(
    "/analytics/road-condition",
    response_model=RoadConditionAnalyticsResponseSchema,
    summary="Retrieve road defect and infrastructure maintenance analytics including Road Health Score",
)
def get_road_condition_analytics(
    db: Session = Depends(get_db),
) -> RoadConditionAnalyticsResponseSchema:
    return compute_road_condition_analytics(db)


@router.get(
    "/reports",
    response_model=List[GeneratedReportResponseSchema],
    summary="List all generated municipal reports",
)
def get_generated_reports(
    report_type: Optional[str] = Query(default=None, alias="type"),
    db: Session = Depends(get_db),
) -> List[GeneratedReportResponseSchema]:
    return list_persisted_reports(db, report_type=report_type)


@router.post(
    "/reports",
    response_model=GeneratedReportResponseSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Generate and persist a new municipal report for ReportsPage",
)
def post_generated_report(
    payload: GeneratedReportCreateRequestSchema,
    db: Session = Depends(get_db),
) -> GeneratedReportResponseSchema:
    return create_persisted_report(db, payload)


@router.delete(
    "/reports/{report_id}",
    summary="Delete a generated report by ID",
)
def remove_generated_report(
    report_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, str]:
    deleted = delete_persisted_report(db, report_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Report '{report_id}' not found",
        )
    return {"status": "deleted", "id": report_id}


@router.get(
    "/reports/summary",
    response_model=DashboardOverviewReportSchema,
    summary="Generate an executive municipal intelligence report in JSON format",
)
def get_dashboard_report(
    module: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    bus_id: Optional[str] = Query(default=None),
    from_time: Optional[str] = Query(default=None),
    to_time: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> DashboardOverviewReportSchema:
    return generate_dashboard_report(
        db,
        module=module,
        severity=severity,
        bus_id=bus_id,
        from_time=from_time,
        to_time=to_time,
    )


@router.get(
    "/reports/export.csv",
    response_class=PlainTextResponse,
    summary="Export filtered events as a downloadable CSV report for municipal work orders",
)
def export_events_csv_report(
    module: Optional[str] = Query(default=None),
    severity: Optional[str] = Query(default=None),
    bus_id: Optional[str] = Query(default=None),
    from_time: Optional[str] = Query(default=None),
    to_time: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> PlainTextResponse:
    csv_text = generate_events_csv(
        db,
        module=module,
        severity=severity,
        bus_id=bus_id,
        from_time=from_time,
        to_time=to_time,
    )
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="margdarshak_report.csv"'},
    )
