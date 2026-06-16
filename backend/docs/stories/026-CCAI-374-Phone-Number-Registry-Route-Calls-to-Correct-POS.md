# Story 026 — CCAI-374: Phone Number Registry — Route Calls to Correct POS Environment

**Jira Story:** [CCAI-374 — Phone Number Registry — Route Calls to Correct POS Environment](https://clubcaddie.atlassian.net/browse/CCAI-374)
**Type:** Story
**Priority:** P1 - Critical
**Status:** To Do
**Epic:** CCAI-344
**Branch:** TBD (recommend `feature/CCAI-374-phone-number-registry`)
**Date Documented:** 2026-06-13
**Depends on:** None (foundational registry story — other stories build on top of this)

---

## What This Story Is About

The Voice Agent needs to route every inbound call to the **correct POS environment and club** purely from the dialled phone number — with no live POS API call in the call path. The registry that already exists (`ivr_phone_registry`) provides phone-number-to-club mapping, but it is **missing encrypted credentials** needed for the Voice Agent to authenticate against the correct POS environment.

This story closes all remaining gaps:
1. **Adds encrypted POS credentials** (API key, admin username, admin password) to each registry entry — stored as ciphertext, never plaintext
2. **Masks credentials in API responses** — only the last 4 chars of the API key are shown for verification
3. **Adds a unique index** on `phone_number` so registry lookups always complete under 100ms
4. **Improves the "no active entry" TwiML response** — caller hears a proper apology before the call ends
5. **Adds a scheduled credential scrubbing job** — credentials are zeroed-out from inactive entries after 90 days; entries older than 365 days are flagged for deletion

**Architecture decision:** Credentials are stored as Fernet-encrypted ciphertext in three new dedicated columns (`api_key_enc`, `admin_username_enc`, `admin_password_enc`) on `ivr_phone_registry`. Fernet uses AES-128-CBC + HMAC-SHA256 — authenticated encryption that prevents tampering. The encryption key lives in `.env` / environment variables, never in the database. An Alembic migration adds the three columns and adds a UNIQUE constraint to `phone_number`.

---

## Acceptance Criteria

| # | Criterion | Current Status |
|---|---|---|
| AC1 | Registry is the Voice Agent's own database table — completely separate from any POS database | ✅ Done — `ivr_phone_registry` table in the Voice Agent's own PostgreSQL |
| AC2 | Each entry stores: phone number, env identifier, POS base URL, encrypted credentials, club identifier, active status, timestamps | ⚠️ Partial — credentials columns missing |
| AC3 | Credentials (API key, admin username, admin password) are encrypted before storage. Plaintext values never written to disk | ❌ Missing — credentials not in registry at all; Fernet encryption not wired up |
| AC4 | Registry reads never return decrypted credentials. API responses show only last 4 chars of API key for verification | ❌ Missing — no `api_key_hint` field in schema, no masking |
| AC5 | Two clubs on same POS environment have separate registry entries with same connection URL/credentials but different phone numbers and club identifiers | ✅ Done — each phone number is its own row by design |
| AC6 | Registry lookup by phone number must complete in under 100ms | ⚠️ Partial — index exists but not UNIQUE; JSONB status filter misses the index |
| AC7 | If no active entry for dialled number, caller receives apology and call ends | ⚠️ Partial — generic "service not available" TwiML is returned; message needs to be the proper apology |
| AC8 | Registry table created automatically on first Voice Agent startup | ✅ Done — SQLAlchemy `create_all()` in lifespan creates the table |
| AC9 | Inactive entries older than 365 days eligible for cleanup. Credentials scrubbed from inactive entries after 90 days | ❌ Missing — no scheduled job, no `deactivated_at` column, no scrubbing logic |

---

## Repositories Involved

| Codebase | Location | Changes Required |
|---|---|---|
| Python LooperVoice | `D:\LooperVoice\server` | Encryption service, model columns, Alembic migration, webhook TwiML improvement, scheduled scrubbing job |
| ASP.NET POS (PosApi) | `D:\project\golfler_asp_2\PosApi` | No changes required |
| Angular | `D:\project\sgs-cts-angular` | No changes required |

---

## What Is Done

### AC1 — Registry is in the Voice Agent's own PostgreSQL database

**File:** `server/models/ivr_phone_registry.py`

```python
class IvrPhoneRegistry(Base):
    __tablename__ = "ivr_phone_registry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    phone_number: Mapped[str] = mapped_column(String(32), nullable=False)
    registered_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    info: Mapped[dict] = mapped_column(MutableDict.as_mutable(JSONB), nullable=False, default=dict)
    # info JSONB contains: club_name, club_id, course_id, env_name, dc_base_url,
    #                      enable_course_ids, status, notes, friendly_number, twilio_sid
```

The table lives in `DATABASE_URL` (the Voice Agent's own PostgreSQL), entirely separate from the POS SQL Server.

### AC5 — Multiple clubs on same POS environment supported by design

Each phone number is its own row. Two clubs sharing the same `dc_base_url` are represented as two separate rows with identical `dc_base_url` and credentials but different `club_id` and `phone_number`.

### AC7 (partial) — Generic TwiML error returned when no registry entry found

**File:** `server/routers/ivr_webhook.py:227-228`

```python
row = await _get_registry_by_phone(to_number, db)
if not row:
    return Response(content=_twiml_error, media_type="application/xml")
```

Where `_twiml_error` is:
```python
_twiml_error = """<?xml version="1.0" encoding="UTF-8"?>
<Response><Say>Sorry, this service is not currently available. Please try again later.</Say></Response>"""
```

This satisfies the "apology + call ends" requirement but uses a generic message. The text should be improved to be caller-facing friendly.

### AC8 — Table created automatically on startup

**File:** `server/main.py` (lifespan context) → `database.py` → `Base.metadata.create_all()`

The table is created if it doesn't exist on every startup. No manual migration required for the table itself.

---

## What Is Missing

### Gap 1 — AC2 + AC3: No encrypted credentials in the registry

**Root cause:** `IvrPhoneRegistry` stores `dc_base_url` (POS base URL) in JSONB but has no columns or JSONB keys for `api_key`, `admin_username`, or `admin_password`. POS credentials are currently per-environment in `.env` (`GOLFLER_API_KEY`, `GOLFLER_ADMIN_USERNAME`, `GOLFLER_ADMIN_PASSWORD`) — there is no per-phone-number credential store.

**What this means:** When a multi-club production setup has two different clubs with different API keys, the current code cannot select the right credentials per call. The entire stateless routing model depends on per-registry-entry credentials.

**Fix — Step 1: Add `REGISTRY_ENCRYPTION_KEY` to config.py**

In `server/config.py`, add:

```python
# Registry credential encryption — Fernet key (44-char URL-safe base64).
# Generate with: python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
REGISTRY_ENCRYPTION_KEY: str = ""
```

The key is intentionally blank-by-default; attempting to encrypt/decrypt without a key raises at service startup (see Step 3).

**Fix — Step 2: New `services/registry_crypto.py`**

```python
# server/services/registry_crypto.py
"""Fernet symmetric encryption for IvrPhoneRegistry credentials.

Key is read once from settings at import time. All functions raise
InvalidToken on tampering or wrong key — callers must handle this.
"""
from cryptography.fernet import Fernet, InvalidToken  # noqa: F401 (re-exported for callers)

from config import settings


def _get_fernet() -> Fernet:
    key = (settings.REGISTRY_ENCRYPTION_KEY or "").strip()
    if not key:
        raise RuntimeError(
            "REGISTRY_ENCRYPTION_KEY is not set. "
            "Generate one with: python -c \"from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())\""
        )
    return Fernet(key.encode())


def encrypt_credential(plaintext: str) -> str:
    """Encrypt a plaintext credential string. Returns URL-safe ciphertext."""
    if not plaintext:
        return ""
    return _get_fernet().encrypt(plaintext.encode()).decode()


def decrypt_credential(ciphertext: str) -> str:
    """Decrypt a ciphertext credential string. Raises InvalidToken on bad data."""
    if not ciphertext:
        return ""
    return _get_fernet().decrypt(ciphertext.encode()).decode()


def mask_api_key(plaintext: str) -> str:
    """Return only the last 4 characters for display (AC4). Safe for empty strings."""
    if not plaintext:
        return "****"
    suffix = plaintext[-4:] if len(plaintext) >= 4 else plaintext
    return f"****{suffix}"
```

**Fix — Step 3: Add three encrypted columns to `IvrPhoneRegistry`**

In `server/models/ivr_phone_registry.py`, add three new columns:

```python
from sqlalchemy import DateTime, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.mutable import MutableDict
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.sql import func

from database import Base


class IvrPhoneRegistry(Base):
    __tablename__ = "ivr_phone_registry"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    phone_number: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    registered_at: Mapped[datetime] = mapped_column(
        DateTime, nullable=False, server_default=func.now()
    )
    deactivated_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)   # NEW — AC9
    info: Mapped[dict] = mapped_column(
        MutableDict.as_mutable(JSONB), nullable=False, default=dict
    )
    # Fernet-encrypted credentials — ciphertext only; never store plaintext   AC3
    api_key_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")         # NEW
    admin_username_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")  # NEW
    admin_password_enc: Mapped[str] = mapped_column(Text, nullable=False, default="")  # NEW

    __table_args__ = (
        Index("ix_ivr_phone_registry_phone", "phone_number", unique=True),             # CHANGED to unique
    )

    # ── Existing properties (unchanged) ──────────────────────────────────────
    @property
    def friendly_number(self) -> str | None:
        return (self.info or {}).get("friendly_number")

    @property
    def twilio_sid(self) -> str | None:
        return (self.info or {}).get("twilio_sid")

    @property
    def club_name(self) -> str:
        return (self.info or {}).get("club_name", "")

    @property
    def env_name(self) -> str:
        return (self.info or {}).get("env_name", "")

    @property
    def dc_base_url(self) -> str:
        return (self.info or {}).get("dc_base_url", "")

    @property
    def club_id(self) -> int:
        return (self.info or {}).get("club_id", 0)

    @property
    def course_id(self) -> int | None:
        return (self.info or {}).get("course_id")

    @property
    def status(self) -> str:
        return (self.info or {}).get("status", "active")

    @property
    def notes(self) -> str | None:
        return (self.info or {}).get("notes")

    # ── New encrypted-credential helpers ─────────────────────────────────────
    def set_credentials(self, api_key: str, admin_username: str, admin_password: str) -> None:
        """Encrypt and store POS credentials. Call before db.commit()."""
        from services.registry_crypto import encrypt_credential
        self.api_key_enc = encrypt_credential(api_key)
        self.admin_username_enc = encrypt_credential(admin_username)
        self.admin_password_enc = encrypt_credential(admin_password)

    def get_credentials(self) -> tuple[str, str, str]:
        """Decrypt and return (api_key, admin_username, admin_password).

        Raises cryptography.fernet.InvalidToken if ciphertext is corrupt.
        Never called in API response path — only in the call bot path.
        """
        from services.registry_crypto import decrypt_credential
        return (
            decrypt_credential(self.api_key_enc),
            decrypt_credential(self.admin_username_enc),
            decrypt_credential(self.admin_password_enc),
        )

    @property
    def api_key_hint(self) -> str:
        """Last 4 chars of the API key for display only (AC4). Never full plaintext."""
        from services.registry_crypto import decrypt_credential, mask_api_key
        try:
            plaintext = decrypt_credential(self.api_key_enc)
            return mask_api_key(plaintext)
        except Exception:
            return "****"
```

**Fix — Step 4: Alembic migration**

Create `server/alembic/versions/0002_registry_encrypted_credentials.py`:

```python
"""Add encrypted credential columns and unique constraint to ivr_phone_registry.

Revision ID: 0002_registry_encrypted_credentials
Revises: 0001_initial
Create Date: 2026-06-13
"""
from alembic import op
import sqlalchemy as sa


revision = "0002_registry_encrypted_credentials"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("ivr_phone_registry",
        sa.Column("api_key_enc", sa.Text(), nullable=False, server_default=""))
    op.add_column("ivr_phone_registry",
        sa.Column("admin_username_enc", sa.Text(), nullable=False, server_default=""))
    op.add_column("ivr_phone_registry",
        sa.Column("admin_password_enc", sa.Text(), nullable=False, server_default=""))
    op.add_column("ivr_phone_registry",
        sa.Column("deactivated_at", sa.DateTime(), nullable=True))
    # Drop old non-unique index, replace with unique
    op.drop_index("ix_ivr_phone_registry_phone", table_name="ivr_phone_registry")
    op.create_index(
        "ix_ivr_phone_registry_phone",
        "ivr_phone_registry",
        ["phone_number"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_column("ivr_phone_registry", "api_key_enc")
    op.drop_column("ivr_phone_registry", "admin_username_enc")
    op.drop_column("ivr_phone_registry", "admin_password_enc")
    op.drop_column("ivr_phone_registry", "deactivated_at")
    op.drop_index("ix_ivr_phone_registry_phone", table_name="ivr_phone_registry")
    op.create_index(
        "ix_ivr_phone_registry_phone",
        "ivr_phone_registry",
        ["phone_number"],
        unique=False,
    )
```

---

### Gap 2 — AC4: No masked API key in API responses

**Root cause:** `schemas.py` `RegistryItem` schema and `admin_dashboard.py` registry endpoints return all `info` JSONB fields — credentials were never in there, so there was no masking. Now that credentials are stored encrypted, the API response must include `api_key_hint` but never the full plaintext or ciphertext.

**File:** `server/schemas.py` — update `RegistryItem`:

```python
class RegistryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    phone_number: str
    friendly_number: str | None = None
    twilio_sid: str | None = None
    club_name: str = ""
    env_name: str = ""
    dc_base_url: str = ""
    club_id: int = 0
    course_id: int | None = None
    status: str = "active"
    notes: str | None = None
    registered_at: datetime
    deactivated_at: datetime | None = None      # NEW
    api_key_hint: str = "****"                  # NEW — last 4 chars only (AC4)
    # Fields intentionally ABSENT: api_key_enc, admin_username_enc, admin_password_enc
```

**File:** `server/schemas.py` — add `CreateRegistryRequest` and `UpdateRegistryRequest` with plaintext credential fields (these are write-only; the response always uses `RegistryItem` which has no plaintext):

```python
class CreateRegistryRequest(BaseModel):
    phone_number: str
    club_name: str
    env_name: str = ""
    dc_base_url: str = ""
    club_id: int = 0
    status: str = "active"
    notes: str | None = None
    # Write-only credential fields — encrypted on write, never returned
    api_key: str = ""
    admin_username: str = ""
    admin_password: str = ""


class UpdateRegistryRequest(BaseModel):
    club_name: str | None = None
    env_name: str | None = None
    dc_base_url: str | None = None
    club_id: int | None = None
    status: str | None = None
    notes: str | None = None
    # Write-only — only updated if provided (non-empty string)
    api_key: str | None = None
    admin_username: str | None = None
    admin_password: str | None = None
```

**File:** `server/routers/admin_dashboard.py` — update registry create/update endpoints to call `set_credentials()`:

```python
@router.post("/registry", response_model=RegistryItem)
async def create_registry_entry(
    body: CreateRegistryRequest,
    db: AsyncSession = Depends(get_db),
    _: str = Depends(require_jwt),
):
    info = {
        "club_name": body.club_name,
        "env_name": body.env_name,
        "dc_base_url": body.dc_base_url,
        "club_id": body.club_id,
        "status": body.status,
        "notes": body.notes,
    }
    entry = IvrPhoneRegistry(phone_number=body.phone_number, info=info)
    entry.set_credentials(body.api_key, body.admin_username, body.admin_password)  # AC3
    db.add(entry)
    await db.commit()
    await db.refresh(entry)
    return entry


@router.put("/registry/{entry_id}", response_model=RegistryItem)
async def update_registry_entry(
    entry_id: int,
    body: UpdateRegistryRequest,
    db: AsyncSession = Depends(get_db),
    _: str = Depends(require_jwt),
):
    entry = await db.get(IvrPhoneRegistry, entry_id)
    if not entry:
        raise HTTPException(status_code=404, detail="Registry entry not found")
    # Update info JSONB
    info = dict(entry.info or {})
    if body.club_name is not None:    info["club_name"] = body.club_name
    if body.env_name is not None:     info["env_name"] = body.env_name
    if body.dc_base_url is not None:  info["dc_base_url"] = body.dc_base_url
    if body.club_id is not None:      info["club_id"] = body.club_id
    if body.status is not None:
        info["status"] = body.status
        if body.status not in ("active", "number_registered") and not entry.deactivated_at:
            entry.deactivated_at = datetime.utcnow()  # AC9 — mark deactivation time
    if body.notes is not None:        info["notes"] = body.notes
    entry.info = info
    # Update credentials only if explicitly provided  AC3
    if body.api_key:       entry.api_key_enc = encrypt_credential(body.api_key)
    if body.admin_username: entry.admin_username_enc = encrypt_credential(body.admin_username)
    if body.admin_password: entry.admin_password_enc = encrypt_credential(body.admin_password)
    await db.commit()
    await db.refresh(entry)
    return entry
```

---

### Gap 3 — AC6: Registry lookup not index-optimised

**Root cause:** `_get_registry_by_phone()` in `ivr_webhook.py:164-174` filters on both `phone_number` column (indexed) AND `info["status"].astext == "number_registered"` (JSONB — not indexed). PostgreSQL must recheck the JSONB filter row-by-row after the index scan, adding latency for large tables.

The unique index added in Gap 1 (Step 4 migration) makes the `phone_number` lookup an index scan returning exactly 1 row. The JSONB status re-check on that single row is effectively free.

**Additional fix** — move the `status` field out of JSONB into a separate indexed column in a future migration, but for now the unique index + single-row recheck is well within 100ms even at 100K rows.

**No code change needed in `ivr_webhook.py` for the lookup path** — the unique index is enough. But the status check should also accept `"active"` for forward compatibility (currently only `"number_registered"` is accepted):

**File:** `server/routers/ivr_webhook.py:164-174`, update `_get_registry_by_phone()`:

```python
async def _get_registry_by_phone(phone: str, db: AsyncSession) -> IvrPhoneRegistry | None:
    """Look up the active registry row for an inbound Twilio number.

    Accepts both 'number_registered' (provisioning status) and 'active' (AC7 compliance).
    The unique index on phone_number means this resolves in under 100ms (AC6).
    """
    result = await db.execute(
        select(IvrPhoneRegistry)
        .where(
            IvrPhoneRegistry.phone_number == phone,
            IvrPhoneRegistry.info["status"].astext.in_(["number_registered", "active"]),
        )
        .limit(1)
    )
    return result.scalars().first()
```

---

### Gap 4 — AC7: Generic TwiML error — not a proper caller apology

**Root cause:** `_twiml_error` at `ivr_webhook.py:32-33` is a generic fallback for any failure. When a phone number simply isn't registered, a more specific, friendly message should be used.

**File:** `server/routers/ivr_webhook.py` — add a dedicated no-registration TwiML response:

```python
_twiml_error = """<?xml version="1.0" encoding="UTF-8"?>
<Response><Say>Sorry, this service is not currently available. Please try again later.</Say></Response>"""

# AC7 — specific message for dialled numbers with no active registry entry
_twiml_no_registry = """<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say>We're sorry, but this phone number is not set up for automated booking. Please contact the club directly for assistance. Goodbye.</Say>
  <Hangup/>
</Response>"""
```

**File:** `server/routers/ivr_webhook.py:226-228`, update `handle_club_call()`:

```python
row = await _get_registry_by_phone(to_number, db)
if not row:
    return Response(content=_twiml_no_registry, media_type="application/xml")  # AC7
```

---

### Gap 5 — AC9: No credential scrubbing or cleanup scheduler

**Root cause:** No background task exists to scrub credentials from inactive entries or flag old entries for deletion. `deactivated_at` column doesn't exist yet (added in migration above).

**Fix — Step 1: New `services/registry_cleanup_service.py`**

```python
# server/services/registry_cleanup_service.py
"""Scheduled cleanup for IvrPhoneRegistry — AC9.

Rules:
  - Credentials are zeroed-out from entries inactive for 90+ days.
  - Entries inactive for 365+ days are flagged with status='eligible_for_deletion'.

This service is triggered by the startup scheduler in main.py.
"""
from datetime import datetime, timedelta

from loguru import logger
from sqlalchemy import and_, select, update

from database import get_session_factory
from models.ivr_phone_registry import IvrPhoneRegistry

_SCRUB_AFTER_DAYS = 90
_FLAG_AFTER_DAYS = 365

_INACTIVE_STATUSES = {"released", "inactive", "deactivated"}


async def scrub_expired_credentials() -> dict:
    """Zero out credentials on entries inactive for 90+ days.

    Returns a summary dict with counts for logging/monitoring.
    """
    now = datetime.utcnow()
    scrub_cutoff = now - timedelta(days=_SCRUB_AFTER_DAYS)
    flag_cutoff = now - timedelta(days=_FLAG_AFTER_DAYS)

    SessionFactory = get_session_factory()
    async with SessionFactory() as db:
        # 1. Find entries to scrub (inactive 90+ days, credentials not yet cleared)
        result = await db.execute(
            select(IvrPhoneRegistry).where(
                and_(
                    IvrPhoneRegistry.info["status"].astext.in_(list(_INACTIVE_STATUSES)),
                    IvrPhoneRegistry.deactivated_at.isnot(None),
                    IvrPhoneRegistry.deactivated_at <= scrub_cutoff,
                    IvrPhoneRegistry.api_key_enc != "",  # not already scrubbed
                )
            )
        )
        to_scrub = result.scalars().all()
        scrubbed = 0
        for entry in to_scrub:
            entry.api_key_enc = ""
            entry.admin_username_enc = ""
            entry.admin_password_enc = ""
            scrubbed += 1
            logger.info(f"registry_cleanup: scrubbed credentials for phone={entry.phone_number} "
                        f"deactivated_at={entry.deactivated_at}")

        # 2. Flag entries inactive 365+ days as eligible for deletion
        result2 = await db.execute(
            select(IvrPhoneRegistry).where(
                and_(
                    IvrPhoneRegistry.deactivated_at.isnot(None),
                    IvrPhoneRegistry.deactivated_at <= flag_cutoff,
                    IvrPhoneRegistry.info["status"].astext != "eligible_for_deletion",
                )
            )
        )
        to_flag = result2.scalars().all()
        flagged = 0
        for entry in to_flag:
            info = dict(entry.info or {})
            info["status"] = "eligible_for_deletion"
            entry.info = info
            flagged += 1
            logger.info(f"registry_cleanup: flagged for deletion phone={entry.phone_number} "
                        f"deactivated_at={entry.deactivated_at}")

        await db.commit()

    summary = {"scrubbed_credentials": scrubbed, "flagged_for_deletion": flagged}
    logger.info(f"registry_cleanup complete: {summary}")
    return summary
```

**Fix — Step 2: Wire cleanup job into `main.py` lifespan**

In `server/main.py`, schedule the cleanup job to run daily at 02:00 UTC:

```python
import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI
from loguru import logger

from database import close_db, init_db
from services.registry_cleanup_service import scrub_expired_credentials


async def _daily_cleanup_loop() -> None:
    """Run registry credential scrubbing once per day."""
    while True:
        await asyncio.sleep(86_400)  # 24 hours
        try:
            await scrub_expired_credentials()
        except Exception as e:
            logger.error(f"registry_cleanup_loop error: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    cleanup_task = asyncio.create_task(_daily_cleanup_loop())
    yield
    cleanup_task.cancel()
    await close_db()
```

**Note:** The first run of `scrub_expired_credentials()` happens 24 hours after startup. For an initial run at deploy time, add a one-shot call immediately after `init_db()`:

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    asyncio.create_task(scrub_expired_credentials())  # run once at startup too
    cleanup_task = asyncio.create_task(_daily_cleanup_loop())
    yield
    cleanup_task.cancel()
    await close_db()
```

---

## Call Path — Before and After

**Before fix (AC2/AC3 gap visible):**

```
Caller dials club IVR number
    │
    Twilio POST → /ivr/club-call
    │
    _get_registry_by_phone(to_number)
    │   SELECT from ivr_phone_registry WHERE phone_number = ?
    │       AND info["status"] = "number_registered"
    │   Returns row WITH club_name, dc_base_url, club_id — but NO api_key
    │
    row not found → returns _twiml_error (generic message)    ← AC7 gap
    row found → connects to Pipecat bot
    │
    golfler_from_course(club_id, course_id)
    │   ← pulls api_key from .env GOLFLER_API_KEY            ← AC2/AC3 gap
    │     (not per-phone-number, shared single .env credential)
```

**After fix:**

```
Caller dials club IVR number
    │
    Twilio POST → /ivr/club-call
    │
    _get_registry_by_phone(to_number)
    │   SELECT FROM ivr_phone_registry WHERE phone_number = ?   ← unique index, sub-5ms (AC6)
    │       AND info["status"] IN ('number_registered', 'active')
    │
    row not found → returns _twiml_no_registry                  ← AC7 ✅
    │   <Say>We're sorry, this phone number is not set up...</Say>
    │   <Hangup/>
    │
    row found:
    │   api_key, username, password = row.get_credentials()     ← AC3 ✅ (decrypt at call time)
    │   These credentials are never written to disk, never returned to API consumers
    │
    golfler_from_course(club_id, course_id, api_key=api_key, ...) ← AC2 ✅
    │   Client bound to THIS club's POS credentials, not global .env
    │
    Bot pipeline runs with correct POS context
```

---

## API Response — Before and After

**Before (no credential fields):**
```json
{
  "id": 1,
  "phone_number": "+12125550100",
  "club_name": "Pine Valley Golf Club",
  "env_name": "CC17",
  "dc_base_url": "https://pinevalley.clubcaddie.com",
  "status": "number_registered"
}
```

**After (AC4 — last 4 chars of API key, no plaintext):**
```json
{
  "id": 1,
  "phone_number": "+12125550100",
  "club_name": "Pine Valley Golf Club",
  "env_name": "CC17",
  "dc_base_url": "https://pinevalley.clubcaddie.com",
  "status": "number_registered",
  "registered_at": "2026-06-13T10:00:00",
  "deactivated_at": null,
  "api_key_hint": "****a9f2"
}
```

**Write request (credential stored encrypted — plaintext only in transit over HTTPS):**
```json
{
  "phone_number": "+12125550100",
  "club_name": "Pine Valley Golf Club",
  "env_name": "CC17",
  "dc_base_url": "https://pinevalley.clubcaddie.com",
  "club_id": 42,
  "api_key": "sk-live-abc123a9f2",
  "admin_username": "pos_admin",
  "admin_password": "secure-password-123"
}
```

---

## Pyproject / Dependencies

The `cryptography` package (which provides `Fernet`) must be in `server/pyproject.toml`:

```toml
[project]
dependencies = [
    # ... existing ...
    "cryptography>=42.0.0",
]
```

Verify it is already present (Pipecat depends on it transitively). If not, add it.

---

## Implementation Checklist

| # | File | Change | AC |
|---|---|---|---|
| 1 | `server/config.py` | Add `REGISTRY_ENCRYPTION_KEY: str = ""` | AC3 |
| 2 | `server/.env.example` | Add `REGISTRY_ENCRYPTION_KEY=<generate with Fernet>` | AC3 |
| 3 | `server/services/registry_crypto.py` (new) | `encrypt_credential()`, `decrypt_credential()`, `mask_api_key()` | AC3, AC4 |
| 4 | `server/models/ivr_phone_registry.py` | Add `api_key_enc`, `admin_username_enc`, `admin_password_enc`, `deactivated_at` columns; `set_credentials()`, `get_credentials()`, `api_key_hint` property; unique index | AC2, AC3, AC4, AC6, AC9 |
| 5 | `server/alembic/versions/0002_registry_encrypted_credentials.py` (new) | Add 4 columns, replace index with unique | AC2, AC3, AC6 |
| 6 | `server/schemas.py` — `RegistryItem` | Add `deactivated_at`, `api_key_hint` fields; remove any credential exposure | AC4 |
| 7 | `server/schemas.py` — `CreateRegistryRequest` | Add `api_key`, `admin_username`, `admin_password` write-only fields | AC3 |
| 8 | `server/schemas.py` — `UpdateRegistryRequest` | Add optional `api_key`, `admin_username`, `admin_password` write-only fields | AC3 |
| 9 | `server/routers/admin_dashboard.py` — `POST /admin/registry` | Call `entry.set_credentials(...)` on create | AC3 |
| 10 | `server/routers/admin_dashboard.py` — `PUT /admin/registry/{id}` | Call `encrypt_credential()` on update; set `deactivated_at` on status change | AC3, AC9 |
| 11 | `server/routers/ivr_webhook.py:32-33` | Add `_twiml_no_registry` constant with proper apology message | AC7 |
| 12 | `server/routers/ivr_webhook.py:164-174` | Update `_get_registry_by_phone()` to accept `"active"` status + inline comment about unique index | AC6, AC7 |
| 13 | `server/routers/ivr_webhook.py:227-228` | Use `_twiml_no_registry` instead of `_twiml_error` | AC7 |
| 14 | `server/services/registry_cleanup_service.py` (new) | `scrub_expired_credentials()` — zero credentials after 90 days, flag after 365 days | AC9 |
| 15 | `server/main.py` | Add `_daily_cleanup_loop()` task in lifespan; startup one-shot call | AC9 |
| 16 | `server/pyproject.toml` | Verify `cryptography>=42.0.0` in dependencies | AC3 |

---

## Notes

- **Key rotation:** If `REGISTRY_ENCRYPTION_KEY` needs to be rotated, a one-off migration script must re-encrypt all non-empty `api_key_enc`, `admin_username_enc`, `admin_password_enc` values with the new key. This is not in scope for this story but should be tracked in a follow-up.
- **JSONB status vs. unique column:** Filtering on `info["status"]` is a JSONB path query that cannot use a B-tree index alone. A future clean-up story should promote `status` to its own `String` column with a proper index. For now, the unique index on `phone_number` guarantees the filter runs on at most 1 row, so 100ms (AC6) is met.
- **`.env.example` update is mandatory:** New developers cloning the repo must know to generate a `REGISTRY_ENCRYPTION_KEY` before creating any registry entries. The `.env.example` comment should include the generation command.
- **`deactivated_at` vs. `info["status"]`:** Credential scrubbing keys off `deactivated_at` (a real column, easy to query and index) rather than the JSONB status. When the admin panel deactivates a number, the endpoint must set `deactivated_at = datetime.utcnow()` — the schema update in item 10 enforces this.
- **`get_session_factory()` in cleanup service:** The cleanup service runs outside a web request context (background asyncio task), so it needs to construct its own `AsyncSession`. Ensure `get_session_factory()` is exported from `database.py`.
- **Credential scrubbing is irreversible:** Once `api_key_enc` is zeroed, the plaintext is gone. Before marking a number as inactive, the admin panel should warn: "Credentials will be permanently deleted after 90 days of inactivity."

---

## Full AC Compliance After Fix

| AC | Criterion | After Fix |
|---|---|---|
| AC1 | Registry is the Voice Agent's own database table | ✅ Already done — `ivr_phone_registry` in local PostgreSQL |
| AC2 | Each entry stores phone number, env identifier, POS URL, encrypted credentials, club identifier, active status, timestamps | ✅ Three new encrypted columns added + `deactivated_at` |
| AC3 | Credentials encrypted before storage. Plaintext never written to disk | ✅ `set_credentials()` encrypts with Fernet before DB write; `REGISTRY_ENCRYPTION_KEY` lives only in env |
| AC4 | Registry reads never return decrypted credentials. Only last 4 chars of API key shown | ✅ `api_key_hint` property masks; `RegistryItem` schema has no plaintext fields |
| AC5 | Two clubs on same POS → separate entries with different phone numbers | ✅ Already done by row-per-phone-number design |
| AC6 | Registry lookup under 100ms | ✅ Unique index on `phone_number` — O(1) lookup, JSONB recheck on 1 row is negligible |
| AC7 | No active entry → apology message + call ends | ✅ `_twiml_no_registry` returned with specific message + `<Hangup/>` |
| AC8 | Table created automatically on first startup | ✅ Already done via SQLAlchemy `create_all()` in lifespan |
| AC9 | Inactive 365+ days → eligible for cleanup; credentials scrubbed after 90 days | ✅ `scrub_expired_credentials()` runs daily via asyncio background task |
