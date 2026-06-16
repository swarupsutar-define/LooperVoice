# PRD: LooperVoice Backend — Multi-Tenant IVR Platform
## Product Requirements Document

**Version:** 1.0  
**Date:** 2026-05-15  
**Status:** Ready for Development  
**Audience:** Backend Engineers  

---

## Table of Contents

1. [Current State — What's Already Built](#1-current-state--whats-already-built)
2. [Problem Statement](#2-problem-statement)
3. [Goals](#3-goals)
4. [Architecture Target State](#4-architecture-target-state)
5. [Implementation Tasks](#5-implementation-tasks)
6. [Task Detail — Phase 1: Database & Models](#6-task-detail--phase-1-database--models)
7. [Task Detail — Phase 2: Provision API](#7-task-detail--phase-2-provision-api)
8. [Task Detail — Phase 3: Multi-Tenant Bot](#8-task-detail--phase-3-multi-tenant-bot)
9. [Task Detail — Phase 4: Call Logging](#9-task-detail--phase-4-call-logging)
10. [Task Detail — Phase 5: Billing](#10-task-detail--phase-5-billing)
11. [Non-Functional Requirements](#11-non-functional-requirements)
12. [Out of Scope](#12-out-of-scope)

---

## 1. Current State — What's Already Built

### Files

| File | What it does | Current Limitation |
|---|---|---|
| `bot.py` | Pipecat voice pipeline — STT→LLM→TTS, supports WebRTC/WebSocket/Daily transports | Hardcoded to one course ("Define Golf Course"), single transport at a time |
| `golfler_client.py` | Async HTTP client for Golfler POS API — login, customer search, booking CRUD | Uses global singleton, COURSE_ID and CLUB_ID hardcoded from `.env` |
| `tools.py` | 5 GPT-4o tool handlers wired to golfler_client | Uses global `golfler` singleton — not per-course |
| `.env` | Config for one deployment: one Twilio account, one course, one POS | Everything is one-size-fits-all, no multi-course support |

### What the current bot does well
- Full voice pipeline with VAD, STT (Deepgram), LLM (GPT-4o), TTS (OpenAI/Cartesia)
- 5 working tools: lookup_customer, get_available_slots, book_tee_time, cancel_booking, get_tee_schedule_info
- Twilio WebSocket transport already wired (`TwilioFrameSerializer`)
- WAV recording of calls
- Transcript logging to console

### What does NOT exist yet
- No REST API (no FastAPI app server exposing admin endpoints)
- No database (no PostgreSQL, no models)
- No multi-club/multi-course support — everything is one hardcoded course
- No Twilio number provisioning logic (buying/releasing numbers)
- No webhook endpoint for Twilio to call when a number rings (`/ivr/call/{course_id}`)
- No call log persistence (logs go to console only)
- No JWT auth for admin API
- No Stripe billing

---

## 2. Problem Statement

The current bot is a single-tenant, single-course deployment. To serve multiple clubs each with multiple courses, the platform needs to:

1. Know **which course** an incoming call is for (based on which number was dialed)
2. Load **that course's** POS credentials, name, and context from a database
3. Expose a **REST API** so the Angular POS can activate/deactivate IVR per course
4. **Automatically buy** a Twilio number when a course is activated and **release** it when deactivated
5. Log every call to a database for analytics

---

## 3. Goals

- One LooperVoice backend serves **all clubs and all courses** — no separate deployment per course
- Each course gets a **dedicated Twilio phone number** provisioned automatically via API
- The bot dynamically loads **course-specific context** at call time — system prompt, POS credentials, course name
- The Angular POS calls LooperVoice REST APIs to manage IVR activation — never touches Twilio directly
- All calls are logged to PostgreSQL

---

## 4. Architecture Target State

```
Angular POS
    │  REST API (JWT auth)
    ▼
FastAPI Admin Router  (/api/clubs, /api/courses, /api/ivr/*)
    │
    ├── ProvisionService → Twilio API (buy/release numbers)
    ├── BillingService   → Stripe API (subscriptions)
    └── PostgreSQL DB
          ├── clubs
          ├── courses
          ├── course_pos_config   ← POS credentials per course
          ├── ivr_numbers
          └── call_logs

Twilio (incoming call on course number)
    │  POST /ivr/call/{course_id}
    ▼
FastAPI IVR Router
    │
    ├── Load course context from DB (name, club, pos config)
    ├── Spin up Pipecat pipeline with course-specific:
    │     • system prompt (course name injected)
    │     • GolflerClient (course-specific POS credentials)
    │     • tools (bound to that GolflerClient instance)
    └── Return TwiML to redirect call to WebSocket bot endpoint
```

---

## 5. Implementation Tasks

Tasks are ordered by dependency. Each phase must be complete before the next begins.

| # | Task | Phase | Depends On |
|---|---|---|---|
| 1 | Set up FastAPI app + project structure | 1 | — |
| 2 | PostgreSQL models + Alembic migrations | 1 | 1 |
| 3 | Database connection + session management | 1 | 2 |
| 4 | Twilio provisioning service | 2 | 3 |
| 5 | Admin REST API — clubs & courses endpoints | 2 | 3 |
| 6 | Admin REST API — IVR activate/deactivate endpoints | 2 | 4, 5 |
| 7 | JWT auth middleware | 2 | 5 |
| 8 | Refactor GolflerClient to per-course instance | 3 | 3 |
| 9 | Refactor tools.py to accept GolflerClient instance | 3 | 8 |
| 10 | Dynamic system prompt with course context | 3 | 3 |
| 11 | Twilio webhook endpoint `/ivr/call/{course_id}` | 3 | 6, 8, 9, 10 |
| 12 | Call logging to DB | 4 | 11 |
| 13 | Stripe billing integration | 5 | 6 |

---

## 6. Task Detail — Phase 1: Database & Models

### Task 1 — FastAPI App + Project Structure

**Goal:** Set up the FastAPI application that will host both the admin REST API and the Twilio webhook endpoints.

**New file structure:**
```
server/
├── main.py                    # FastAPI app entry point
├── config.py                  # Settings (pydantic-settings, reads from .env)
├── database.py                # SQLAlchemy engine + session factory
├── models/
│   ├── __init__.py
│   ├── club.py
│   ├── course.py
│   ├── ivr_number.py
│   └── call_log.py
├── routers/
│   ├── __init__.py
│   ├── admin.py               # /api/clubs, /api/courses
│   ├── ivr_admin.py           # /api/courses/{id}/ivr/*
│   └── ivr_webhook.py         # /ivr/call/{course_id}  (Twilio webhook)
├── services/
│   ├── __init__.py
│   ├── provision_service.py   # Twilio number buy/release
│   └── billing_service.py     # Stripe subscriptions
├── bot.py                     # (existing — to be refactored)
├── golfler_client.py          # (existing — to be refactored)
└── tools.py                   # (existing — to be refactored)
```

**`main.py` responsibilities:**
- Create FastAPI app
- Mount `admin` router under `/api`
- Mount `ivr_admin` router under `/api`
- Mount `ivr_webhook` router under `/ivr`
- CORS config (allow Angular POS origin)
- Startup event: verify DB connection

**`config.py` — add new env vars:**
```
# New additions to .env
DATABASE_URL=postgresql+asyncpg://user:pass@localhost/loopervoice
TWILIO_ACCOUNT_SID=...
TWILIO_AUTH_TOKEN=...
JWT_SECRET=...                  # shared secret with Angular POS
STRIPE_SECRET_KEY=...
BOT_WEBHOOK_BASE_URL=https://bot.loopervoice.com  # base for /ivr/call/{course_id}
```

---

### Task 2 — PostgreSQL Models

**Goal:** Define all SQLAlchemy ORM models matching the schema in `IVR_AUTOPROVISION_ARCHITECTURE.md`.

**`models/club.py`:**
```python
class Club(Base):
    __tablename__ = "clubs"
    id                 = Column(UUID, primary_key=True, default=uuid4)
    name               = Column(String(255), nullable=False)
    slug               = Column(String(100), unique=True, nullable=False)
    country            = Column(String(2), default="US")
    stripe_customer_id = Column(String(100))
    billing_email      = Column(String(255))
    created_at         = Column(DateTime, default=func.now())
    courses            = relationship("Course", back_populates="club")
```

**`models/course.py`:**
```python
class Course(Base):
    __tablename__ = "courses"
    id              = Column(UUID, primary_key=True, default=uuid4)
    club_id         = Column(UUID, ForeignKey("clubs.id"), nullable=False)
    name            = Column(String(255), nullable=False)
    city            = Column(String(100))
    state           = Column(String(2))
    zip_code        = Column(String(10))
    area_code       = Column(String(3))
    timezone        = Column(String(50), default="America/New_York")
    ivr_enabled     = Column(Boolean, default=False)
    # POS credentials — stored per course
    pos_base_url    = Column(String(255))   # e.g. http://localhost:49521
    pos_api_key     = Column(String(255))
    pos_username    = Column(String(100))
    pos_password    = Column(String(255))
    pos_course_id   = Column(Integer)
    pos_club_id     = Column(Integer)
    pos_web_api_url = Column(String(255))   # GolferWebAPI base URL
    club            = relationship("Club", back_populates="courses")
    ivr_numbers     = relationship("IvrNumber", back_populates="course")
```

**`models/ivr_number.py`:**
```python
class IvrNumber(Base):
    __tablename__ = "ivr_numbers"
    id                     = Column(UUID, primary_key=True, default=uuid4)
    course_id              = Column(UUID, ForeignKey("courses.id"), nullable=False)
    phone_number           = Column(String(20), nullable=False)   # "+19105550217"
    twilio_sid             = Column(String(50), unique=True, nullable=False)
    status                 = Column(String(20), default="active")  # active | released
    stripe_subscription_id = Column(String(100))
    activated_at           = Column(DateTime, default=func.now())
    released_at            = Column(DateTime)
    course                 = relationship("Course", back_populates="ivr_numbers")
```

**`models/call_log.py`:**
```python
class CallLog(Base):
    __tablename__ = "call_logs"
    id              = Column(UUID, primary_key=True, default=uuid4)
    course_id       = Column(UUID, ForeignKey("courses.id"), nullable=False)
    ivr_number_id   = Column(UUID, ForeignKey("ivr_numbers.id"))
    twilio_call_sid = Column(String(50), unique=True)
    caller_number   = Column(String(20))   # masked: last 4 only
    duration_secs   = Column(Integer)
    status          = Column(String(30))   # completed | no-answer | busy | failed
    recording_url   = Column(Text)
    started_at      = Column(DateTime)
    ended_at        = Column(DateTime)
```

---

### Task 3 — Database Connection

**Goal:** Async SQLAlchemy engine + session factory + dependency injection for FastAPI.

**`database.py`:**
```python
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker

engine = create_async_engine(settings.DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(engine, expire_on_commit=False)

async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        yield session
```

Use `get_db` as a FastAPI dependency in all routers.

Also set up **Alembic** for migrations:
- `alembic init alembic`
- Configure `alembic.ini` with `DATABASE_URL`
- Write initial migration creating all 4 tables

---

## 7. Task Detail — Phase 2: Provision API

### Task 4 — Twilio Provisioning Service

**Goal:** Service class that wraps all Twilio API calls needed for IVR number lifecycle.

**`services/provision_service.py`:**

```python
class ProvisionService:

    def search_numbers(self, area_code: str, count: int = 5) -> list[dict]:
        """
        Twilio: GET /AvailablePhoneNumbers/US/Local.json
        Params: AreaCode, VoiceEnabled=true, ExcludeAllAddressRequired=true, Limit
        Returns: list of { phone_number, friendly_number, locality, region }
        """

    def provision_number(self, course_id: str, phone_number: str) -> dict:
        """
        Twilio: POST /IncomingPhoneNumbers.json
        Params: PhoneNumber, VoiceUrl=/ivr/call/{course_id}, VoiceMethod=POST,
                StatusCallback=/ivr/status/{course_id}, FriendlyName
        Returns: { phone_number, twilio_sid }
        Raises: ProvisioningError on Twilio error 21422 (number taken), 21421 (invalid)
        """

    def release_number(self, twilio_sid: str) -> None:
        """
        Twilio: DELETE /IncomingPhoneNumbers/{twilio_sid}.json
        """

    def update_webhook(self, twilio_sid: str, course_id: str) -> None:
        """
        Twilio: POST /IncomingPhoneNumbers/{twilio_sid}.json
        Params: VoiceUrl updated with new course_id
        """
```

**Error handling:**
- Wrap all calls in `try/except TwilioRestException`
- Re-raise as typed `ProvisioningError` with `error_code` field
- Log every Twilio API call with its parameters

---

### Task 5 — Admin REST API: Clubs & Courses

**Goal:** Basic CRUD endpoints for the Angular POS to read club/course data.

**Router: `routers/admin.py`**

```
GET  /api/clubs/{club_id}/courses
     → Returns all courses with ivr_enabled, ivr number if active, calls_last_30_days
     → Requires JWT auth

POST /api/clubs
     → Create club (called during POS onboarding)
     → Body: { name, slug, billing_email, country }

POST /api/clubs/{club_id}/courses
     → Create a course under a club
     → Body: { name, city, state, zip_code, area_code, timezone,
               pos_base_url, pos_api_key, pos_username, pos_password,
               pos_course_id, pos_club_id, pos_web_api_url }
```

---

### Task 6 — Admin REST API: IVR Activate / Deactivate

**Goal:** The core endpoints the Angular POS calls to manage IVR per course.

**Router: `routers/ivr_admin.py`**

```
GET    /api/courses/{course_id}/ivr/available-numbers
       → Calls ProvisionService.search_numbers(course.area_code)
       → Returns list of available Twilio numbers
       → Error if no numbers: suggest alternate area codes

POST   /api/courses/{course_id}/ivr/billing-preview
       → Body: { phone_number }
       → Returns: { monthly_cost, prorated_charge, card_last4, next_billing_date }

POST   /api/courses/{course_id}/ivr/activate
       → Body: { phone_number, confirmed_billing: true }
       → Steps:
         1. Validate course belongs to authenticated club
         2. Check no active IvrNumber already exists for this course
         3. Call ProvisionService.provision_number(course_id, phone_number)
         4. Create IvrNumber record in DB (status=active)
         5. Set course.ivr_enabled = True
         6. Create Stripe subscription (Task 13)
         7. Return { status, phone_number, friendly_number, activated_at, monthly_cost }
       → Errors: 409 already_active, 503 number_taken, 402 payment_required

DELETE /api/courses/{course_id}/ivr/deactivate
       → Steps:
         1. Load active IvrNumber for course
         2. Call ProvisionService.release_number(twilio_sid)
         3. Set IvrNumber.status = released, released_at = now()
         4. Set course.ivr_enabled = False
         5. Cancel Stripe subscription at period end (Task 13)
         6. Return { status: released, service_end_date }
```

**Transactionality:** Wrap steps 3+4 in a try/finally — if Twilio succeeds but DB write fails, attempt to release the number to avoid orphaned paid numbers.

---

### Task 7 — JWT Auth Middleware

**Goal:** Validate JWT tokens from the Angular POS on all `/api/*` routes.

**`middleware/auth.py`:**
```python
async def get_current_club(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db)
) -> Club:
    try:
        payload = jwt.decode(token, settings.JWT_SECRET, algorithms=["HS256"])
        club_id = payload.get("club_id")
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid token")

    club = await db.get(Club, club_id)
    if not club:
        raise HTTPException(status_code=404, detail="Club not found")
    return club
```

- All admin router endpoints use `club: Club = Depends(get_current_club)`
- Course ownership is validated: `if course.club_id != club.id: raise 403`
- IVR webhook endpoints (`/ivr/*`) are **not** JWT-protected — they use Twilio signature validation instead

---

## 8. Task Detail — Phase 3: Multi-Tenant Bot

### Task 8 — Refactor GolflerClient to Per-Course Instance

**Goal:** Remove the global singleton `golfler = GolflerClient()` from `golfler_client.py`. Instead, instantiate a `GolflerClient` per call, using credentials loaded from the course's DB record.

**Change in `golfler_client.py`:**

```python
# BEFORE (remove this):
golfler = GolflerClient()   # global singleton using .env

# AFTER — GolflerClient takes credentials as constructor args:
class GolflerClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        username: str,
        password: str,
        course_id: int,
        club_id: int,
        web_api_base: str = "",
    ):
        self.base_url = base_url
        self.api_key = api_key
        # ... store all args
        self._token = None
        self._client = httpx.AsyncClient(timeout=10.0)
```

The rest of the methods (`login`, `search_customer`, `create_booking`, etc.) remain the same — they just use `self.base_url`, `self.api_key`, etc. instead of module-level constants.

**Backward compatibility for existing single-course .env setup:**  
Add a factory function:
```python
def golfler_from_env() -> GolflerClient:
    """Create a GolflerClient from environment variables (for local dev/testing)."""
    return GolflerClient(
        base_url=os.getenv("GOLFLER_BASE_URL"),
        api_key=os.getenv("GOLFLER_API_KEY"),
        username=os.getenv("GOLFLER_ADMIN_USERNAME"),
        password=os.getenv("GOLFLER_ADMIN_PASSWORD"),
        course_id=int(os.getenv("GOLFLER_COURSE_ID", "0")),
        club_id=int(os.getenv("GOLFLER_CLUB_ID", "0")),
        web_api_base=os.getenv("GOLFER_WEB_API_BASE", ""),
    )
```

---

### Task 9 — Refactor tools.py to Accept GolflerClient Instance

**Goal:** Remove `from golfler_client import golfler` (global import). Instead, all tool handlers accept a `GolflerClient` as a parameter.

**Change pattern:**

```python
# BEFORE:
from golfler_client import golfler
async def handle_lookup_customer(search_text: str) -> str:
    customers = await golfler.search_customer(search_text)

# AFTER — pass client explicitly:
async def handle_lookup_customer(client: GolflerClient, search_text: str) -> str:
    customers = await client.search_customer(search_text)
```

**`register_tools()` change:**

```python
# BEFORE:
def register_tools(llm) -> None:
    for name, handler in FUNCTION_HANDLERS.items():
        llm.register_function(name, handler)

# AFTER — bind client to each handler using functools.partial:
def register_tools(llm, client: GolflerClient) -> None:
    for name, raw_handler in FUNCTION_HANDLERS.items():
        bound = make_bound_handler(raw_handler, client)
        llm.register_function(name, bound)
```

This keeps `tools.py` fully stateless — each call creates fresh handlers bound to that call's `GolflerClient`.

---

### Task 10 — Dynamic System Prompt with Course Context

**Goal:** Replace the hardcoded `"Define Golf Course"` in `SYSTEM_PROMPT` with the actual course name loaded from DB.

**Change in `bot.py`:**

```python
# BEFORE:
SYSTEM_PROMPT = """You are a friendly golf course assistant for Define Golf Course..."""

# AFTER — accept course context as a parameter to run_bot():
BASE_SYSTEM_PROMPT = """You are a friendly golf course assistant for {course_name} at {club_name}. \
You help callers book tee times, cancel bookings, and answer questions about the course.
...
Today's date is {today}.
"""

async def run_bot(transport, audio_sample_rate, course_context: dict):
    today = datetime.date.today().strftime("%A, %B %d, %Y")
    system_prompt = BASE_SYSTEM_PROMPT.format(
        course_name=course_context["course_name"],
        club_name=course_context["club_name"],
        today=today,
    )
    # ... rest of pipeline setup
```

**`course_context` dict shape:**
```python
{
    "course_name": "North Course",
    "club_name": "Pinehurst Golf & CC",
    "timezone": "America/New_York",
}
```

---

### Task 11 — Twilio Webhook Endpoint `/ivr/call/{course_id}`

**Goal:** The endpoint Twilio calls when a golfer dials a course's IVR number. It validates the Twilio signature, loads course context from DB, spins up the bot for that course.

**Router: `routers/ivr_webhook.py`**

```
POST /ivr/call/{course_id}
```

**Flow:**
1. Validate `X-Twilio-Signature` header — return 403 if invalid
2. Load `Course` from DB by `course_id` — return 404 TwiML if not found or `ivr_enabled=False`
3. Build `course_context` dict from course + club data
4. Build `GolflerClient` from `course.pos_*` fields
5. Generate a WebSocket session URL for this call
6. Return TwiML `<Connect><Stream>` pointing to the bot WebSocket endpoint

**TwiML response format:**
```xml
<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Connect>
    <Stream url="wss://bot.loopervoice.com/ws/call/{course_id}/{call_sid}">
      <Parameter name="course_id" value="{course_id}" />
    </Stream>
  </Connect>
</Response>
```

**WebSocket bot endpoint:**
```
GET /ws/call/{course_id}/{call_sid}
```
- Upgrades to WebSocket
- Loads course context + builds GolflerClient from DB
- Calls `run_bot(websocket_transport, 8000, course_context, golfler_client)`

---

## 9. Task Detail — Phase 4: Call Logging

### Task 12 — Call Logging to DB

**Goal:** Every call is logged to `call_logs` table.

**Two logging points:**

**On call start** (in `/ivr/call/{course_id}`):
```python
log = CallLog(
    course_id=course_id,
    ivr_number_id=ivr_number.id,
    twilio_call_sid=form_data["CallSid"],
    caller_number=form_data["From"][-4:],  # store last 4 only (PII)
    status="in-progress",
    started_at=datetime.utcnow(),
)
db.add(log)
await db.commit()
```

**On call end** via `POST /ivr/status/{course_id}` (Twilio status callback):
```python
log = await db.scalar(
    select(CallLog).where(CallLog.twilio_call_sid == form_data["CallSid"])
)
log.status = form_data["CallStatus"]
log.duration_secs = int(form_data.get("CallDuration", 0))
log.ended_at = datetime.utcnow()
await db.commit()
```

**Also add to `GET /api/clubs/{club_id}/courses` response:**
```python
calls_last_30_days = await db.scalar(
    select(func.count(CallLog.id))
    .where(CallLog.course_id == course.id)
    .where(CallLog.started_at >= datetime.utcnow() - timedelta(days=30))
)
```

---

## 10. Task Detail — Phase 5: Billing

### Task 13 — Stripe Billing Integration

**Goal:** Create and cancel Stripe subscriptions when IVR is activated/deactivated per course.

**`services/billing_service.py`:**

```python
class BillingService:

    def get_or_create_customer(self, club: Club) -> str:
        """
        If club.stripe_customer_id exists, return it.
        Else: stripe.Customer.create(email=club.billing_email, name=club.name)
        Store result in club.stripe_customer_id.
        Returns stripe_customer_id.
        Stripe docs: https://stripe.com/docs/api/customers/create
        """

    def create_subscription(self, stripe_customer_id: str, course_name: str) -> dict:
        """
        stripe.Subscription.create(
            customer=stripe_customer_id,
            items=[{ price: LOOPERVOICE_PRICE_ID }],
            payment_behavior="default_incomplete",
            metadata={ course_name: course_name }
        )
        Returns { subscription_id, prorated_charge, next_billing_date }
        Stripe docs: https://stripe.com/docs/api/subscriptions/create
        """

    def cancel_subscription(self, subscription_id: str) -> str:
        """
        stripe.Subscription.modify(subscription_id, cancel_at_period_end=True)
        Returns service_end_date (period end timestamp).
        Stripe docs: https://stripe.com/docs/api/subscriptions/update
        """

    def get_billing_preview(self, stripe_customer_id: str) -> dict:
        """
        Returns card_last4, card_brand, prorated_charge for current month.
        Uses stripe.Customer.retrieve + stripe.PaymentMethod.list
        """
```

**New `.env` vars:**
```
STRIPE_SECRET_KEY=sk_live_...
LOOPERVOICE_PRICE_ID=price_...   # pre-created in Stripe dashboard: $29/month
```

---

## 11. Non-Functional Requirements

| Requirement | Target |
|---|---|
| Twilio webhook response time | Under 1s (Twilio will retry if no response in 15s) |
| DB query on incoming call | Under 50ms — course context is small, indexed by course_id |
| Bot startup per call | Under 3s from webhook to first audio byte |
| Concurrent calls | 100+ simultaneous calls (stateless bot per call, no shared state) |
| Twilio signature validation | Required on ALL `/ivr/*` webhook endpoints |
| JWT validation | Required on ALL `/api/*` admin endpoints |
| POS credentials at rest | Stored in DB — consider encryption for `pos_password` column |

---

## 12. Out of Scope

- Frontend / Angular POS UI (separate PRD: `PRD_ANGULAR_POS_LOOPERVOICE.md`)
- SMS / messaging features (voice only)
- Outbound calling
- Call recording retrieval API
- Admin portal for LooperVoice staff (internal tooling)
- ClubCaddie-specific OAuth integration (use JWT for now)
- Toll-free number support (local numbers only)
- Non-US phone numbers (US only for initial release)
