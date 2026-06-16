"""
admin_calls.py — JWT-secured admin endpoints for call log data.

Endpoints:
  POST /admin/auth/login          — issue JWT
  GET  /admin/calls               — paginated + filtered call log list
  GET  /admin/calls/stats         — global aggregate totals
  GET  /admin/calls/{call_sid}    — single call detail with transcript
"""

import logging
from datetime import datetime, timedelta, timezone

import bcrypt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from models import AdminUser, CallLog, CallTranscriptTurn
from schemas import (
    CallLogDetailResponse,
    CallLogItem,
    CallLogListResponse,
    CallStatsResponse,
    ComboStatsItem,
    CostByProviderResponse,
    LoginRequest,
    TokenResponse,
    TranscriptTurn,
)

logger = logging.getLogger(__name__)

router = APIRouter(tags=["admin"])

_bearer_scheme = HTTPBearer()

_ALGORITHM = "HS256"
_TOKEN_EXPIRY_HOURS = 1


def _verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


# ── Auth dependency ───────────────────────────────────────────────────────────

async def get_current_user(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer_scheme),
) -> str:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            credentials.credentials,
            settings.DASHBOARD_JWT_SECRET,
            algorithms=[_ALGORITHM],
        )
        sub: str | None = payload.get("sub")
        if sub is None:
            raise credentials_exception
        return sub
    except JWTError:
        raise credentials_exception


# ── Login ─────────────────────────────────────────────────────────────────────

@router.post("/auth/login", response_model=TokenResponse)
async def login(body: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    result = await db.execute(
        select(AdminUser).where(AdminUser.username == body.username, AdminUser.is_active == True)  # noqa: E712
    )
    user = result.scalar_one_or_none()
    if user is None or not _verify_password(body.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    exp = datetime.now(timezone.utc) + timedelta(hours=_TOKEN_EXPIRY_HOURS)
    token = jwt.encode({"sub": user.username, "exp": exp}, settings.DASHBOARD_JWT_SECRET, algorithm=_ALGORITHM)
    return TokenResponse(access_token=token)


# ── Call Log List ─────────────────────────────────────────────────────────────

@router.get("/calls", response_model=CallLogListResponse)
async def list_calls(
    club_id: int | None = None,
    course_id: int | None = None,
    date_from: datetime | None = None,
    date_to: datetime | None = None,
    page: int = 1,
    page_size: int = 20,
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CallLogListResponse:
    page = max(1, page)
    page_size = max(1, min(page_size, 100))

    filters = []
    if club_id is not None:
        filters.append(CallLog.club_id == club_id)
    if course_id is not None:
        filters.append(CallLog.course_id == course_id)
    if date_from is not None:
        filters.append(CallLog.started_at >= date_from)
    if date_to is not None:
        filters.append(CallLog.started_at <= date_to)

    try:
        count_result = await db.execute(select(func.count()).select_from(CallLog).where(*filters))
        total = count_result.scalar_one()

        data_result = await db.execute(
            select(CallLog)
            .where(*filters)
            .order_by(CallLog.started_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        rows = data_result.scalars().all()
    except Exception as e:
        logger.error("[list_calls] DB error: %s", e)
        raise HTTPException(status_code=500, detail="Internal server error")

    return CallLogListResponse(
        items=[CallLogItem.model_validate(r) for r in rows],
        total=total,
        page=page,
        page_size=page_size,
    )


# ── Stats — registered BEFORE /{call_sid} to prevent path shadowing ──────────

@router.get("/calls/stats", response_model=CallStatsResponse)
async def get_call_stats(
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CallStatsResponse:
    try:
        result = await db.execute(
            select(
                func.count().label("total_calls"),
                func.coalesce(func.sum(CallLog.prompt_tokens), 0).label("total_prompt_tokens"),
                func.coalesce(func.sum(CallLog.completion_tokens), 0).label("total_completion_tokens"),
                func.coalesce(func.sum(CallLog.total_tokens), 0).label("total_tokens"),
                func.coalesce(func.sum(CallLog.estimated_cost_usd), 0.0).label("total_estimated_cost_usd"),
                func.coalesce(func.sum(CallLog.stt_cost_usd), 0.0).label("total_stt_cost_usd"),
                func.coalesce(func.sum(CallLog.tts_cost_usd), 0.0).label("total_tts_cost_usd"),
                func.coalesce(func.sum(CallLog.twilio_cost_usd), 0.0).label("total_twilio_cost_usd"),
                func.avg(CallLog.duration_secs).label("avg_duration_secs"),
            )
        )
        row = result.one()
    except Exception as e:
        logger.error("[get_call_stats] DB error: %s", e)
        raise HTTPException(status_code=500, detail="Internal server error")

    # Compute total from individual columns — avoids stale stored total_cost_usd
    # on historical rows written before the double-finalize bug was fixed.
    total_cost = round(
        float(row.total_estimated_cost_usd)
        + float(row.total_tts_cost_usd)
        + float(row.total_stt_cost_usd)
        + float(row.total_twilio_cost_usd),
        6,
    )

    return CallStatsResponse(
        total_calls=row.total_calls,
        total_prompt_tokens=row.total_prompt_tokens,
        total_completion_tokens=row.total_completion_tokens,
        total_tokens=row.total_tokens,
        total_estimated_cost_usd=row.total_estimated_cost_usd,
        total_stt_cost_usd=row.total_stt_cost_usd,
        total_tts_cost_usd=row.total_tts_cost_usd,
        total_twilio_cost_usd=row.total_twilio_cost_usd,
        total_cost_usd=total_cost,
        avg_duration_secs=float(row.avg_duration_secs) if row.avg_duration_secs is not None else None,
    )


# ── Cost by Provider ─────────────────────────────────────────────────────────

@router.get("/calls/cost-by-provider", response_model=CostByProviderResponse)
async def get_cost_by_provider(
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CostByProviderResponse:
    try:
        # LLM totals
        llm_row = (await db.execute(
            select(
                func.coalesce(func.sum(CallLog.prompt_tokens), 0).label("prompt"),
                func.coalesce(func.sum(CallLog.completion_tokens), 0).label("completion"),
                func.coalesce(func.sum(CallLog.total_tokens), 0).label("tokens"),
                func.coalesce(func.sum(CallLog.estimated_cost_usd), 0.0).label("cost"),
            )
        )).one()

        # TTS cost grouped by provider
        tts_rows = (await db.execute(
            select(
                CallLog.tts_provider,
                func.count().label("call_count"),
                func.coalesce(func.sum(CallLog.tts_characters), 0).label("chars"),
                func.coalesce(func.sum(CallLog.tts_cost_usd), 0.0).label("cost"),
            )
            .where(CallLog.tts_provider != "")
            .group_by(CallLog.tts_provider)
            .order_by(func.sum(CallLog.tts_cost_usd).desc())
        )).all()

        # STT cost grouped by provider
        stt_rows = (await db.execute(
            select(
                CallLog.stt_provider,
                func.count().label("call_count"),
                func.coalesce(func.sum(CallLog.stt_audio_secs), 0.0).label("secs"),
                func.coalesce(func.sum(CallLog.stt_cost_usd), 0.0).label("cost"),
            )
            .where(CallLog.stt_provider != "")
            .group_by(CallLog.stt_provider)
            .order_by(func.sum(CallLog.stt_cost_usd).desc())
        )).all()

        # Twilio total
        twilio_row = (await db.execute(
            select(func.coalesce(func.sum(CallLog.twilio_cost_usd), 0.0).label("cost"))
        )).one()

    except Exception as e:
        logger.error("[get_cost_by_provider] DB error: %s", e)
        raise HTTPException(status_code=500, detail="Internal server error")

    llm_cost  = float(llm_row.cost)
    tts_cost  = sum(float(r.cost) for r in tts_rows)
    stt_cost  = sum(float(r.cost) for r in stt_rows)
    twil_cost = float(twilio_row.cost)

    return CostByProviderResponse(
        llm={
            "total_prompt_tokens":     int(llm_row.prompt),
            "total_completion_tokens": int(llm_row.completion),
            "total_tokens":            int(llm_row.tokens),
            "total_cost_usd":          llm_cost,
        },
        tts=[
            {"provider": r.tts_provider, "call_count": int(r.call_count), "total_chars": int(r.chars), "total_cost_usd": float(r.cost)}
            for r in tts_rows
        ],
        stt=[
            {"provider": r.stt_provider, "call_count": int(r.call_count), "total_secs": float(r.secs), "total_cost_usd": float(r.cost)}
            for r in stt_rows
        ],
        twilio={"total_cost_usd": twil_cost},
        grand_total_cost_usd=round(llm_cost + tts_cost + stt_cost + twil_cost, 6),
    )


# ── Provider Combo Stats ─────────────────────────────────────────────────────

@router.get("/calls/combo-stats", response_model=list[ComboStatsItem])
async def get_combo_stats(
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[ComboStatsItem]:
    """Cost breakdown grouped by unique TTS + STT provider combination."""
    try:
        rows = (await db.execute(
            select(
                CallLog.tts_provider,
                CallLog.tts_model,
                CallLog.stt_provider,
                func.count().label("call_count"),
                func.coalesce(func.avg(CallLog.duration_secs), 0.0).label("avg_dur"),
                func.coalesce(func.sum(CallLog.total_tokens), 0).label("total_tokens"),
                func.coalesce(func.sum(CallLog.estimated_cost_usd), 0.0).label("llm_cost"),
                func.coalesce(func.sum(CallLog.tts_characters), 0).label("tts_chars"),
                func.coalesce(func.sum(CallLog.tts_cost_usd), 0.0).label("tts_cost"),
                func.coalesce(func.sum(CallLog.stt_audio_secs), 0.0).label("stt_secs"),
                func.coalesce(func.sum(CallLog.stt_cost_usd), 0.0).label("stt_cost"),
                func.coalesce(func.sum(CallLog.twilio_cost_usd), 0.0).label("twilio_cost"),
            )
            .where(CallLog.tts_provider != "", CallLog.stt_provider != "")
            .group_by(CallLog.tts_provider, CallLog.tts_model, CallLog.stt_provider)
            .order_by(func.count().desc())
        )).all()
    except Exception as e:
        logger.error("[get_combo_stats] DB error: %s", e)
        raise HTTPException(status_code=500, detail="Internal server error")

    result = []
    for r in rows:
        llm   = float(r.llm_cost)
        tts   = float(r.tts_cost)
        stt   = float(r.stt_cost)
        twil  = float(r.twilio_cost)
        total = round(llm + tts + stt + twil, 6)
        calls = int(r.call_count)
        result.append(ComboStatsItem(
            tts_provider=r.tts_provider or "",
            tts_model=r.tts_model or "",
            stt_provider=r.stt_provider or "",
            call_count=calls,
            avg_duration_secs=round(float(r.avg_dur), 1),
            total_tokens=int(r.total_tokens),
            llm_cost_usd=llm,
            tts_chars=int(r.tts_chars),
            tts_cost_usd=tts,
            stt_secs=round(float(r.stt_secs), 1),
            stt_cost_usd=stt,
            twilio_cost_usd=twil,
            total_cost_usd=total,
            avg_cost_per_call=round(total / calls, 6) if calls else 0.0,
        ))
    return result


# ── Call Detail ───────────────────────────────────────────────────────────────

@router.get("/calls/{call_sid}", response_model=CallLogDetailResponse)
async def get_call_detail(
    call_sid: str,
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> CallLogDetailResponse:
    try:
        log_result = await db.execute(select(CallLog).where(CallLog.call_sid == call_sid))
        call_log = log_result.scalar_one_or_none()
    except Exception as e:
        logger.error("[get_call_detail] DB error fetching call_sid=%s: %s", call_sid, e)
        raise HTTPException(status_code=500, detail="Internal server error")

    if call_log is None:
        raise HTTPException(status_code=404, detail="Call not found")

    try:
        turns_result = await db.execute(
            select(CallTranscriptTurn)
            .where(CallTranscriptTurn.call_log_id == call_log.id)
            .order_by(CallTranscriptTurn.turn_index)
        )
        turns = turns_result.scalars().all()
    except Exception as e:
        logger.error("[get_call_detail] DB error fetching turns for call_sid=%s: %s", call_sid, e)
        raise HTTPException(status_code=500, detail="Internal server error")

    return CallLogDetailResponse(
        **CallLogItem.model_validate(call_log).model_dump(),
        turns=[TranscriptTurn.model_validate(t) for t in turns],
    )
