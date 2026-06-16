# LooperVoice IVR — Developer Guide

This document covers the complete IVR integration across all three layers: Angular (UI), POS (C# API), and LooperVoice Python server. Read this before touching any IVR-related code.

---

## Table of Contents

1. [System Overview](#1-system-overview)
2. [Critical Routing Rule](#2-critical-routing-rule)
3. [Repository Locations](#3-repository-locations)
4. [Database Tables](#4-database-tables)
5. [Provision Flow — Step by Step](#5-provision-flow--step-by-step)
6. [Live Call Flow — Step by Step](#6-live-call-flow--step-by-step)
7. [API Reference](#7-api-reference)
8. [Configuration](#8-configuration)
9. [Running Locally](#9-running-locally)
10. [Key Data Structures](#10-key-data-structures)
11. [Database Migrations](#11-database-migrations)
12. [Bug Fixes — 2026-05-23](#12-bug-fixes--2026-05-23)

---

## 1. System Overview

LooperVoice is a voice AI system that lets golfers call a club's phone number and book tee times using natural speech.

**Three layers work together:**

```
Angular (Club Caddie POS UI)
    │
    │  HTTP (all provision calls)
    ▼
POS API (C# / ASP.NET Web API)
    │  GF_LooperVOiceIntegration table
    │
    │  HTTP proxy (Action-based)
    ▼
LooperVoice Python Server (FastAPI)
    │  ivr_phone_registry table (PostgreSQL)
    │  Twilio — phone number purchase & media stream
    │
    ▼  (live call only)
Twilio PSTN → WebSocket → Pipecat Voice Pipeline
    │  Deepgram STT → GPT-4o → Cartesia TTS
    ▼
Golfler Web API (tee time bookings, customer lookup)
```

---

## 2. Critical Routing Rule

**Angular NEVER calls the LooperVoice Python server directly.**

All provision calls follow this path:

```
Angular → POS (/LooperVoiceIntegration/Settings) → Python (/api/loopervoice/settings)
Python (live call) → POS (/LooperVoice/ClubByPhone, /LooperVoice/ClubCourses, /LooperVoice/LogCall)
```

Python never initiates calls to POS in the provision flow. The POS is the orchestrator — it calls Python as a proxy and writes to its own SQL DB (`GF_LooperVOiceIntegration`).

The only time Python calls POS is during provision (at activate/toggleCourse time) to fetch course names and timezones for caching — those are initiated by POS-triggered requests, not by Python spontaneously.

**Live calls (inbound phone calls) are 100% stateless** — Python reads from its own `ivr_phone_registry` table and never calls POS during a call.

---

## 3. Repository Locations

| Layer | Repo | Branch | Key Files |
|---|---|---|---|
| Angular UI | `sgs-cts-angular` | `feature/loopervoice-ivr-angular` | `src/app/service/looper-voice.service.ts`, `src/app/setting/looper-voice/` |
| POS API | `golfler_asp_2` | `feature/loopervoice-ivr` | `PosApi/Controllers/LooperVoiceIntegrationController.cs`, `PosApi/Controllers/LooperVoiceController.cs`, `PosApi/Models/LooperVoiceModel.cs` |
| Python Server | `LooperVoice/server` | `feature/stateless-pos-migration` | `routers/ivr_provision.py`, `routers/ivr_webhook.py` |

---

## 4. Database Tables

### Python DB — `ivr_phone_registry` (PostgreSQL)

Stores one row per club. All call routing happens from this table.

| Column | Type | Description |
|---|---|---|
| `id` | int | Primary key |
| `phone_number` | varchar | Twilio E.164 number e.g. `+14805551234` |
| `twilio_sid` | varchar | Twilio phone SID |
| `registered_at` | timestamp | Row creation time |
| `info` | JSONB | All dynamic fields (see below) |

**`info` JSONB fields:**

```json
{
  "club_id": 103273,
  "club_name": "Desert Hills Golf Club",
  "env_name": "Local",
  "dc_base_url": "http://localhost:49521/",
  "phone_number": "+14805551234",
  "friendly_number": "(480) 555-1234",
  "twilio_sid": "PNxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
  "webhook_url": "https://your-server.com/ivr/club-call",
  "course_id": 5,
  "enable_course_ids": [
    { "course_id": 5, "course_name": "Main Course", "timezone": "America/Phoenix" },
    { "course_id": 6, "course_name": "North Course", "timezone": "America/Phoenix" }
  ],
  "status": "number_registered",
  "created_at": "2026-05-22T10:00:00Z",
  "activated_at": "2026-05-22T10:05:00Z",
  "updated_at": "2026-05-22T10:05:00Z"
}
```

**Status values:** `search_initiated` → `number_registered` | `registration_failed` → `released`

**Important:** `enable_course_ids` stores full course objects (not just IDs) so live calls can route without any POS API call. This is cached at activate time and updated on each `toggleCourse`.

---

### POS DB — `GF_LooperVOiceIntegration` (SQL Server)

Mirrors the Python registry from the POS side. Source of truth for the Angular UI.

| Column | Type | Description |
|---|---|---|
| `Id` | bigint | Primary key |
| `ClubId` | bigint | Club identifier |
| `ClubName` | nvarchar | Club display name |
| `CourseId` | bigint | Primary POS course ID |
| `PhoneNumber` | nvarchar (nullable) | E.164 number (null until activated) |
| `FriendlyNumber` | nvarchar | Display format e.g. `(480) 555-1234` |
| `TwilioSid` | nvarchar | Twilio phone SID |
| `WebhookUrl` | nvarchar | Python webhook URL |
| `EnvName` | nvarchar | Environment name e.g. `Local`, `CC17` |
| `BaseUrl` | nvarchar | POS base URL e.g. `http://localhost:49521/` |
| `Status` | nvarchar | `search_initiated` / `number_registered` / `released` |
| `EnableCourseIds` | nvarchar | JSON string of enabled course IDs |
| `IsDeleted` | bit | Soft delete flag |
| `CreatedAt` | datetime | Row creation |
| `UpdatedAt` | datetime | Last update |
| `ActivatedAt` | datetime | When number was purchased |
| `ReleasedAt` | datetime | When number was released |

---

## 5. Provision Flow — Step by Step

This is the setup flow a club admin goes through in the Angular UI.

### Step 1 — Search Numbers

**User action:** Opens Settings → LooperVoice, clicks "Set Up IVR", enters area code, clicks Search.

```
Angular
  looperVoiceService.settings('searchNumbers', { AreaCode, Count, ClubId, ClubName })
  POST /LooperVoiceIntegration/Settings
    { Action: "searchNumbers", AreaCode: "480", Count: 6, ClubId: 103273, ClubName: "...", EnvName: "Local", BaseUrl: "http://..." }

POS (LooperVoiceIntegrationController.cs)
  → IVRIntegration.SearchNumbersViaProxy(req)
  → Upserts GF_LooperVOiceIntegration row with Status=search_initiated
  → POST http://[LooperVoicePythonUrl]/api/loopervoice/settings
      { Action: "searchNumbers", AreaCode: "480", Count: 6, ClubId: 103273, ... }

Python (routers/ivr_provision.py — provision_settings())
  → provision_service.search_available_numbers(area_code, count)
  → Calls Twilio AvailablePhoneNumbers API
  → Returns list of available numbers

Response back to Angular:
  { Status: 1, Record: { Numbers: [{ PhoneNumber: "+14805551234", FriendlyNumber: "(480) 555-1234" }, ...] } }
```

---

### Step 2 — Select Number + Courses (Confirmation Screen)

**User action:** Selects a number from the list, clicks "Continue".

```
Angular
  looperVoiceService.getClubCourses(clubId)
  GET /LooperVoice/ClubCourses?clubId=103273

POS
  → IVRIntegration.GetClubCourses(clubId)
  → Queries GF_Courses for the club
  → Returns course list

Response:
  { Record: { courses: [{ CourseId: 5, CourseName: "Main Course", TimeZone: "America/Phoenix" }, ...] } }
```

Angular shows course checkboxes. User selects which courses to enable on the IVR.

---

### Step 3 — Activate (Purchase Number)

**User action:** Checks courses, clicks "Activate IVR".

```
Angular
  looperVoiceService.settings('activate', {
    PosCourseId, PhoneNumber, EnableCourseIds: [5, 6],
    ClubId, ClubName, EnvName, BaseUrl
  })
  POST /LooperVoiceIntegration/Settings
    { Action: "activate", PhoneNumber: "+14805551234", EnableCourseIds: [5,6], ClubId: 103273, ... }

POS (LooperVOiceModel.ActivateViaProxy)
  → POST http://[LooperVoicePythonUrl]/api/loopervoice/settings
      { Action: "activate", PhoneNumber: "+14805551234", EnableCourseIds: [5,6], ClubId: 103273, ... }

Python (provision_settings — activate branch)
  → provision_service.provision_number()  [purchases number from Twilio]
  → _fetch_enable_courses(club_id, [5, 6])
      → pos_client.get_club_courses(club_id)  [fetches course names + timezones from POS]
      → Returns [{ course_id:5, course_name:"Main Course", timezone:"America/Phoenix" }, ...]
  → Upserts ivr_phone_registry row with:
      phone_number = "+14805551234"
      info.enable_course_ids = [{ course_id, course_name, timezone }, ...]
      info.status = "number_registered"
  → Returns { PhoneNumber, FriendlyNumber, TwilioSid, WebhookUrl, MonthlyCost: 29.00 }

POS (after Python responds)
  → Updates GF_LooperVOiceIntegration: PhoneNumber, TwilioSid, Status=number_registered
  → Enables IVR_Enabled=true in GF_Settings for each selected course

Response back to Angular:
  { Status: 1, Record: { FriendlyNumber: "(480) 555-1234", Message: "IVR number activated..." } }
```

---

### Step 4 — Toggle a Course (Enable/Disable)

**User action:** On the status screen, toggles a course on or off.

```
Angular
  looperVoiceService.settings('toggleCourse', { PosCourseId: courseId, Enabled: true/false })

POS (LooperVOiceModel.ToggleCourseWithPythonSync)
  → Updates GF_Settings.IVR_Enabled for the course
  → Updates GF_LooperVOiceIntegration.EnableCourseIds
  → POST http://[LooperVoicePythonUrl]/api/loopervoice/settings
      { Action: "toggleCourse", PosCourseId: 6, Enabled: true, ClubId: 103273, EnvName: "Local" }

Python (provision_settings — toggleCourse branch)
  → Finds number_registered row for club+env
  → If enabling and course not in list:
      → _fetch_enable_courses(club_id, [6])  [gets course name+timezone from POS]
      → Appends { course_id:6, course_name:"North Course", timezone:"..." } to enable_course_ids
  → If disabling:
      → Removes course entry from enable_course_ids
  → Saves updated info JSONB
```

---

### Step 5 — Deactivate

**User action:** Clicks "Deactivate IVR" and confirms.

```
Angular
  looperVoiceService.settings('deactivate', { ClubId })

POS (LooperVOiceModel.DeactivateViaProxy)
  → POST http://[LooperVoicePythonUrl]/api/loopervoice/settings
      { Action: "deactivate", ClubId: 103273, EnvName: "Local" }

Python
  → provision_service.release_number(twilio_sid)  [releases number back to Twilio]
  → Sets info.status = "released" in ivr_phone_registry

POS (after Python responds)
  → Soft-deletes GF_LooperVOiceIntegration row (IsDeleted=1)
  → Disables IVR_Enabled=false for all courses in GF_Settings
```

---

## 6. Live Call Flow — Step by Step

Once activated, this is what happens when a golfer calls.

**Zero POS API calls in this entire flow.** Everything is read from `ivr_phone_registry`.

```
1. Golfer dials club's Twilio number (e.g. +14805551234)

2. Twilio → POST /ivr/club-call
   Python reads ivr_phone_registry WHERE phone_number = "+14805551234"
                                     AND info->>'status' = 'number_registered'

   Case A — 0 enabled courses → Sorry message TwiML
   Case B — 1 enabled course  → Skip menu, connect directly to bot
   Case C — N enabled courses → <Gather> digit menu ("For Main Course press 1, For North Course press 2")

3. [Case C only] Golfer presses digit → POST /ivr/club-select/{club_id}
   Python reads ivr_phone_registry WHERE phone_number = "+14805551234"  ← same To number as step 2
   Looks up course by digit index from enable_course_ids list

4. _connect_to_course() generates TwiML:
   <Connect>
     <Stream url="wss://server/ivr/ws/{course_id}/{call_sid}">
       <Parameter name="club_id" value="103273" />
       <Parameter name="club_name" value="Desert Hills Golf Club" />
       <Parameter name="course_name" value="Main Course" />
       <Parameter name="timezone" value="America/Phoenix" />
       <Parameter name="pos_course_id" value="5" />
       <Parameter name="from_number" value="+16025551234" />
       <Parameter name="to_number" value="+14805551234" />
     </Stream>
   </Connect>

5. Twilio opens WebSocket to /ivr/ws/{course_id}/{call_sid}
   bot_websocket() reads all context from Twilio Stream Parameters (no DB/POS call)
   → Builds GolflerClient for the course
   → Starts Pipecat pipeline:
       Twilio audio → Deepgram STT → GPT-4o → Cartesia TTS → Twilio audio

6. GPT-4o greets caller ("Welcome to Main Course at Desert Hills...")
   Caller speaks → LLM handles booking/cancellation/availability via 5 tool calls to GolferWebAPI

7. Call ends → Twilio POST /ivr/status/{course_id}
   → call_log_service.finalize_call() logs call metrics to POS
```

---

## 7. API Reference

### Angular Service (`looper-voice.service.ts`)

All calls hit POS, not Python directly.

| Method | HTTP | POS Endpoint | Purpose |
|---|---|---|---|
| `settings(action, params)` | POST | `/LooperVoiceIntegration/Settings` | All provision actions (LooperVoiceIntegrationController) |
| `getClubCourses(clubId)` | GET | `/LooperVoice/ClubCourses` | Fetch courses for course selection (LooperVoiceController) |
| `getRegistry(clubId)` | GET | `/LooperVoice/Registry` | Fetch registry rows for status display (LooperVoiceController) |

**Actions passed to `settings()`:**

| Action | Key params | What it does |
|---|---|---|
| `searchNumbers` | `AreaCode`, `Count`, `ClubId`, `ClubName` | Returns available Twilio numbers |
| `activate` | `PhoneNumber`, `EnableCourseIds`, `ClubId`, `ClubName`, `PosCourseId` | Purchases number, registers IVR |
| `toggleCourse` | `PosCourseId`, `Enabled` | Enables/disables a course on the IVR |
| `deactivate` | `ClubId` | Releases Twilio number, disables all courses |
| `status` | `CourseId` | Returns current IVR config for the club |

Every request also auto-includes `EnvName` and `BaseUrl` from localStorage (set by `getEnvContext()`).

---

### POS Controllers

**`LooperVoiceIntegrationController.cs`** — Settings only (called by Angular)

| Route | Method | Action | Handler |
|---|---|---|---|
| `/LooperVoiceIntegration/Settings` | POST | searchNumbers | `SearchNumbersViaProxy` |
| `/LooperVoiceIntegration/Settings` | POST | activate | `ActivateViaProxy` |
| `/LooperVoiceIntegration/Settings` | POST | toggleCourse | `ToggleCourseWithPythonSync` |
| `/LooperVoiceIntegration/Settings` | POST | deactivate | `DeactivateViaProxy` |
| `/LooperVoiceIntegration/Settings` | POST | status | `GetIvrStatus` |

**`LooperVoiceController.cs`** — IVR bot endpoints (called by Python during live calls)

| Route | Method | Action | Handler |
|---|---|---|---|
| `/LooperVoice/ClubByPhone` | GET | — | `GetClubByPhone` |
| `/LooperVoice/ClubCourses` | GET | — | `GetClubCourses` |
| `/LooperVoice/Registry` | GET | — | `GetRegistry` |
| `/LooperVoice/LogCall` | POST | — | `LogCall` |

All proxy calls to Python use `Web.config` key `LooperVoicePythonUrl` (e.g. `http://localhost:8000`).

---

### Python Server (`routers/ivr_provision.py` + `routers/ivr_webhook.py`)

Called by POS (provision) or Twilio (live calls).

**Provision endpoints** (called by POS):

| Route | Method | Purpose |
|---|---|---|
| `/api/loopervoice/settings` | POST | Main provision handler (searchNumbers/activate/toggleCourse/deactivate) |
| `/api/loopervoice/registry` | GET | Returns registry rows for a club (used by POS Registry proxy) |
| `/api/loopervoice/register` | POST | One-shot: register an existing Twilio number (admin utility) |

**IVR webhook endpoints** (called by Twilio):

| Route | Method | Purpose |
|---|---|---|
| `/ivr/club-call` | POST | Inbound call entry point — returns TwiML |
| `/ivr/club-select/{club_id}` | POST | Digit selection from Gather menu |
| `/ivr/ws/{course_id}/{call_sid}` | WebSocket | Pipecat voice pipeline per call |
| `/ivr/status/{course_id}` | POST | Call-ended callback from Twilio |

---

## 8. Configuration

### Python Server (`.env`)

```
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
BOT_WEBHOOK_BASE_URL=https://your-server.com   # Public URL Twilio can reach
GOLFLER_API_KEY=...
DATABASE_URL=postgresql+asyncpg://user:pass@localhost/loopervoice
```

### POS (`PosApi/Web.config`)

```xml
<add key="LooperVoicePythonUrl" value="http://localhost:8000" />
<add key="TwilioSID" value="ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx" />
<add key="TwilioSecret" value="xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx" />
<add key="BotWebhookBaseUrl" value="https://your-server.com" />
```

### Angular (localStorage — set at login)

| Key | Value | Used for |
|---|---|---|
| `env` | `http://localhost:49521/` | POS base URL |
| `currentEnv` | base64-encoded env name | `EnvName` sent to POS (e.g. "Local") |
| `currentUser` | JSON user object | `ClubId`, `ClubName`, `APIUserToken` |
| `CurrentCourseID` | course ID integer | `PosCourseId` sent on provision calls |

---

## 9. Running Locally

### Python Server

```bash
cd server
uv run uvicorn main:app --reload --port 8000
```

Requires `.env` with `DATABASE_URL`, `TWILIO_*`, `BOT_WEBHOOK_BASE_URL`.

For Twilio webhooks to reach localhost, use ngrok:
```bash
ngrok http 8000
# Set BOT_WEBHOOK_BASE_URL=https://xxxx.ngrok.io in .env
```

### POS API

Open `golfler_asp_2.sln` in Visual Studio, set PosApi as startup project, press F5. Runs on `http://localhost:49521` by default.

Make sure `Web.config` has `LooperVoicePythonUrl=http://localhost:8000`.

### Angular

```bash
cd sgs-cts-angular
ng serve
# Navigate to http://localhost:4200 → Settings → LooperVoice
```

---

## 10. Key Data Structures

### Python provision response (all actions)

```json
{
  "Status": 1,
  "Message": "success",
  "Record": { ... }
}
```

`Status: 0` means error. Always check `Status` before reading `Record`.

### `activate` response `Record`

```json
{
  "Status": "number_registered",
  "PhoneNumber": "+14805551234",
  "FriendlyNumber": "(480) 555-1234",
  "TwilioSid": "PNxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
  "WebhookUrl": "https://your-server.com/ivr/club-call",
  "MonthlyCost": 29.00,
  "Message": "IVR number activated. Callers dial (480) 555-1234 and select a course."
}
```

### `enable_course_ids` — enriched format (stored in JSONB)

```json
[
  { "course_id": 5, "course_name": "Main Course", "timezone": "America/Phoenix" },
  { "course_id": 6, "course_name": "North Course", "timezone": "America/Phoenix" }
]
```

Backward compat: legacy rows may have plain integers `[5, 6]`. Both `ivr_webhook.py` and `ivr_provision.py` handle both formats via the `isinstance(c, dict)` check.

### Twilio Stream Parameters (passed to bot WebSocket)

```
pos_course_id, call_sid, from_number, to_number,
club_id, club_name, course_name, timezone
```

These are set in `_connect_to_course()` and read in `bot_websocket()`. The bot needs no DB or POS lookup — everything for the call is in these parameters.

---

## 11. Database Migrations

### Python (Alembic)

Run all migrations:
```bash
cd server
uv run alembic upgrade head
```

| Migration | What it does |
|---|---|
| `0001` | Create base tables |
| `0002–0005` | Call log, call metrics columns |
| `0006` | Create `ivr_phone_registry` table |
| `0007` | Add `course_id`, `twilio_sid` columns to registry |
| `0008` | Restructure registry — flat columns → `info` JSONB |
| `0009` | Add service cost columns to `call_log` |

### POS (SQL Server — run in SSMS)

Scripts are in `GolflerDB/DBScripts/LooperVoice/` in the `golfler_asp_2` repo.

| Script | What it does |
|---|---|
| `0002_AddEnableCourseIds_UpdateStatusValues.sql` | Adds `EnableCourseIds` column, updates Status enum values |
| `0003_AddClubNameCourseId.sql` | Adds `ClubName`, `CourseId` columns |
| `0004_MakePhoneNumberNullable.sql` | Makes `PhoneNumber` nullable (search rows have no number yet) |

Run these in order against the Golfler database. The table DDL is at `GolflerDB/dbo/Tables/GF_LooperVOiceIntegration.sql` — use this only for fresh installs.

---

## Environment Isolation

Both databases filter by `EnvName` so Local and production (CC17) never share rows.

- Python: `_club_env_filter(club_id, env_name)` adds `info->>'env_name' = 'Local'` to every query
- POS: All model methods include `AND EnvName = @EnvName` in SQL

Never omit `EnvName` when calling the API — without it you may read or write the wrong environment's data.

---

## 12. Bug Fixes — 2026-05-23

### Bug 1 — GolferWebAPI `PricingPlan.UUID` was always `null`

**Symptom:** Bot said "booking failed" on every attempt. Server logs showed `uuid=None` being passed to `create_booking()`. Postman calls to `GET /api/TeeTimesV2/Get` also returned `"UUID": null` for every slot.

**Root cause:** In `GolferWebAPI/Models/TeeTimeV2.cs`, the `GetPhpPrices()` method builds `PricingPlan` objects for each tee slot. At some point, all 4 UUID assignments were replaced with a comment referencing a method that doesn't exist:

```csharp
// UUID = GetPricingUUID(...)    ← method does not exist; UUID silently left null
```

This appeared in both the rack-rate path and the class-rule price path, for both 9-hole and 18-hole variants.

**Fix:** Restore inline UUID string concatenation in all 4 places:

```csharp
// Rack rate path (18/9 holes):
UUID = courseId.ToString() + "_" + reservedTime.ToString("yyyyMMddHHmm") + "_" + item.ID.ToString() + "_0_" + item.Holes.ToString() + "_" + customerId.ToString(),

// Class rule path (18/9 holes):
UUID = courseId.ToString() + "_" + reservedTime.ToString("yyyyMMddHHmm") + "_0_" + rulePrice.ID.ToString() + "_" + rulePrice.Holes.ToString() + "_" + customerId.ToString(),
```

**IIS Express restart required:** Rebuilding in Visual Studio alone is not enough — the running IIS Express process keeps the old DLL in memory. You must fully stop and restart IIS Express (not just rebuild) before the fix takes effect. Verify the DLL timestamp matches your build time before testing.

**Files changed:** `GolferWebAPI/Models/TeeTimeV2.cs` (branch: `feature/loopervoice-ivr` in `golfler_asp_2` repo)

---

### Bug 2 — Multi-env isolation: `club-select` used wrong environment's base URL

**Symptom:** When two provisioned numbers existed for the same club (one for `Local`, one for `CC17`), calling the Local number worked correctly for single-course clubs (`club-call` path). But for multi-course clubs that triggered the Gather digit menu, the bot always connected using the CC17 GolferWebAPI URL — even when the Local number was called. Booking attempts then failed or hit the wrong server.

**Root cause:** `handle_club_selection()` in `routers/ivr_webhook.py` used `_get_registry_by_club(club_id, db)` to look up the registry row after receiving the digit press. That helper orders results by `registered_at DESC` and takes the first row — so whichever environment was registered *last* was always returned, regardless of which phone number was actually called.

```python
# OLD (wrong) — returns most-recently-registered row for the club
row = await _get_registry_by_club(club_id, db)
```

**Fix:** Look up by the `To` phone number instead, exactly as `handle_club_call()` does. The `To` number is already available in the form data:

```python
# NEW (correct) — always returns the row matching the called number
to_number = form_data.get("To", "")
row = await _get_registry_by_phone(to_number, db)
```

**Why this is safe for all topologies:**
- Each Twilio phone number is unique. `phone_number` is the primary natural key in `ivr_phone_registry`.
- One club can have multiple rows (one per env). Looking up by the exact called number guarantees you always get that env's row, regardless of how many clubs or envs exist, and regardless of registration order.
- The club_id used in `_connect_to_course()` is always read from the row returned by this lookup, so it is always consistent with the base URL.

**Files changed:** `routers/ivr_webhook.py` line 166 (branch: `feature/stateless-pos-migration` in `LooperVoice/server` repo)
