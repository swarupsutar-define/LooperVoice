"""
admin_settings.py — System-wide key-value settings.

Endpoints:
  GET /admin/settings           — list all settings
  GET /admin/settings/{key}     — get one setting by key
  PUT /admin/settings/{key}     — upsert a setting value
  GET /admin/tts/preview        — stream a sample audio clip for a given voice
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from openai import AsyncOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from models.system_setting import SystemSetting
from routers.admin_calls import get_current_user
from schemas import SettingResponse, UpdateSettingRequest

logger = logging.getLogger(__name__)

router = APIRouter(tags=["settings"])


@router.get("/settings", response_model=list[SettingResponse])
async def list_settings(
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SystemSetting]:
    result = await db.execute(select(SystemSetting).order_by(SystemSetting.key))
    return result.scalars().all()


@router.get("/settings/{key}", response_model=SettingResponse)
async def get_setting(
    key: str,
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SystemSetting:
    row = await db.get(SystemSetting, key)
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"Setting '{key}' not found")
    return row


@router.put("/settings/{key}", response_model=SettingResponse)
async def upsert_setting(
    key: str,
    body: UpdateSettingRequest,
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SystemSetting:
    row = await db.get(SystemSetting, key)
    if row:
        row.value = body.value
    else:
        row = SystemSetting(key=key, value=body.value)
        db.add(row)
    await db.commit()
    await db.refresh(row)
    logger.info("Setting '%s' updated", key)
    return row


_OPENAI_VOICES = {"alloy", "echo", "fable", "nova", "onyx", "shimmer", "ash", "ballad", "coral", "sage", "verse"}
_PREVIEW_TEXT = "Hello! I'm your golf course assistant. How can I help you today?"


@router.get("/tts/preview")
async def preview_tts_voice(
    voice: str = Query(default="nova"),
    model: str = Query(default="tts-1"),
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Response:
    if voice not in _OPENAI_VOICES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid voice '{voice}'")

    result = await db.execute(select(SystemSetting))
    smap = {r.key: r.value.strip() for r in result.scalars()}

    api_key = smap.get("tts_api_key") or settings.OPENAI_API_KEY
    tts_model = model if model else (smap.get("tts_model") or "tts-1")

    client = AsyncOpenAI(api_key=api_key)
    tts_response = await client.audio.speech.create(
        model=tts_model,  # type: ignore[arg-type]
        voice=voice,       # type: ignore[arg-type]
        input=_PREVIEW_TEXT,
    )
    return Response(content=tts_response.content, media_type="audio/mpeg")
