"""
admin_environments.py — ClubCaddie environment health tracking.

Environments are derived from distinct env_name values in ivr_phone_registry.
Each env's dc_base_url is pinged to measure latency and determine status.

Endpoints:
  GET  /admin/environments              — all envs with latest health + clubs
  POST /admin/environments/{env}/ping   — ping one env, store result
  POST /admin/environments/ping-all     — ping all envs concurrently
"""

import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import String, cast, func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.environment_ping import EnvironmentPing
from models.ivr_phone_registry import IvrPhoneRegistry
from routers.admin_calls import get_current_user
from services.call_log_service import call_log_service

logger = logging.getLogger(__name__)

router = APIRouter(tags=["environments"])

_DEGRADED_THRESHOLD_MS = 1500
_PING_TIMEOUT_SECS = 5
_UPTIME_BARS = 96       # 24h at 15-min resolution
_SPARKLINE_POINTS = 10  # recent pings for latency chart


# ── Schemas ────────────────────────────────────────────────────────────────────

class ClubInfo(BaseModel):
    club_id: int
    club_name: str

class EnvCard(BaseModel):
    env_name: str
    base_url: str
    status: str                      # healthy | degraded | unreachable
    latency_ms: int | None
    latency_history: list[int | None]
    last_ping_at: datetime | None
    last_seen_at: datetime | None    # last successful ping (for unreachable msg)
    clubs: list[ClubInfo]
    active_calls: int
    uptime_pct: float
    uptime_bars: list[str]           # each: healthy | degraded | unreachable | unknown
    error_msg: str | None

class EnvsResponse(BaseModel):
    environments: list[EnvCard]
    total: int
    healthy_count: int
    total_active_calls: int
    checked_at: datetime


# ── Ping helper ────────────────────────────────────────────────────────────────

async def _do_ping(base_url: str) -> tuple[str, int | None, str | None]:
    """Returns (status, latency_ms, error_msg)."""
    try:
        t0 = time.monotonic()
        async with httpx.AsyncClient(timeout=_PING_TIMEOUT_SECS) as client:
            resp = await client.get(base_url)
        latency = int((time.monotonic() - t0) * 1000)
        if resp.status_code < 500:
            status = "healthy" if latency < _DEGRADED_THRESHOLD_MS else "degraded"
            return status, latency, None
        return "degraded", latency, f"HTTP {resp.status_code}"
    except httpx.TimeoutException:
        return "unreachable", None, f"connect ETIMEDOUT — {base_url.split('//')[1] if '//' in base_url else base_url}"
    except Exception as exc:
        return "unreachable", None, str(exc)


async def _store_ping(db: AsyncSession, env_name: str, status: str, latency_ms: int | None, error_msg: str | None) -> EnvironmentPing:
    row = EnvironmentPing(
        env_name=env_name,
        status=status,
        latency_ms=latency_ms,
        error_msg=error_msg,
    )
    db.add(row)
    await db.flush()
    # Keep only the last 200 rows per env (trim old history)
    old_ids = await db.execute(
        select(EnvironmentPing.id)
        .where(EnvironmentPing.env_name == env_name)
        .order_by(EnvironmentPing.pinged_at.desc())
        .offset(200)
        .limit(10000)
    )
    ids_to_delete = [r[0] for r in old_ids.all()]
    if ids_to_delete:
        await db.execute(
            text("DELETE FROM environment_pings WHERE id = ANY(:ids)"),
            {"ids": ids_to_delete},
        )
    await db.commit()
    await db.refresh(row)
    return row


# ── Data aggregation ───────────────────────────────────────────────────────────

async def _build_env_cards(db: AsyncSession) -> list[EnvCard]:
    # 1. Group registry by env_name → clubs + base_url
    reg_result = await db.execute(
        select(IvrPhoneRegistry).order_by(IvrPhoneRegistry.registered_at)
    )
    registry_rows = reg_result.scalars().all()

    envs: dict[str, dict] = {}
    for row in registry_rows:
        name = row.env_name
        if not name:
            continue
        if name not in envs:
            envs[name] = {"base_url": row.dc_base_url, "clubs": []}
        if row.club_id and row.club_name:
            club = ClubInfo(club_id=row.club_id, club_name=row.club_name)
            if club not in envs[name]["clubs"]:
                envs[name]["clubs"].append(club)

    if not envs:
        return []

    # 2. Active calls per env (from in-memory call meta)
    active_per_env: dict[str, int] = {}
    for meta in call_log_service._call_meta.values():
        en = meta.get("env_name", "")
        if en:
            active_per_env[en] = active_per_env.get(en, 0) + 1

    # 3. Ping history for all envs
    cutoff_bars = datetime.now(timezone.utc) - timedelta(hours=24)
    cutoff_spark = datetime.now(timezone.utc) - timedelta(hours=2)

    ping_result = await db.execute(
        select(EnvironmentPing)
        .where(EnvironmentPing.pinged_at >= cutoff_bars)
        .order_by(EnvironmentPing.pinged_at.asc())
    )
    all_pings = ping_result.scalars().all()

    pings_by_env: dict[str, list[EnvironmentPing]] = {}
    for p in all_pings:
        pings_by_env.setdefault(p.env_name, []).append(p)

    cards: list[EnvCard] = []
    for env_name, info in sorted(envs.items()):
        pings = pings_by_env.get(env_name, [])

        # Latest ping
        latest = pings[-1] if pings else None
        last_seen = next(
            (p.pinged_at for p in reversed(pings) if p.status != "unreachable"),
            None,
        )

        # Sparkline — last N pings within 2h
        spark_pings = [p for p in pings if p.pinged_at >= cutoff_spark]
        latency_history = [p.latency_ms for p in spark_pings[-_SPARKLINE_POINTS:]]

        # 24h uptime bars — bucket pings into 96 × 15-min slots
        bars: list[str] = []
        now = datetime.now(timezone.utc)
        for i in range(_UPTIME_BARS - 1, -1, -1):
            slot_start = now - timedelta(minutes=15 * (i + 1))
            slot_end   = now - timedelta(minutes=15 * i)
            slot_pings = [p for p in pings if slot_start <= p.pinged_at < slot_end]
            if not slot_pings:
                bars.append("unknown")
            else:
                worst = max(
                    slot_pings,
                    key=lambda p: {"healthy": 0, "degraded": 1, "unreachable": 2}.get(p.status, 0),
                )
                bars.append(worst.status)

        # Uptime %: count healthy+degraded slots out of known slots
        known = [b for b in bars if b != "unknown"]
        if known:
            up = sum(1 for b in known if b in ("healthy", "degraded"))
            uptime_pct = round(up / len(known) * 100, 1)
        else:
            uptime_pct = 100.0

        cards.append(EnvCard(
            env_name=env_name,
            base_url=info["base_url"],
            status=latest.status if latest else "unknown",
            latency_ms=latest.latency_ms if latest else None,
            latency_history=latency_history,
            last_ping_at=latest.pinged_at if latest else None,
            last_seen_at=last_seen,
            clubs=info["clubs"],
            active_calls=active_per_env.get(env_name, 0),
            uptime_pct=uptime_pct,
            uptime_bars=bars,
            error_msg=latest.error_msg if latest else None,
        ))

    return cards


# ── Endpoints ──────────────────────────────────────────────────────────────────

@router.get("/environments", response_model=EnvsResponse)
async def list_environments(
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EnvsResponse:
    cards = await _build_env_cards(db)
    healthy = sum(1 for c in cards if c.status == "healthy")
    live_calls = sum(c.active_calls for c in cards)
    return EnvsResponse(
        environments=cards,
        total=len(cards),
        healthy_count=healthy,
        total_active_calls=live_calls,
        checked_at=datetime.now(timezone.utc),
    )


@router.post("/environments/ping-all", response_model=EnvsResponse)
async def ping_all_environments(
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EnvsResponse:
    # Gather unique env → base_url from registry
    reg_result = await db.execute(select(IvrPhoneRegistry))
    rows = reg_result.scalars().all()

    env_urls: dict[str, str] = {}
    for row in rows:
        if row.env_name and row.dc_base_url and row.env_name not in env_urls:
            env_urls[row.env_name] = row.dc_base_url

    if not env_urls:
        raise HTTPException(status_code=404, detail="No environments in registry")

    results = await asyncio.gather(*[
        _do_ping(url) for url in env_urls.values()
    ])

    for (env_name, url), (pstatus, latency, err) in zip(env_urls.items(), results):
        await _store_ping(db, env_name, pstatus, latency, err)

    cards = await _build_env_cards(db)
    healthy = sum(1 for c in cards if c.status == "healthy")
    live_calls = sum(c.active_calls for c in cards)
    return EnvsResponse(
        environments=cards,
        total=len(cards),
        healthy_count=healthy,
        total_active_calls=live_calls,
        checked_at=datetime.now(timezone.utc),
    )


@router.post("/environments/{env_name}/ping", response_model=EnvCard)
async def ping_environment(
    env_name: str,
    _user: str = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> EnvCard:
    reg_result = await db.execute(
        select(IvrPhoneRegistry).where(
            IvrPhoneRegistry.info["env_name"].astext == env_name
        ).limit(1)
    )
    row = reg_result.scalar_one_or_none()
    if not row:
        raise HTTPException(status_code=404, detail=f"Environment '{env_name}' not found")

    pstatus, latency, err = await _do_ping(row.dc_base_url)
    await _store_ping(db, env_name, pstatus, latency, err)

    cards = await _build_env_cards(db)
    card = next((c for c in cards if c.env_name == env_name), None)
    if not card:
        raise HTTPException(status_code=404, detail="Environment not found after ping")
    return card
