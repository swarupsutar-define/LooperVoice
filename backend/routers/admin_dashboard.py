"""
admin_dashboard.py — Live calls, dashboard summary, and registry management.

Endpoints:
  GET  /admin/live                    — in-progress calls (in-memory)
  GET  /admin/dashboard/summary       — metrics: active calls, today count, totals, recent activity
  GET  /admin/registry                — paginated registry list (search + status filter)
  POST /admin/registry                — create registry entry
  PUT  /admin/registry/{entry_id}     — update registry entry
  DELETE /admin/registry/{entry_id}   — delete registry entry
"""

import asyncio
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from jose import JWTError, jwt
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from models import CallLog
from models.ivr_phone_registry import IvrPhoneRegistry
from routers.admin_calls import get_current_user
from schemas import (
    CreateRegistryRequest,
    DashboardActivity,
    DashboardSummaryResponse,
    LiveCallItem,
    LiveCallsResponse,
    RegistryItem,
    RegistryListResponse,
    UpdateRegistryRequest,
)
from services.call_log_service import call_log_service

logger = logging.getLogger(__name__)

router = APIRouter(tags=["dashboard"])


# ── Live Calls ─────────────────────────────────────────────────────────────────

@router.get("/live", response_model=LiveCallsResponse)
async def get_live_calls(
    _user: str = Depends(get_current_user),
) -> LiveCallsResponse:
    now = datetime.utcnow()
    calls = []
    for call_sid, meta in call_log_service._call_meta.items():
        started = meta.get("started_at")
        duration = int((now - started).total_seconds()) if started else 0
        calls.append(
            LiveCallItem(
                call_sid=call_sid,
                caller_number=meta.get("caller_number", ""),
                called_number=meta.get("called_number", ""),
                club_id=meta.get("club_id", 0),
                course_id=meta.get("course_id", 0),
                club_name=meta.get("club_name", ""),
                course_name=meta.get("course_name", ""),
                env_name=meta.get("env_name", ""),
                started_at=started,
                duration_secs=max(0, duration),
                turn_count=meta.get("turn_count", 0),
                call_stage=meta.get("call_stage", "initiated"),
                last_tool=meta.get("last_tool", ""),
                last_tool_secs_ago=(
                    int((now - meta["last_tool_at"]).total_seconds())
                    if meta.get("last_tool_at") else None
                ),
            )
        )
    # Sort newest first (lowest duration = most recent start)
    calls.sort(key=lambda c: c.started_at or datetime.min, reverse=True)
    return LiveCallsResponse(calls=calls, count=len(calls))


# ── Live Calls SSE Stream ──────────────────────────────────────────────────────

@router.get("/live/stream")
async def live_stream(token: str = Query(...)) -> StreamingResponse:
    try:
        payload = jwt.decode(token, settings.DASHBOARD_JWT_SECRET, algorithms=["HS256"])
        if payload.get("sub") is None:
            raise HTTPException(status_code=401, detail="Invalid token")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

    queue: asyncio.Queue = asyncio.Queue(maxsize=64)
    call_log_service.subscribe(queue)

    async def event_generator():
        try:
            # Send current snapshot immediately on connect
            yield f"data: {call_log_service._snapshot_json()}\n\n"
            while True:
                try:
                    payload = await asyncio.wait_for(queue.get(), timeout=25)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            call_log_service.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


# ── Dashboard Summary ──────────────────────────────────────────────────────────

@router.get("/dashboard/summary", response_model=DashboardSummaryResponse)
async def get_dashboard_summary(
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DashboardSummaryResponse:
    try:
        total_result = await db.execute(
            select(
                func.count().label("total_calls"),
                func.coalesce(func.sum(CallLog.estimated_cost_usd), 0.0).label("total_cost"),
                func.avg(CallLog.duration_secs).label("avg_duration"),
            )
        )
        totals = total_result.one()

        today_start = datetime.utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        today_result = await db.execute(
            select(func.count()).select_from(CallLog).where(
                CallLog.started_at >= today_start
            )
        )
        calls_today = today_result.scalar_one() or 0

        recent_result = await db.execute(
            select(CallLog)
            .where(
                CallLog.call_status.in_(["completed", "failed", "busy", "no-answer"])
            )
            .order_by(CallLog.ended_at.desc().nulls_last())
            .limit(8)
        )
        recent_rows = recent_result.scalars().all()
    except Exception as e:
        logger.error("[get_dashboard_summary] DB error: %s", e)
        raise HTTPException(status_code=500, detail="Internal server error")

    activity = [
        DashboardActivity(
            event="Call " + (row.call_status or "unknown"),
            call_sid=row.call_sid,
            timestamp=row.ended_at or row.started_at,
            detail=row.caller_number or "unknown",
        )
        for row in recent_rows
    ]

    return DashboardSummaryResponse(
        active_calls=len(call_log_service._call_meta),
        calls_today=calls_today,
        total_calls=totals.total_calls,
        avg_duration_secs=float(totals.avg_duration) if totals.avg_duration is not None else None,
        total_cost_usd=float(totals.total_cost),
        recent_activity=activity,
    )


# ── Registry ───────────────────────────────────────────────────────────────────

@router.get("/registry", response_model=RegistryListResponse)
async def list_registry(
    q: str | None = None,
    status_filter: str | None = None,
    page: int = 1,
    page_size: int = 20,
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RegistryListResponse:
    page = max(1, page)
    page_size = max(1, min(page_size, 100))

    filters = []
    if q:
        like = f"%{q}%"
        filters.append(
            or_(
                IvrPhoneRegistry.phone_number.ilike(like),
                cast(IvrPhoneRegistry.info["club_name"], String).ilike(like),
                cast(IvrPhoneRegistry.info["env_name"], String).ilike(like),
            )
        )
    if status_filter and status_filter != "all":
        filters.append(cast(IvrPhoneRegistry.info["status"], String) == status_filter)

    try:
        count_result = await db.execute(
            select(func.count()).select_from(IvrPhoneRegistry).where(*filters)
        )
        total = count_result.scalar_one()

        data_result = await db.execute(
            select(IvrPhoneRegistry)
            .where(*filters)
            .order_by(IvrPhoneRegistry.registered_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = data_result.scalars().all()
    except Exception as e:
        logger.error("[list_registry] DB error: %s", e)
        raise HTTPException(status_code=500, detail="Internal server error")

    return RegistryListResponse(
        items=[RegistryItem.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post("/registry", response_model=RegistryItem, status_code=status.HTTP_201_CREATED)
async def create_registry_entry(
    body: CreateRegistryRequest,
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RegistryItem:
    row = IvrPhoneRegistry(
        phone_number=body.phone_number,
        info={
            "club_name": body.club_name,
            "env_name": body.env_name,
            "dc_base_url": body.dc_base_url,
            "club_id": body.club_id,
            "status": body.status,
            "notes": body.notes,
        },
    )
    db.add(row)
    try:
        await db.commit()
        await db.refresh(row)
    except Exception as e:
        await db.rollback()
        logger.error("[create_registry_entry] DB error: %s", e)
        raise HTTPException(status_code=500, detail="Internal server error")
    return RegistryItem.model_validate(row)


@router.put("/registry/{entry_id}", response_model=RegistryItem)
async def update_registry_entry(
    entry_id: int,
    body: UpdateRegistryRequest,
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RegistryItem:
    result = await db.execute(
        select(IvrPhoneRegistry).where(IvrPhoneRegistry.id == entry_id)
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Registry entry not found")

    info = dict(row.info or {})
    if body.club_name is not None:
        info["club_name"] = body.club_name
    if body.env_name is not None:
        info["env_name"] = body.env_name
    if body.dc_base_url is not None:
        info["dc_base_url"] = body.dc_base_url
    if body.club_id is not None:
        info["club_id"] = body.club_id
    if body.status is not None:
        info["status"] = body.status
    if body.notes is not None:
        info["notes"] = body.notes
    row.info = info

    try:
        await db.commit()
        await db.refresh(row)
    except Exception as e:
        await db.rollback()
        logger.error("[update_registry_entry] DB error: %s", e)
        raise HTTPException(status_code=500, detail="Internal server error")
    return RegistryItem.model_validate(row)


@router.delete("/registry/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_registry_entry(
    entry_id: int,
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> None:
    result = await db.execute(
        select(IvrPhoneRegistry).where(IvrPhoneRegistry.id == entry_id)
    )
    row = result.scalar_one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Registry entry not found")

    try:
        await db.delete(row)
        await db.commit()
    except Exception as e:
        await db.rollback()
        logger.error("[delete_registry_entry] DB error: %s", e)
        raise HTTPException(status_code=500, detail="Internal server error")
