"""
pos_client.py — Async HTTP client for the Golfler POS LooperVoice API.

Python is stateless — all IVR config lives in the POS SQL Server.

Base URL:  POS_API_BASE_URL from .env  (e.g. http://localhost:49521)
Auth:      ApiKey header = GOLFLER_API_KEY from .env
"""

import logging
import httpx
from config import settings

logger = logging.getLogger(__name__)


class PosApiClient:
    def __init__(self):
        self._client = httpx.AsyncClient(
            base_url=settings.POS_API_BASE_URL,
            headers={"ApiKey": settings.GOLFLER_API_KEY},
            timeout=10.0,
        )

    # ── Read ──────────────────────────────────────────────────────────────────

    async def get_club_by_phone(self, phone: str) -> dict | None:
        """Called on every inbound Twilio call — returns club + all courses."""
        try:
            r = await self._client.get("/LooperVoice/ClubByPhone", params={"phone": phone})
            r.raise_for_status()
            data = r.json()
            return data.get("Record") if data.get("Status") == 1 else None
        except Exception as exc:
            logger.error(f"PosApiClient.get_club_by_phone({phone}): {exc}")
            return None

    async def get_ivr_status(self, pos_course_id: int) -> dict | None:
        """Called on WebSocket connect and call-status events — returns IvrStatusDto."""
        try:
            r = await self._client.post("/LooperVoiceIntegration/Settings", json={
                "Action": "status",
                "CourseId": pos_course_id,
            })
            r.raise_for_status()
            data = r.json()
            return data.get("Record") if data.get("Status") == 1 else None
        except Exception as exc:
            logger.error(f"PosApiClient.get_ivr_status({pos_course_id}): {exc}")
            return None

    async def get_club_courses(self, club_id: int) -> dict | None:
        """Called during activate flow to show the course-selection checklist."""
        try:
            r = await self._client.get("/LooperVoice/ClubCourses", params={"clubId": club_id})
            r.raise_for_status()
            data = r.json()
            return data.get("Record") if data.get("Status") == 1 else None
        except Exception as exc:
            logger.error(f"PosApiClient.get_club_courses({club_id}): {exc}")
            return None

    # ── Write ─────────────────────────────────────────────────────────────────

    async def log_call(
        self,
        club_id: int,
        course_id: int,
        twilio_call_sid: str,
        caller_number: str,
        duration_secs: int | None,
        status: str,
        started_at: str | None,
        ended_at: str | None,
    ) -> bool:
        """Record a completed call for analytics."""
        try:
            r = await self._client.post("/LooperVoice/LogCall", json={
                "ClubId": club_id,
                "CourseId": course_id,
                "TwilioCallSid": twilio_call_sid,
                "CallerNumber": caller_number,
                "DurationSecs": duration_secs,
                "Status": status,
                "StartedAt": started_at,
                "EndedAt": ended_at,
            })
            r.raise_for_status()
            return r.json().get("Status") == 1
        except Exception as exc:
            logger.error(f"PosApiClient.log_call({twilio_call_sid}): {exc}")
            return False

    async def close(self):
        await self._client.aclose()


# Singleton — imported by routers and bot
pos_client = PosApiClient()
