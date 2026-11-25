"""
MargDarshak Backend - Work Orders CRUD Router (`/api/v1/work-orders`)

Implements full database persistence for `CreateWorkOrderDialog` and `WorkOrderPage`:
- `GET /api/v1/work-orders`
- `POST /api/v1/work-orders`
- `GET /api/v1/work-orders/{work_order_id}`
- `PATCH /api/v1/work-orders/{work_order_id}`
- `DELETE /api/v1/work-orders/{work_order_id}`
"""

from __future__ import annotations

from typing import Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database.session import get_db
from app.schemas.event import (
    WorkOrderCreateRequestSchema,
    WorkOrderResponseSchema,
    WorkOrderUpdateRequestSchema,
)
from app.services.event_service import (
    create_work_order,
    delete_work_order,
    get_work_order,
    list_work_orders,
    update_work_order,
)

router = APIRouter(prefix="/work-orders", tags=["Work Orders"])


@router.get(
    "",
    response_model=List[WorkOrderResponseSchema],
    summary="List all municipal maintenance work orders",
)
def get_all_work_orders(
    status_filter: Optional[str] = Query(default=None, alias="status"),
    search: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
) -> List[WorkOrderResponseSchema]:
    return list_work_orders(db, status=status_filter, search=search)


@router.post(
    "",
    response_model=WorkOrderResponseSchema,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new municipal repair work order",
)
def post_work_order(
    payload: WorkOrderCreateRequestSchema,
    db: Session = Depends(get_db),
) -> WorkOrderResponseSchema:
    return create_work_order(db, payload)


@router.get(
    "/{work_order_id}",
    response_model=WorkOrderResponseSchema,
    summary="Retrieve a single work order by ID",
)
def get_single_work_order(
    work_order_id: str,
    db: Session = Depends(get_db),
) -> WorkOrderResponseSchema:
    wo = get_work_order(db, work_order_id)
    if wo is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Work order '{work_order_id}' not found",
        )
    return wo


@router.patch(
    "/{work_order_id}",
    response_model=WorkOrderResponseSchema,
    summary="Update work order status ('Pending', 'Delayed', 'Completed') or details",
)
def patch_work_order(
    work_order_id: str,
    payload: WorkOrderUpdateRequestSchema,
    db: Session = Depends(get_db),
) -> WorkOrderResponseSchema:
    updated = update_work_order(db, work_order_id, payload)
    if updated is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Work order '{work_order_id}' not found",
        )
    return updated


@router.delete(
    "/{work_order_id}",
    summary="Delete a work order by ID",
)
def remove_work_order(
    work_order_id: str,
    db: Session = Depends(get_db),
) -> Dict[str, str]:
    deleted = delete_work_order(db, work_order_id)
    if not deleted:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Work order '{work_order_id}' not found",
        )
    return {"status": "deleted", "id": work_order_id}
