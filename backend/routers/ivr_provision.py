"""
routers/ivr_provision.py — Twilio number provisioning, called BY POS (not Angular).

Routing contract (new):
    Angular → POS → Python  (Python never calls POS in this flow)

Endpoints:
    POST /api/loopervoice/settings   Actions: searchNumbers | activate | toggleCourse | deactivate
    GET  /api/loopervoice/registry   Internal — returns registry rows for a club
    POST /api/loopervoice/register   One-shot — register an existing Twilio number

Status lifecycle:
    search_initiated → number_registered | registration_failed → released
"""

import logging
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from models.ivr_phone_registry import IvrPhoneRegistry
from models.system_setting import SystemSetting
from pos_client import pos_client
from services.provision_service import ProvisionService, ProvisioningError

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/loopervoice", tags=["provision"])


async def _provision_service_from_db(db: AsyncSession) -> ProvisionService:
    """Create a ProvisionService using credentials from system_settings (falls back to .env)."""
    result = await db.execute(select(SystemSetting))
    smap = {r.key: r.value.strip() for r in result.scalars()}
    account_sid = smap.get("twilio_account_sid") or settings.TWILIO_ACCOUNT_SID
    auth_token = smap.get("twilio_auth_token") or settings.TWILIO_AUTH_TOKEN
    return ProvisionService(account_sid=account_sid, auth_token=auth_token)

MONTHLY_COST = 29.00


# ── Request / Response schemas ────────────────────────────────────────────────

class ProvisionRequest(BaseModel):
    Action: str
    CourseId: int | None = None
    AreaCode: str | None = None
    Count: int = 6
    PhoneNumber: str | None = None
    PosCourseId: int | None = None
    EnableCourseIds: list[int] | None = None
    Enabled: bool | None = None
    ClubId: int | None = None
    ClubName: str | None = None
    Env: str | None = None      # env name — e.g. "Local", decoded by Angular before sending
    BaseUrl: str | None = None  # POS base URL — e.g. http://localhost:49521/


async def _fetch_enable_courses(club_id: int, course_ids: list[int]) -> list[dict]:
    """Enrich course IDs with names/timezones from POS.

    Returns [{course_id, course_name, timezone}] — stored directly in
    enable_course_ids so call handlers have everything they need without a
    live POS call. Falls back to stubs on POS failure so IDs are never lost.
    """
    if not course_ids:
        return []
    try:
        courses_data = await pos_client.get_club_courses(club_id)
        all_courses = (courses_data or {}).get("courses", [])
        lookup = {
            c["CourseId"]: {
                "course_id": c["CourseId"],
                "course_name": c.get("CourseName", f"Course {c['CourseId']}"),
                "timezone": c.get("TimeZone", "America/New_York"),
            }
            for c in all_courses
        }
        return [
            lookup.get(cid, {"course_id": cid, "course_name": f"Course {cid}", "timezone": "America/New_York"})
            for cid in course_ids
        ]
    except Exception as exc:
        logger.warning(f"_fetch_enable_courses(club={club_id}): {exc}")
        return [{"course_id": cid, "course_name": f"Course {cid}", "timezone": "America/New_York"} for cid in course_ids]


def _ok(record: Any, message: str = "success") -> dict:
    return {"Status": 1, "Message": message, "Record": record}


def _err(message: str) -> dict:
    return {"Status": 0, "Message": message, "Record": None}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _derive_base_url(env: str | None) -> str:
    """Derive the POS base URL from the environment name.

    Local  → http://localhost:58947
    cc17   → https://golflerwebapi-cc17.club-caddie.com/
    cc5    → https://golflerwebapi-cc5.club-caddie.com/
    (etc.)
    """
    if not env:
        return ""
    if env.lower() == "local":
        return "http://localhost:58947"
    return f"https://golflerwebapi-{env.lower()}.club-caddie.com/"


def _club_env_filter(club_id: int, env_name: str):
    """Base filter: match club_id AND env_name so Local and CC17 never share rows.
    Uses .astext (->> operator) for string JSONB fields — cast() wraps strings in
    JSON quotes ('"Local"' != 'Local'), causing silent filter mismatches."""
    filters = [IvrPhoneRegistry.info["club_id"].astext == str(club_id)]
    if env_name:
        filters.append(IvrPhoneRegistry.info["env_name"].astext == env_name)
    return filters


# ── Main endpoint (called by POS) ─────────────────────────────────────────────

@router.post("/settings")
async def provision_settings(req: ProvisionRequest, db: AsyncSession = Depends(get_db)):
    action = req.Action.lower()
    env_name = req.Env or ""

    # ── searchNumbers ─────────────────────────────────────────────────────────
    if action == "searchnumbers":
        area_code = (req.AreaCode or "").strip()
        club_id = req.ClubId or 0
        club_name = req.ClubName or ""
        dc_base_url = _derive_base_url(req.Env)

        if club_id:
            # Find existing non-released row for this club+env
            existing = (await db.execute(
                select(IvrPhoneRegistry)
                .where(*_club_env_filter(club_id, env_name))
                .order_by(IvrPhoneRegistry.registered_at.desc())
                .limit(1)
            )).scalars().first()

            now = _now()
            if existing and (existing.info or {}).get("status") != "number_registered":
                # Update the pending entry with latest env/club info
                existing.info = {
                    **(existing.info or {}),
                    "club_name": club_name,
                    "env_name": env_name,
                    "dc_base_url": dc_base_url,
                    "status": "search_initiated",
                    "updated_at": now,
                }
            elif not existing:
                db.add(IvrPhoneRegistry(
                    phone_number="pending",
                    info={
                        "club_id": club_id,
                        "club_name": club_name,
                        "env_name": env_name,
                        "dc_base_url": dc_base_url,
                        "status": "search_initiated",
                        "created_at": now,
                        "updated_at": now,
                    },
                ))
            await db.commit()

        svc = await _provision_service_from_db(db)
        try:
            numbers = svc.search_available_numbers(area_code, req.Count)
        except ProvisioningError as exc:
            return _err(str(exc))

        return _ok({
            "AreaCode": area_code,
            "Numbers": [
                {"PhoneNumber": n["phone_number"], "FriendlyNumber": n["friendly_number"]}
                for n in numbers
            ],
        })

    # ── activate ──────────────────────────────────────────────────────────────
    if action == "activate":
        phone = (req.PhoneNumber or "").strip()
        club_id = req.ClubId or 0
        course_id = req.PosCourseId or req.CourseId or 0

        if not phone:
            return _err("PhoneNumber is required for activate")
        if not club_id:
            return _err("ClubId is required for activate")

        # Find the search_initiated (or registration_failed) row for this club+env
        row = (await db.execute(
            select(IvrPhoneRegistry)
            .where(*_club_env_filter(club_id, env_name))
            .order_by(IvrPhoneRegistry.registered_at.desc())
            .limit(1)
        )).scalars().first()

        # Derive club context from the existing row (stored during searchNumbers)
        existing_info = row.info if row else {}
        club_name = existing_info.get("club_name", req.ClubName or "")
        env_name = existing_info.get("env_name", req.Env or "")
        dc_base_url = existing_info.get("dc_base_url") or _derive_base_url(req.Env)
        _wh_row = await db.get(SystemSetting, "twilio_webhook_base_url")
        webhook_base_url = (_wh_row.value.strip() if _wh_row and _wh_row.value.strip() else None) or settings.BOT_WEBHOOK_BASE_URL
        webhook_url = f"{webhook_base_url}/ivr/club-call"

        # Purchase from Twilio
        svc = await _provision_service_from_db(db)
        try:
            purchased = svc.provision_number(
                course_id=str(course_id),
                phone_number=phone,
                course_name=club_name,
                webhook_base_url=webhook_base_url,
            )
        except ProvisioningError as exc:
            if row:
                now = _now()
                row.info = {**existing_info, "status": "registration_failed", "updated_at": now}
                await db.commit()
            return _err(str(exc))

        twilio_sid = purchased["twilio_sid"]
        friendly = purchased["friendly_number"]
        purchased_phone = purchased["phone_number"]
        now = _now()

        # Enrich course IDs with names/timezones from POS so call handlers
        # can route without a live POS call. Stored directly in enable_course_ids.
        enable_course_ids = await _fetch_enable_courses(club_id, req.EnableCourseIds or [])

        new_info = {
            **existing_info,
            "phone_number": purchased_phone,
            "friendly_number": friendly,
            "twilio_sid": twilio_sid,
            "webhook_url": webhook_url,
            "club_id": club_id,
            "course_id": course_id,
            "enable_course_ids": enable_course_ids,
            "status": "number_registered",
            "activated_at": now,
            "updated_at": now,
        }

        if row:
            row.phone_number = purchased_phone
            row.info = new_info
        else:
            db.add(IvrPhoneRegistry(phone_number=purchased_phone, info=new_info))

        await db.commit()

        return _ok({
            "Status": "number_registered",
            "PhoneNumber": purchased_phone,
            "FriendlyNumber": friendly,
            "TwilioSid": twilio_sid,
            "WebhookUrl": webhook_url,
            "MonthlyCost": MONTHLY_COST,
            "Message": f"IVR number activated. Callers dial {friendly} and select a course.",
        })

    # ── toggleCourse ──────────────────────────────────────────────────────────
    if action == "togglecourse":
        club_id = req.ClubId or 0
        course_id = req.PosCourseId or req.CourseId or 0
        enabled = req.Enabled if req.Enabled is not None else False

        if not club_id:
            return _err("ClubId is required for toggleCourse")

        row = (await db.execute(
            select(IvrPhoneRegistry)
            .where(
                *_club_env_filter(club_id, env_name),
                IvrPhoneRegistry.info["status"].astext == "number_registered",
            )
            .limit(1)
        )).scalars().first()

        if not row:
            return _err("No active IVR entry found for this club in this environment")

        info = dict(row.info or {})
        # enable_course_ids may be [{course_id, course_name, timezone}] (new) or [int] (legacy)
        raw: list = info.get("enable_course_ids", [])
        courses: list[dict] = [
            c if isinstance(c, dict) else {"course_id": c, "course_name": f"Course {c}", "timezone": "America/New_York"}
            for c in raw
        ]
        current_ids = {c["course_id"] for c in courses}

        if enabled and course_id not in current_ids:
            new_entries = await _fetch_enable_courses(club_id, [course_id])
            courses = courses + [e for e in new_entries if e["course_id"] not in current_ids]
        elif not enabled:
            courses = [c for c in courses if c["course_id"] != course_id]

        info["enable_course_ids"] = courses
        info.pop("enable_courses", None)  # remove legacy separate field if present
        info["updated_at"] = _now()
        row.info = info
        await db.commit()

        return _ok({"ClubId": club_id, "CoursesEnabled": [c["course_id"] for c in courses]})

    # ── deactivate ────────────────────────────────────────────────────────────
    if action == "deactivate":
        club_id = req.ClubId or 0
        if not club_id:
            return _err("ClubId is required for deactivate")

        row = (await db.execute(
            select(IvrPhoneRegistry)
            .where(
                *_club_env_filter(club_id, env_name),
                IvrPhoneRegistry.info["status"].astext == "number_registered",
            )
            .limit(1)
        )).scalars().first()

        if row and row.twilio_sid:
            svc = await _provision_service_from_db(db)
            try:
                svc.release_number(row.twilio_sid)
            except ProvisioningError as exc:
                logger.error(f"Twilio release failed for club {club_id}: {exc}")

        if row:
            now = _now()
            row.info = {**(row.info or {}), "status": "released", "released_at": now, "updated_at": now}
            await db.commit()

        return _ok({"Message": f"IVR deactivated for club {club_id}."})

    return _err(f"Unknown action: {req.Action}")


# ── Register existing number (admin one-shot) ─────────────────────────────────

class RegisterExistingRequest(BaseModel):
    phone_number: str
    twilio_sid: str | None = None
    club_id: int
    course_id: int | None = None
    club_name: str = ""
    env_name: str = ""
    base_url: str = ""
    enable_course_ids: list[int] | None = None


@router.post("/register")
async def register_existing_number(req: RegisterExistingRequest, db: AsyncSession = Depends(get_db)):
    """Store an already-purchased Twilio number in ivr_phone_registry."""
    phone = req.phone_number.strip()
    if not phone:
        return _err("phone_number is required")

    friendly = ProvisionService._format_number(phone)
    now = _now()

    existing = (await db.execute(
        select(IvrPhoneRegistry)
        .where(IvrPhoneRegistry.info["club_id"].astext == str(req.club_id))
        .order_by(IvrPhoneRegistry.registered_at.desc())
        .limit(1)
    )).scalars().first()

    if existing:
        info = dict(existing.info or {})
        info.update({
            "friendly_number": friendly,
            "status": "number_registered",
            "updated_at": now,
        })
        if req.twilio_sid:
            info["twilio_sid"] = req.twilio_sid
        if req.course_id:
            info["course_id"] = req.course_id
        if req.club_name:
            info["club_name"] = req.club_name
        if req.env_name:
            info["env_name"] = req.env_name
        derived = _derive_base_url(req.env_name) or req.base_url
        if derived:
            info["dc_base_url"] = derived
        if req.enable_course_ids is not None:
            info["enable_course_ids"] = req.enable_course_ids
        existing.phone_number = phone
        existing.info = info
    else:
        db.add(IvrPhoneRegistry(
            phone_number=phone,
            info={
                "friendly_number": friendly,
                "twilio_sid": req.twilio_sid,
                "club_id": req.club_id,
                "course_id": req.course_id,
                "club_name": req.club_name,
                "env_name": req.env_name,
                "dc_base_url": _derive_base_url(req.env_name) or req.base_url,
                "enable_course_ids": req.enable_course_ids or [],
                "status": "number_registered",
                "created_at": now,
                "updated_at": now,
            },
        ))

    await db.commit()
    logger.info(f"Registered existing number {phone} for club {req.club_id}")

    return _ok({
        "phone_number": phone,
        "friendly_number": friendly,
        "club_id": req.club_id,
        "message": "Number registered successfully.",
    })


# ── Registry details for a club (admin dashboard) ─────────────────────────────

@router.get("/registry")
async def get_registry(club_id: int, env_name: str = "", db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(IvrPhoneRegistry)
        .where(*_club_env_filter(club_id, env_name))
        .order_by(IvrPhoneRegistry.registered_at.desc())
    )
    rows = result.scalars().all()
    return {
        "Status": 1,
        "Record": [
            {
                "id": r.id,
                "phone_number": r.phone_number,
                "registered_at": r.registered_at.isoformat() if r.registered_at else None,
                **(r.info or {}),
            }
            for r in rows
        ],
    }
