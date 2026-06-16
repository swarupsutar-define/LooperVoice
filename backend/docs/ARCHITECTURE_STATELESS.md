# LooperVoice — Stateless Architecture
## All Persistent Data in Golfler POS (SQL Server)

**Goal:** Remove the Python-side PostgreSQL database entirely. Python becomes a stateless service — it owns Twilio communication and the Pipecat voice pipeline, but stores nothing. All IVR configuration lives in the existing Golfler POS SQL Server database (`golfler_asp_2`).

---

## 1. Guiding Principles

| Principle | Detail |
|---|---|
| No Python DB | PostgreSQL (`loopervoice`) is dropped. Python has zero persistent state. |
| Reuse POS tables | Use `GF_CourseInfo`, `GF_Courses`, `GF_Settings`, `GF_WebHooks` before creating anything new. |
| One new table only | `GF_IVRConfig` for Twilio phone number + SID per club. Everything else fits existing tables. |
| Angular unchanged | Angular service (`looper-voice.service.ts`) still calls Python. Python is the single backend for Angular. |
| Python calls POS API | Instead of querying its own DB, Python calls new POS HTTP endpoints to read/write config. |

---

## 2. Data Mapping — Where Everything Lives

### 2.1 What Already Exists in POS (No Changes Needed)

| Data | POS Table | Column | Notes |
|---|---|---|---|
| Club identity | `GF_Courses` | `ID` | This IS `pos_club_id` (e.g. 103273) |
| Club name | `GF_Courses` | `Name` | |
| Course identity | `GF_CourseInfo` | `ID` | This IS `pos_course_id` (e.g. 103274) |
| Course name | `GF_CourseInfo` | `COURSE_NAME` | |
| Timezone | `GF_CourseInfo` | `TimeZoneId` | Already stored — no duplication |
| Area code hint | `GF_CourseInfo` | `ZIPCODE` | First 3 characters used for Twilio number search |
| POS credentials | `GF_CourseInfo` + internal | — | Golfler already knows its own login credentials |

### 2.2 Using GF_Settings for IVR Toggle (Per Course)

`GF_Settings` is a key-value store with an optional `CourseID` column — perfect for per-course IVR flags.

**IVR_Enabled row per course:**

| Column | Value |
|---|---|
| `Name` | `IVR_Enabled` |
| `Value` | `true` or `false` |
| `CourseID` | `103274` (the Golfler course ID) |
| `IsActive` | `1` |
| `Status` | `A` |

**SQL to enable a course:**
```sql
-- Enable
IF EXISTS (SELECT 1 FROM GF_Settings WHERE Name='IVR_Enabled' AND CourseID=103274)
    UPDATE GF_Settings SET Value='true', ModifyDate=GETDATE() WHERE Name='IVR_Enabled' AND CourseID=103274
ELSE
    INSERT INTO GF_Settings (Name, Value, CourseID, IsActive, Status, CreatedDate)
    VALUES ('IVR_Enabled', 'true', 103274, 1, 'A', GETDATE())

-- Disable
UPDATE GF_Settings SET Value='false', ModifyDate=GETDATE()
WHERE Name='IVR_Enabled' AND CourseID=103274
```

**Query enabled courses for a club:**
```sql
SELECT ci.ID, ci.COURSE_NAME, ci.TimeZoneId, s.Value as IVR_Enabled
FROM GF_CourseInfo ci
LEFT JOIN GF_Settings s ON s.CourseID = ci.ID AND s.Name = 'IVR_Enabled'
WHERE ci.ClubHouseID = 103273   -- or however courses link to clubs
AND s.Value = 'true'
```

### 2.3 Using GF_WebHooks for Twilio Webhook URL (Per Club)

`GF_WebHooks` has `ClubId`, `Type`, and `URL` — store the Twilio voice webhook here.

| Column | Value |
|---|---|
| `ClubId` | `103273` |
| `Type` | `IVR_VOICE` |
| `URL` | `https://rectify-flatware-oval.ngrok-free.dev/ivr/club-call` |
| `IsDeleted` | `0` |

When ngrok URL changes or production domain is set, update this row — no Python restart needed.

### 2.4 New Table: GF_IVRConfig (One Row Per Club)

This is the **only new table** needed. It holds the Twilio phone number and SID assigned to a club.

```sql
CREATE TABLE GF_IVRConfig (
    Id                   bigint          PRIMARY KEY IDENTITY(1,1),
    ClubId               bigint          NOT NULL,        -- FK → GF_Courses.ID
    PhoneNumber          varchar(20)     NOT NULL,        -- e.g. +16203178986
    FriendlyNumber       varchar(20)     NULL,            -- e.g. (620) 317-8986
    TwilioSid            varchar(50)     NULL,            -- PNc555a97045588c0d...
    Status               varchar(20)     NOT NULL DEFAULT 'active',  -- active | released
    StripeSubscriptionId varchar(100)    NULL,
    ActivatedAt          datetime        NOT NULL DEFAULT GETDATE(),
    ReleasedAt           datetime        NULL,
    CreatedAt            datetime        NOT NULL DEFAULT GETDATE(),
    UpdatedAt            datetime        NOT NULL DEFAULT GETDATE(),
    IsDeleted            bit             NOT NULL DEFAULT 0
)

CREATE UNIQUE INDEX UX_GF_IVRConfig_ClubId
    ON GF_IVRConfig (ClubId) WHERE IsDeleted = 0

CREATE UNIQUE INDEX UX_GF_IVRConfig_PhoneNumber
    ON GF_IVRConfig (PhoneNumber) WHERE IsDeleted = 0
```

### 2.5 Optional New Table: GF_IVRCallLog

For call analytics. Can be deferred — add later if needed.

```sql
CREATE TABLE GF_IVRCallLog (
    Id             bigint      PRIMARY KEY IDENTITY(1,1),
    ClubId         bigint      NOT NULL,        -- FK → GF_Courses.ID
    CourseId       bigint      NOT NULL,        -- FK → GF_CourseInfo.ID
    TwilioCallSid  varchar(50) NULL UNIQUE,
    CallerNumber   varchar(10) NULL,            -- last 4 digits only (PII)
    DurationSecs   int         NULL,
    Status         varchar(30) NULL,            -- completed | failed | no-answer | busy
    StartedAt      datetime    NULL,
    EndedAt        datetime    NULL,
    CreatedAt      datetime    NOT NULL DEFAULT GETDATE()
)
```

---

## 3. New POS API Endpoints (ASP.NET — golfler_asp_2)

Python replaces all its DB queries with calls to these endpoints. Angular can also call some directly.

### 3.1 Endpoints Called by Python (Internal)

#### GET `/api/ivr/club-by-phone?phone=+16203178986`
Called on every inbound Twilio call to identify the club and get its enabled courses.

**Response:**
```json
{
  "club_id": 103273,
  "club_name": "Define",
  "webhook_url": "https://rectify-flatware-oval.ngrok-free.dev/ivr/club-call",
  "courses": [
    { "course_id": 103274, "course_name": "Define Course 1", "ivr_enabled": true, "timezone": "America/New_York" },
    { "course_id": 103275, "course_name": "Define Course 2", "ivr_enabled": false, "timezone": "America/New_York" },
    { "course_id": 103509, "course_name": "Define Course 3", "ivr_enabled": true, "timezone": "America/New_York" }
  ]
}
```

**SQL behind it:**
```sql
SELECT
    c.ID          AS club_id,
    c.Name        AS club_name,
    wh.URL        AS webhook_url,
    ci.ID         AS course_id,
    ci.COURSE_NAME,
    ci.TimeZoneId,
    ISNULL(s.Value, 'false') AS ivr_enabled
FROM GF_IVRConfig cfg
JOIN GF_Courses c       ON c.ID = cfg.ClubId
JOIN GF_CourseInfo ci   ON ci.ClubHouseID = c.ID
LEFT JOIN GF_Settings s ON s.CourseID = ci.ID AND s.Name = 'IVR_Enabled'
LEFT JOIN GF_WebHooks wh ON wh.ClubId = c.ID AND wh.Type = 'IVR_VOICE' AND wh.IsDeleted = 0
WHERE cfg.PhoneNumber = @phone AND cfg.IsDeleted = 0
```

#### POST `/api/ivr/config`
Called by Python after successfully buying a Twilio number (activate flow).

**Request body:**
```json
{
  "club_id": 103273,
  "phone_number": "+16203178986",
  "friendly_number": "(620) 317-8986",
  "twilio_sid": "PNc555a97045588c0d065016416425cc3f",
  "webhook_url": "https://rectify-flatware-oval.ngrok-free.dev/ivr/club-call"
}
```

Inserts into `GF_IVRConfig` and upserts into `GF_WebHooks`.

#### DELETE `/api/ivr/config/{clubId}`
Called by Python when deactivating. Sets `GF_IVRConfig.Status='released'`, `ReleasedAt=NOW()`, `IsDeleted=1`.

#### POST `/api/ivr/call-log`
Called by Python at end of each call to record analytics.

**Request body:**
```json
{
  "club_id": 103273,
  "course_id": 103274,
  "twilio_call_sid": "CAxxxx",
  "caller_number": "7890",
  "duration_secs": 142,
  "status": "completed",
  "started_at": "2026-05-16T10:00:00Z",
  "ended_at": "2026-05-16T10:02:22Z"
}
```

### 3.2 Endpoints Called by Angular (via Python proxy or directly)

These replace what Python's `pos_api.py` currently handles with its own DB.

#### GET `/api/ivr/status?courseId=103274`
Returns IVR status for the Angular UI.

**Response:**
```json
{
  "configured": true,
  "ivr_enabled": true,
  "phone_number": "+16203178986",
  "friendly_number": "(620) 317-8986",
  "club_id": 103273,
  "club_name": "Define",
  "enabled_courses": [
    { "pos_course_id": 103274, "course_name": "Define Course 1", "ivr_enabled": true },
    { "pos_course_id": 103275, "course_name": "Define Course 2", "ivr_enabled": false }
  ]
}
```

#### POST `/api/ivr/toggle-course`
Upserts `GF_Settings` row.

**Request body:**
```json
{ "pos_course_id": 103274, "enabled": true }
```

#### GET `/api/ivr/club-courses?clubId=103273`
Called by Python during the activate flow to get all courses in the club so Angular can show the course-selection checklist on the billing screen.

**Response:**
```json
{
  "club_id": 103273,
  "club_name": "Define",
  "courses": [
    { "pos_course_id": 103274, "course_name": "Define Course 1", "ivr_enabled": false },
    { "pos_course_id": 103275, "course_name": "Define Course 2", "ivr_enabled": false },
    { "pos_course_id": 103509, "course_name": "Define Course 3", "ivr_enabled": false }
  ]
}
```

**SQL behind it:**
```sql
SELECT
    c.ID        AS club_id,
    c.Name      AS club_name,
    ci.ID       AS pos_course_id,
    ci.COURSE_NAME,
    ISNULL(s.Value, 'false') AS ivr_enabled
FROM GF_Courses c
JOIN GF_CourseInfo ci   ON ci.ClubHouseID = c.ID
LEFT JOIN GF_Settings s ON s.CourseID = ci.ID AND s.Name = 'IVR_Enabled'
WHERE c.ID = @clubId
```

#### DELETE `/api/ivr/deactivate?clubId=103273`
Called by Python after releasing the Twilio number. Cleans up POS state:
- Sets `GF_IVRConfig.IsDeleted = 1`, `ReleasedAt = NOW()` for this club
- Sets `GF_Settings.Value = 'false'` for all `IVR_Enabled` rows belonging to the club's courses
- Sets `GF_WebHooks.IsDeleted = 1` for `Type = 'IVR_VOICE'` rows for this club

**Request body:**
```json
{ "club_id": 103273 }
```

**Response:**
```json
{ "success": true, "message": "IVR deactivated for club 103273" }
```

---

## 4. Python Changes — Removing the DB Layer

### 4.1 New POS API Client

Add `pos_client.py` — a lightweight HTTP client Python uses to read/write POS:

```python
# server/pos_client.py
import httpx
from config import settings

class PosApiClient:
    def __init__(self):
        self._client = httpx.AsyncClient(
            base_url=settings.POS_API_BASE_URL,   # e.g. http://localhost:5000
            timeout=10.0
        )

    async def get_club_by_phone(self, phone: str) -> dict:
        r = await self._client.get("/api/ivr/club-by-phone", params={"phone": phone})
        r.raise_for_status()
        return r.json()

    async def save_ivr_config(self, club_id: int, phone: str, friendly: str, sid: str, webhook_url: str):
        await self._client.post("/api/ivr/config", json={
            "club_id": club_id, "phone_number": phone,
            "friendly_number": friendly, "twilio_sid": sid,
            "webhook_url": webhook_url,
        })

    async def toggle_course(self, course_id: int, enabled: bool):
        await self._client.post("/api/ivr/toggle-course", json={
            "pos_course_id": course_id, "enabled": enabled
        })

    async def get_ivr_status(self, course_id: int) -> dict:
        r = await self._client.get("/api/ivr/status", params={"courseId": course_id})
        r.raise_for_status()
        return r.json()

    async def log_call(self, **kwargs):
        await self._client.post("/api/ivr/call-log", json=kwargs)
```

### 4.2 New .env Variables

```env
# Add — POS API base URL (replaces DATABASE_URL)
POS_API_BASE_URL=http://localhost:5000

# Remove — no longer needed
# DATABASE_URL=postgresql+asyncpg://...
```

### 4.3 Files Removed from Python

| File | Why removed |
|---|---|
| `database.py` | No DB engine needed |
| `models/club.py` | Data lives in `GF_Courses` |
| `models/course.py` | Data lives in `GF_CourseInfo` + `GF_Settings` |
| `models/ivr_number.py` | Data lives in `GF_IVRConfig` |
| `models/call_log.py` | Data lives in `GF_IVRCallLog` |
| `alembic/` | No migrations needed |
| `alembic.ini` | No migrations needed |

### 4.4 Files Changed in Python

| File | Change |
|---|---|
| `routers/pos_api.py` | Replace all `db: AsyncSession` DB queries with `PosApiClient` calls |
| `routers/ivr_webhook.py` | Replace DB lookups with `pos_client.get_club_by_phone(to_number)` |
| `main.py` | Remove DB lifespan check, remove `ivr_admin_router` |
| `config.py` | Replace `DATABASE_URL` with `POS_API_BASE_URL` |
| `golfler_client.py` | `golfler_from_course()` now takes a plain dict instead of ORM object |

---

## 5. Call Flow — After Migration

### 5.1 Inbound Call (Twilio → Python → Pipecat)

```
Caller dials +16203178986
    │
    ▼
Twilio POST /ivr/club-call (Python)
    │
    ▼
PosApiClient.get_club_by_phone("+16203178986")
    │  → GET http://localhost:5000/api/ivr/club-by-phone?phone=+16203178986
    │  ← { club_id: 103273, courses: [{id:103274, enabled:true}, {id:103509, enabled:true}] }
    │
    ▼
2 enabled courses → TwiML <Gather> "Press 1 for Course 1, Press 2 for Course 3"
    │
    ▼
Caller presses digit → /ivr/club-select/{club_id}
    │
    ▼
TwiML <Connect><Stream wss=".../ivr/ws/103274/{call_sid}">
    │
    ▼
WebSocket /ivr/ws/103274/{call_sid} (Python Pipecat bot)
    │
    ├── Golfler login (credentials from GF_CourseInfo via POS API or env fallback)
    ├── Deepgram STT → GPT-4o → OpenAI TTS
    └── Tools: lookup_customer, get_available_slots, book_tee_time, cancel_booking
            (all call Golfler POS API directly — no Python DB needed)
```

### 5.2 Angular IVR Setup Flow

```
Angular opens LooperVoice panel
    │
    ▼
Python GET /api/pos/ivr-status?pos_course_id=103274
    │  → PosApiClient.get_ivr_status(103274)
    │  → GET http://localhost:5000/api/ivr/status?courseId=103274
    │
    ▼ (not configured yet)
User clicks "SET UP IVR"
    │
    ▼
Python GET /api/pos/available-numbers  (calls Twilio API — no DB needed)
    │
    ▼
User selects number, confirms
    │
    ▼
Python POST /api/pos/activate
    │  → Twilio: buy +16203178986 → get SID
    │  → PosApiClient.save_ivr_config(103273, "+16203178986", ..., sid)
    │  → PosApiClient.toggle_course(103274, enabled=True)  ← GF_Settings upsert
    │  → PosApiClient.toggle_course(103509, enabled=True)
    │
    ▼
Angular shows success — number is live
```

---

## 6. Summary — What Each System Owns

| Responsibility | Owner After Migration |
|---|---|
| Club + Course master data | Golfler POS (`GF_Courses`, `GF_CourseInfo`) |
| IVR enabled toggle per course | Golfler POS (`GF_Settings`, Name=`IVR_Enabled`) |
| Twilio phone number + SID | Golfler POS (`GF_IVRConfig`) — new table |
| Twilio webhook URL | Golfler POS (`GF_WebHooks`, Type=`IVR_VOICE`) |
| Call logs / analytics | Golfler POS (`GF_IVRCallLog`) — new table (optional) |
| Twilio operations (buy/release number, update webhook) | Python (stateless) |
| Voice bot pipeline (Pipecat, STT, LLM, TTS) | Python (stateless) |
| Booking / customer lookup | Golfler POS API (called by Python tools) |
| Angular IVR UI | Angular → calls Python → Python calls POS API |

---

## 7. Migration Steps

### Step 1 — POS DB (SQL Server)
1. Run `CREATE TABLE GF_IVRConfig` script (Section 2.4)
2. Run `CREATE TABLE GF_IVRCallLog` script (Section 2.5) — optional
3. Migrate existing data:
   ```sql
   -- Move existing phone number to GF_IVRConfig
   INSERT INTO GF_IVRConfig (ClubId, PhoneNumber, FriendlyNumber, TwilioSid, Status)
   VALUES (103273, '+16203178986', '(620) 317-8986', 'PNc555a97045588c0d065016416425cc3f', 'active')

   -- Move IVR_Enabled flags to GF_Settings
   INSERT INTO GF_Settings (Name, Value, CourseID, IsActive, Status, CreatedDate)
   VALUES ('IVR_Enabled', 'true', 103509, 1, 'A', GETDATE())
   -- (103274 and 103275 are currently false — no row needed or insert with Value='false')

   -- Move webhook URL to GF_WebHooks
   INSERT INTO GF_WebHooks (ClubId, Type, URL, IsDeleted, CreatedAt, UpdatedAt)
   VALUES (103273, 'IVR_VOICE', 'https://rectify-flatware-oval.ngrok-free.dev/ivr/club-call', 0, GETDATE(), GETDATE())
   ```

### Step 2 — POS ASP.NET (golfler_asp_2)
1. Add `GF_IVRConfig` and `GF_IVRCallLog` models to `GolflerDataModel`
2. Add `IVRController` with endpoints from Section 3
3. Add `GF_IVRConfig` and `GF_IVRCallLog` DbSets to `GolflerDataModelEntities`
4. Deploy updated POS API

### Step 3 — Python (LooperVoice server)
1. Add `POS_API_BASE_URL` to `.env`
2. Create `pos_client.py`
3. Rewrite `routers/pos_api.py` — replace SQLAlchemy queries with `PosApiClient` calls
4. Rewrite `routers/ivr_webhook.py` — replace DB lookups with `pos_client.get_club_by_phone()`
5. Remove `database.py`, `models/`, `alembic/`
6. Update `config.py` — remove `DATABASE_URL`
7. Remove `alembic.ini`
8. Uninstall `asyncpg`, `alembic`, `sqlalchemy` from `pyproject.toml`

### Step 4 — Verify
1. Call the Twilio number → voice bot answers
2. Angular status panel loads correctly
3. Toggle course enable/disable → check `GF_Settings` row in SQL Server
4. Activate flow from scratch on a fresh club
5. Deactivate → `GF_IVRConfig.IsDeleted=1`, `GF_Settings.Value='false'` for all courses

---

## 8. Dependencies Map (After Migration)

```
┌─────────────────────────────────────────────────┐
│               Golfler POS (SQL Server)          │
│  GF_Courses · GF_CourseInfo · GF_Settings       │
│  GF_WebHooks · GF_IVRConfig · GF_IVRCallLog     │
└──────────────┬──────────────────────────────────┘
               │  HTTP (internal API)
               ▼
┌──────────────────────────────┐      ┌─────────────┐
│  Python / FastAPI (port 8000)│◄─────│   Twilio    │
│  - Stateless                 │      │  (webhooks) │
│  - No DB connection          │      └─────────────┘
│  - pos_client.py for POS API │
└──────────┬───────────────────┘
           │  HTTP (localhost)
           ▼
┌──────────────────────────────┐
│  Angular POS (port 4200)     │
│  LooperVoice settings panel  │
└──────────────────────────────┘
```
