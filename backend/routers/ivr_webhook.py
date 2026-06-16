"""
ivr_webhook.py — Twilio webhook handlers and Pipecat WebSocket.

Call handling is fully stateless with respect to POS — club/course config is
read from ivr_phone_registry (Python DB) on every call. No live POS API calls
in the call path; course names and timezones are cached at provision time.
"""

import os
import time
import urllib.parse
from datetime import datetime
from types import SimpleNamespace

from fastapi import APIRouter, Depends, HTTPException, Query, Request, WebSocket, status
from fastapi.responses import Response
from openai import AsyncOpenAI
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from twilio.request_validator import RequestValidator

from config import settings
from database import get_db, get_session_factory
from golfler_client import golfler_from_course
from models.ivr_phone_registry import IvrPhoneRegistry
from models.system_setting import SystemSetting
from pos_client import pos_client
from services.call_log_service import call_log_service

router = APIRouter(prefix="/ivr", tags=["ivr-webhook"])

_twiml_error = """<?xml version="1.0" encoding="UTF-8"?>
<Response><Say>Sorry, this service is not currently available. Please try again later.</Say></Response>"""

# tts-1 / tts-1-hd do NOT support ballad or verse — those are gpt-4o-* only.
_OPENAI_LEGACY_VOICES = {"alloy", "ash", "coral", "echo", "fable", "nova", "onyx", "sage", "shimmer"}
_OPENAI_ALL_VOICES    = _OPENAI_LEGACY_VOICES | {"ballad", "verse"}


def _openai_valid_voices(model: str) -> set[str]:
    return _OPENAI_ALL_VOICES if model.startswith("gpt-4o") else _OPENAI_LEGACY_VOICES

# In-memory TTS cache keyed by (provider, text, voice, model). Entries expire after 10 min.
_tts_cache: dict[tuple[str, str, str, str], tuple[bytes, float]] = {}
_TTS_CACHE_TTL = 600

# Serialise concurrent provider calls — free/lower-tier plans limit concurrency.
# Twilio fetches all IVR audio URLs in parallel; without semaphores 409/429 fires.
import asyncio as _asyncio
_elevenlabs_sem = _asyncio.Semaphore(1)
_cartesia_sem   = _asyncio.Semaphore(2)


async def _tts_audio(text: str, voice: str, model: str, api_key: str, provider: str) -> tuple[bytes, str]:
    """Generate (or return cached) TTS audio. Returns (audio_bytes, media_type)."""
    key = (provider, text, voice, model)
    now = time.monotonic()
    if key in _tts_cache:
        data, ts = _tts_cache[key]
        if now - ts < _TTS_CACHE_TTL:
            return data

    p = (provider or "openai").lower()

    if p == "elevenlabs":
        import httpx
        async with _elevenlabs_sem:
            async with httpx.AsyncClient(timeout=30.0) as http:
                resp = await http.post(
                    f"https://api.elevenlabs.io/v1/text-to-speech/{voice}",
                    headers={"xi-api-key": api_key, "Content-Type": "application/json"},
                    json={"text": text, "model_id": model or "eleven_turbo_v2"},
                )
                if not resp.is_success:
                    raise Exception(f"ElevenLabs {resp.status_code}: {resp.text}")
                result: tuple[bytes, str] = (resp.content, "audio/mpeg")

    elif p == "cartesia":
        import httpx
        async with _cartesia_sem:
            async with httpx.AsyncClient(timeout=30.0) as http:
                resp = await http.post(
                    "https://api.cartesia.ai/tts/bytes",
                    headers={
                        "X-API-Key": api_key,
                        "Cartesia-Version": "2024-06-10",
                        "Content-Type": "application/json",
                    },
                    json={
                        "model_id": model or "sonic-2",
                        "transcript": text,
                        "language": "en",
                        "voice": {"mode": "id", "id": voice},
                        "output_format": {
                            "container": "wav",
                            "encoding": "pcm_s16le",
                            "sample_rate": 16000,
                        },
                    },
                )
                if not resp.is_success:
                    raise Exception(f"Cartesia {resp.status_code}: {resp.text}")
                result = (resp.content, "audio/wav")

    else:  # openai
        tts_model = model or "tts-1"
        if voice not in _openai_valid_voices(tts_model):
            voice = "nova"
        client = AsyncOpenAI(api_key=api_key)
        resp_oa = await client.audio.speech.create(model=tts_model, voice=voice, input=text)  # type: ignore[arg-type]
        result = (resp_oa.content, "audio/mpeg")

    _tts_cache[key] = (result, now)
    return result


def _play(audio_base: str, text: str, voice: str, model: str, provider: str) -> str:
    """Return a TwiML <Play> tag pointing to /ivr/audio for the given provider."""
    params = urllib.parse.urlencode({"text": text, "voice": voice, "model": model, "provider": provider})
    url = f"{audio_base}/ivr/audio?{params}".replace("&", "&amp;")
    return f"<Play>{url}</Play>"


@router.get("/audio")
async def ivr_tts_audio(
    text: str = Query(..., max_length=500),
    voice: str = Query(default="nova"),
    model: str = Query(default="tts-1"),
    provider: str = Query(default="openai"),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Public endpoint — Twilio fetches this to play TTS audio in the IVR menu."""
    api_key = await _get_setting(db, "tts_api_key", "") or settings.OPENAI_API_KEY
    audio, media_type = await _tts_audio(text, voice, model, api_key, provider)
    return Response(
        content=audio,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=600"},
    )


def _validate_twilio_signature(request: Request, form_data: dict, auth_token: str) -> bool:
    from loguru import logger as _logger
    validator = RequestValidator(auth_token)
    signature = request.headers.get("X-Twilio-Signature", "")
    # Reconstruct public URL from BOT_WEBHOOK_BASE_URL — request.url shows internal Docker IP
    webhook_base = (settings.BOT_WEBHOOK_BASE_URL or "").rstrip("/")
    if webhook_base:
        url = f"{webhook_base}{request.url.path}"
        if request.url.query:
            url += f"?{request.url.query}"
    else:
        url = str(request.url)
    result = validator.validate(url, form_data, signature)
    _logger.info(f"Twilio sig validation: url={url} sig={signature[:20]}... token_prefix={auth_token[:6]}... result={result}")
    return result


async def _get_setting(db: AsyncSession, key: str, fallback: str) -> str:
    row = await db.get(SystemSetting, key)
    return (row.value.strip() if row and row.value.strip() else None) or fallback


async def _get_registry_by_phone(phone: str, db: AsyncSession) -> IvrPhoneRegistry | None:
    """Look up the active registry row for an inbound Twilio number."""
    result = await db.execute(
        select(IvrPhoneRegistry)
        .where(
            IvrPhoneRegistry.phone_number == phone,
            IvrPhoneRegistry.info["status"].astext == "number_registered",
        )
        .limit(1)
    )
    return result.scalars().first()


async def _get_registry_by_club(club_id: int, db: AsyncSession) -> IvrPhoneRegistry | None:
    """Look up the active registry row for a club (used in club-select flow)."""
    result = await db.execute(
        select(IvrPhoneRegistry)
        .where(
            IvrPhoneRegistry.info["club_id"].astext == str(club_id),
            IvrPhoneRegistry.info["status"].astext == "number_registered",
        )
        .order_by(IvrPhoneRegistry.registered_at.desc())
        .limit(1)
    )
    return result.scalars().first()


def _enabled_courses(row: IvrPhoneRegistry) -> list[dict]:
    """Return sorted list of enabled courses from enable_course_ids.

    Handles both formats: list of dicts (new) and list of ints (legacy rows
    provisioned before the enriched format was introduced).
    """
    raw: list = (row.info or {}).get("enable_course_ids", [])
    courses = [
        c if isinstance(c, dict) else {"course_id": c, "course_name": f"Course {c}", "timezone": "America/New_York"}
        for c in raw
    ]
    return sorted(courses, key=lambda c: c.get("course_name", ""))


# ── Club-level Inbound Call ───────────────────────────────────────────────────

@router.post("/club-call")
async def handle_club_call(request: Request, db: AsyncSession = Depends(get_db)):
    """Entry point for all inbound calls to a club's shared IVR number.

    Reads club + course config from ivr_phone_registry — no live POS call.
      0 enabled courses → sorry message
      1 enabled course  → connect directly to bot
      N enabled courses → Gather digit menu
    """
    form_data = dict(await request.form())

    auth_token = await _get_setting(db, "twilio_auth_token", settings.TWILIO_AUTH_TOKEN)
    if not _validate_twilio_signature(request, form_data, auth_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid Twilio signature")

    to_number = form_data.get("To", "")
    from_number = form_data.get("From", "")
    call_sid = form_data.get("CallSid", "")

    row = await _get_registry_by_phone(to_number, db)
    if not row:
        return Response(content=_twiml_error, media_type="application/xml")

    info = row.info or {}
    club_id = info.get("club_id", 0)
    club_name = info.get("club_name", "")
    env_name = info.get("env_name", "")
    enabled = _enabled_courses(row)

    if not enabled:
        twiml = """<?xml version="1.0" encoding="UTF-8"?>
<Response><Say>Sorry, no courses are currently available. Please try again later.</Say></Response>"""
        return Response(content=twiml, media_type="application/xml")

    dc_base_url = info.get("dc_base_url", "")

    if len(enabled) == 1:
        c = enabled[0]
        return _connect_to_course(
            pos_course_id=c["course_id"],
            club_id=club_id,
            club_name=club_name,
            course_name=c.get("course_name", ""),
            timezone=c.get("timezone", "America/New_York"),
            dc_base_url=dc_base_url,
            env_name=env_name,
            call_sid=call_sid,
            from_number=from_number,
            to_number=to_number,
            request=request,
        )

    # Multiple courses — present digit selection menu
    webhook_base = (settings.BOT_WEBHOOK_BASE_URL or f"{request.url.scheme}://{request.url.netloc}").rstrip("/")
    action = f"{webhook_base}/ivr/club-select/{club_id}"
    base_url = webhook_base

    greeting_row = await db.get(SystemSetting, "ivr_greeting")
    ivr_greeting = (greeting_row.value.strip() if greeting_row and greeting_row.value.strip()
                    else "Welcome to ClubCaddie Voice Assistance.")
    voice = (
        await _get_setting(db, "tts_voice", "")
        or await _get_setting(db, "openai_tts_voice", settings.OPENAI_TTS_VOICE)
    )
    model    = await _get_setting(db, "tts_model",    "tts-1")  or "tts-1"
    provider = await _get_setting(db, "tts_provider", "openai") or "openai"

    option_lines = []
    for i, c in enumerate(enabled, 1):
        course_name = c.get("course_name", f"Course {i}")
        option_lines.append(f"  {_play(base_url, f'For {course_name}, press {i}.', voice, model, provider)}")
    options = "\n".join(option_lines)

    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Gather numDigits="1" action="{action}" method="POST" timeout="15">
    {_play(base_url, ivr_greeting, voice, model, provider)}
    <Pause length="0.5"/>
    {_play(base_url, "Please select a course.", voice, model, provider)}
    <Pause length="0.5"/>
{options}    <Pause length="0.5"/>
    {_play(base_url, "Please make your selection now.", voice, model, provider)}
  </Gather>
  {_play(base_url, "We did not receive your selection. Goodbye.", voice, model, provider)}
</Response>"""
    return Response(content=twiml, media_type="application/xml")


@router.post("/club-select/{club_id}")
async def handle_club_selection(club_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    """Handles the digit press from the course-selection Gather menu."""
    form_data = dict(await request.form())

    auth_token = await _get_setting(db, "twilio_auth_token", settings.TWILIO_AUTH_TOKEN)
    if not _validate_twilio_signature(request, form_data, auth_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid Twilio signature")

    digit = form_data.get("Digits", "")
    call_sid = form_data.get("CallSid", "")
    from_number = form_data.get("From", "")
    to_number = form_data.get("To", "")

    row = await _get_registry_by_phone(to_number, db)
    if not row:
        return Response(content=_twiml_error, media_type="application/xml")

    info = row.info or {}
    club_name = info.get("club_name", "")
    env_name = info.get("env_name", "")
    dc_base_url = info.get("dc_base_url", "")
    enabled = _enabled_courses(row)

    try:
        idx = int(digit) - 1
        assert 0 <= idx < len(enabled)
        course = enabled[idx]
    except (ValueError, AssertionError):
        webhook_base = (settings.BOT_WEBHOOK_BASE_URL or f"{request.url.scheme}://{request.url.netloc}").rstrip("/")
        voice = (
            await _get_setting(db, "tts_voice", "")
            or await _get_setting(db, "openai_tts_voice", settings.OPENAI_TTS_VOICE)
        )
        model    = await _get_setting(db, "tts_model",    "tts-1")  or "tts-1"
        provider = await _get_setting(db, "tts_provider", "openai") or "openai"
        twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  {_play(webhook_base, "Invalid selection. Please try again.", voice, model, provider)}
  <Redirect method="POST">{webhook_base}/ivr/club-call</Redirect>
</Response>"""
        return Response(content=twiml, media_type="application/xml")

    return _connect_to_course(
        pos_course_id=course["course_id"],
        club_id=club_id,
        club_name=club_name,
        course_name=course.get("course_name", ""),
        timezone=course.get("timezone", "America/New_York"),
        dc_base_url=dc_base_url,
        env_name=env_name,
        call_sid=call_sid,
        from_number=from_number,
        to_number=to_number,
        request=request,
    )


def _connect_to_course(
    pos_course_id: int,
    club_id: int,
    club_name: str,
    course_name: str,
    timezone: str,
    dc_base_url: str,
    env_name: str,
    call_sid: str,
    from_number: str,
    to_number: str,
    request: Request,
) -> Response:
    """Return TwiML <Connect><Stream> pointing the bot WebSocket at this course.

    Course context (club_id, club_name, course_name, timezone, dc_base_url, env_name) is
    passed as Stream Parameters so the bot WebSocket has everything it needs
    without a separate DB or POS lookup.
    """
    # Use BOT_WEBHOOK_BASE_URL so the WSS URL uses the public HTTPS hostname (required by Twilio)
    webhook_base = (settings.BOT_WEBHOOK_BASE_URL or f"{request.url.scheme}://{request.url.netloc}").rstrip("/")
    ws_host = webhook_base.replace("https://", "").replace("http://", "")
    ws_url = f"wss://{ws_host}/ivr/ws/{pos_course_id}/{call_sid}"
    status_url = f"{webhook_base}/ivr/status/{pos_course_id}"
    twiml = f"""<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Connect action="{status_url}" method="POST">
    <Stream url="{ws_url}">
      <Parameter name="pos_course_id" value="{pos_course_id}" />
      <Parameter name="call_sid" value="{call_sid}" />
      <Parameter name="from_number" value="{from_number}" />
      <Parameter name="to_number" value="{to_number}" />
      <Parameter name="club_id" value="{club_id}" />
      <Parameter name="club_name" value="{club_name}" />
      <Parameter name="course_name" value="{course_name}" />
      <Parameter name="timezone" value="{timezone}" />
      <Parameter name="dc_base_url" value="{dc_base_url}" />
      <Parameter name="env_name" value="{env_name}" />
    </Stream>
  </Connect>
</Response>"""
    return Response(content=twiml, media_type="application/xml")


# ── Bot WebSocket ─────────────────────────────────────────────────────────────

@router.websocket("/ws/{pos_course_id}/{call_sid}")
async def bot_websocket(websocket: WebSocket, pos_course_id: int, call_sid: str):
    """WebSocket that Twilio connects to for the media stream.

    All course context arrives as Stream Parameters set by _connect_to_course —
    no DB or POS lookup needed here.
    """
    await websocket.accept()

    from loguru import logger

    from bot import run_bot
    from pipecat.runner.utils import parse_telephony_websocket
    from pipecat.transports.websocket.fastapi import FastAPIWebsocketParams, FastAPIWebsocketTransport
    from pipecat.serializers.twilio import TwilioFrameSerializer

    _, call_data = await parse_telephony_websocket(websocket)

    body = call_data.get("body") or {}
    caller_number = body.get("from_number", call_data.get("from", ""))
    called_number = body.get("to_number", call_data.get("to", ""))
    club_id = int(body.get("club_id", "0") or "0")
    club_name = body.get("club_name", "")
    course_name = body.get("course_name", f"Course {pos_course_id}")
    timezone_str = body.get("timezone", "America/New_York")
    dc_base_url = body.get("dc_base_url", "")

    if not club_id:
        logger.error(f"bot_websocket: missing club_id in stream params for pos_course_id={pos_course_id}")
        await websocket.close(code=1008)
        return

    env_name = body.get("env_name", "")

    async with get_session_factory()() as _sdb:
        _rows = await _sdb.execute(select(SystemSetting))
        _smap = {r.key: r.value.strip() for r in _rows.scalars()}

    account_sid = _smap.get("twilio_account_sid") or settings.TWILIO_ACCOUNT_SID
    auth_token  = _smap.get("twilio_auth_token")  or settings.TWILIO_AUTH_TOKEN

    # TTS config: prefer new provider-specific keys, fall back to legacy openai_tts_voice
    tts_provider = _smap.get("tts_provider") or os.getenv("TTS_PROVIDER", "cartesia")
    tts_model    = _smap.get("tts_model") or ""
    tts_voice    = _smap.get("tts_voice") or _smap.get("openai_tts_voice") or settings.OPENAI_TTS_VOICE
    tts_api_key  = _smap.get("tts_api_key") or ""

    # STT config
    stt_provider = _smap.get("stt_provider") or os.getenv("STT_PROVIDER", "deepgram")
    stt_api_key  = _smap.get("stt_api_key") or ""

    course_context = {
        "course_name": course_name,
        "club_name": club_name,
        "timezone": timezone_str,
        "env_name": env_name,
        "tts_provider": tts_provider,
        "tts_model": tts_model,
        "tts_voice": tts_voice,
        "tts_api_key": tts_api_key,
        "stt_provider": stt_provider,
        "stt_api_key": stt_api_key,
    }

    course_ns = SimpleNamespace(
        pos_api_key=None,
        pos_course_id=pos_course_id,
        pos_web_api_url=dc_base_url or None,
        pos_club_id=club_id,
    )
    golfler_client = golfler_from_course(course_ns)

    serializer = TwilioFrameSerializer(
        stream_sid=call_data["stream_id"],
        call_sid=call_data.get("call_id"),
        account_sid=account_sid,
        auth_token=auth_token,
    )

    transport = FastAPIWebsocketTransport(
        websocket=websocket,
        params=FastAPIWebsocketParams(
            audio_in_enabled=True,
            audio_out_enabled=True,
            add_wav_header=False,
            serializer=serializer,
        ),
    )

    await run_bot(
        transport=transport,
        audio_sample_rate=8000,
        golfler_client=golfler_client,
        course_context=course_context,
        call_sid=call_sid,
        club_id=club_id,
        course_id=pos_course_id,
        caller_number=caller_number,
        called_number=called_number,
    )


# ── Call Status Callback ──────────────────────────────────────────────────────

@router.post("/status/{pos_course_id}")
async def handle_call_status(pos_course_id: int, request: Request, db: AsyncSession = Depends(get_db)):
    """Twilio calls this when a call ends. Logs analytics to POS."""
    form_data = dict(await request.form())

    auth_token = await _get_setting(db, "twilio_auth_token", settings.TWILIO_AUTH_TOKEN)
    if not _validate_twilio_signature(request, form_data, auth_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid Twilio signature")

    call_sid = form_data.get("CallSid", "")
    call_status = form_data.get("CallStatus", "")
    duration = form_data.get("CallDuration", "")
    caller_number = form_data.get("From", "")
    called_number = form_data.get("To", "")

    duration_secs = int(duration) if duration.isdigit() and int(duration) > 0 else None

    await call_log_service.finalize_call(
        call_sid=call_sid,
        status=call_status,
        duration_secs=duration_secs,
        caller_number=caller_number,
        called_number=called_number,
    )

    return Response(content="", status_code=200)
