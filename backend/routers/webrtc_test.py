"""
webrtc_test.py — Browser WebRTC test call endpoint.

Accepts an SDP offer from the test page, starts a bot pipeline, and returns
the SDP answer. Course context (course_id, dc_base_url, api_key, etc.) is
passed in the request_data field of the offer body.

Endpoints:
    POST /webrtc/offer   Accept SDP offer, start bot, return SDP answer
    POST /webrtc/ice     Deliver trickle ICE candidates to the peer connection
"""

import asyncio
import uuid
from types import SimpleNamespace

from fastapi import APIRouter
from loguru import logger
from pipecat.transports.base_transport import TransportParams
from pipecat.transports.smallwebrtc.connection import SmallWebRTCConnection
from pipecat.transports.smallwebrtc.request_handler import (
    IceCandidate,
    SmallWebRTCPatchRequest,
    SmallWebRTCRequest,
    SmallWebRTCRequestHandler,
)
from pipecat.transports.smallwebrtc.transport import SmallWebRTCTransport

from bot import run_bot
from config import settings
from database import get_session_factory
from golfler_client import golfler_from_course
from models.system_setting import SystemSetting

router = APIRouter(prefix="/webrtc", tags=["webrtc-test"])

_handler = SmallWebRTCRequestHandler()


@router.post("/offer")
async def webrtc_offer(body: dict):
    """Accept browser SDP offer, boot a bot pipeline, return SDP answer."""
    request = SmallWebRTCRequest.from_dict(body)
    rd = request.request_data or {}

    async def on_connection(connection: SmallWebRTCConnection):
        transport = SmallWebRTCTransport(
            webrtc_connection=connection,
            params=TransportParams(
                audio_in_enabled=True,
                audio_out_enabled=True,
                audio_in_sample_rate=16000,
                audio_out_sample_rate=16000,
            ),
        )
        course_ns = SimpleNamespace(
            pos_api_key=settings.GOLFLER_API_KEY,
            pos_course_id=int(rd.get("course_id", 0) or 0),
            pos_web_api_url=rd.get("dc_base_url", ""),
            pos_club_id=int(rd.get("club_id", 0) or 0),
        )
        client = golfler_from_course(course_ns)

        async with get_session_factory()() as _sdb:
            from sqlalchemy import select as _select
            _rows = await _sdb.execute(_select(SystemSetting))
            _smap = {r.key: r.value.strip() for r in _rows.scalars()}

        tts_voice = (
            _smap.get("tts_voice") or _smap.get("openai_tts_voice") or settings.OPENAI_TTS_VOICE
        )

        course_context = {
            "course_name": rd.get("course_name", "Test Course"),
            "club_name": rd.get("club_name", "Test Club"),
            "tts_provider": _smap.get("tts_provider") or "",
            "tts_model":    _smap.get("tts_model") or "",
            "tts_voice":    tts_voice,
            "tts_api_key":  _smap.get("tts_api_key") or "",
            "stt_provider": _smap.get("stt_provider") or "",
            "stt_api_key":  _smap.get("stt_api_key") or "",
        }
        logger.info(
            f"WebRTC test call: env={rd.get('env')} club={rd.get('club_id')} "
            f"course={rd.get('course_id')} dc_base={rd.get('dc_base_url')}"
        )
        call_sid = f"webrtc-{uuid.uuid4().hex[:16]}"
        asyncio.create_task(
            run_bot(
                transport=transport,
                audio_sample_rate=16000,
                golfler_client=client,
                course_context=course_context,
                call_sid=call_sid,
                club_id=int(rd.get("club_id", 0) or 0),
                course_id=int(rd.get("course_id", 0) or 0),
                caller_number="webrtc-test",
                called_number="",
            )
        )

    return await _handler.handle_web_request(request, on_connection)


@router.post("/ice")
async def webrtc_ice(body: dict):
    """Deliver trickle ICE candidates from the browser to the peer connection."""
    candidates = [IceCandidate(**c) for c in body.get("candidates", [])]
    request = SmallWebRTCPatchRequest(pc_id=body["pc_id"], candidates=candidates)
    await _handler.handle_patch_request(request)
    return {"status": "ok"}
