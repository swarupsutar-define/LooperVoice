# LooperVoice — Complete Architecture & Implementation Guide

---

## 1. What Is LooperVoice?

LooperVoice is an AI-powered IVR (Interactive Voice Response) system for golf courses. Golfers call a shared phone number, an AI voice assistant greets them, they select a course, and the bot handles tee time bookings automatically — 24/7, no staff required.

**One shared number per club.** All courses under the same club share a single Twilio phone number. Callers press a digit to select their course.

---

## 2. System Architecture Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│                        ANGULAR (Frontend)                           │
│  LooperVoice Settings Panel — club admin manages IVR from here      │
│  http://localhost:4200                                               │
└──────────────────────────────┬──────────────────────────────────────┘
                               │ POST /LooperVoiceIntegration/Settings
                               │ (ApiKey header)
                               ▼
┌─────────────────────────────────────────────────────────────────────┐
│                    GOLFLER POS API (C# ASP.NET)                     │
│  LooperVoiceIntegrationController (settings)                        │
│  LooperVoiceController (IVR bot endpoints)                          │
│  http://localhost:49521                                              │
│                                                                      │
│  Owns:  GF_LooperVOiceIntegration (config table)                    │
│         GF_Settings (IVR_Enabled per course)                        │
│         GF_WebHooks (Twilio webhook URL)                            │
│         GF_CourseInfo / GF_Courses (course/club data)               │
│                                                                      │
│  Handles: Twilio number purchase, config storage, course toggles    │
└──────────────┬──────────────────────────────┬───────────────────────┘
               │ GET ClubByPhone              │ Twilio SDK calls
               │ GET ClubCourses              │ (buy/release numbers)
               │ POST LogCall                 ▼
               │                    ┌─────────────────┐
               │                    │   TWILIO CLOUD  │
               │                    │                 │
               │                    │  Phone Number   │
               │                    │  Voice Webhooks │
               │                    └────────┬────────┘
               │                             │ POST /ivr/club-call
               │                             │ (on every inbound call)
               ▼                             ▼
┌─────────────────────────────────────────────────────────────────────┐
│                   PYTHON (FastAPI Voice Bot)                         │
│  Stateless — no database, reads all config from POS                 │
│  http://localhost:8000  (ngrok tunnel in dev)                       │
│                                                                      │
│  Handles: Twilio webhook responses, AI conversation, bookings       │
│                                                                      │
│  AI Stack: Deepgram (STT) → OpenAI GPT-4o (LLM) → OpenAI TTS      │
│  Framework: Pipecat (real-time audio pipeline)                      │
└─────────────────────────────────────────────────────────────────────┘
```

---

## 3. Technology Stack

| Layer | Technology | Purpose |
|---|---|---|
| Frontend | Angular (TypeScript) | Club admin settings panel |
| Backend API | ASP.NET Web API (.NET Framework 4.x) | IVR config, Twilio provisioning |
| Database | SQL Server (Golfler POS DB) | All IVR config storage |
| Voice Bot | Python FastAPI + Pipecat | Real-time AI voice call handling |
| Telephony | Twilio | Phone numbers, call routing, audio stream |
| Speech-to-Text | Deepgram | Transcribes golfer's voice |
| LLM | OpenAI GPT-4o | Understands intent, generates responses |
| Text-to-Speech | OpenAI TTS (nova voice) | Speaks back to golfer |
| Tunnel (dev) | ngrok | Exposes Python bot to Twilio webhooks |

---

## 4. Database Tables (SQL Server — Golfler POS DB)

### `GF_LooperVOiceIntegration`
Stores one row per club (shared across all courses in the club).

| Column | Type | Description |
|---|---|---|
| Id | bigint PK | Auto increment |
| ClubId | bigint | FK to GF_Courses |
| PhoneNumber | varchar | E.164 format e.g. +16203178986 |
| FriendlyNumber | varchar | Display format e.g. (620) 317-8986 |
| TwilioSid | varchar | Twilio IncomingPhoneNumber SID (for release) |
| StripeSubscriptionId | varchar | Stripe sub ID (future billing) |
| Status | varchar | active / released |
| ActivatedAt | datetime | When number was purchased |
| ReleasedAt | datetime | When deactivated |
| IsDeleted | bit | Soft delete flag |
| CreatedAt | datetime | Row created |
| UpdatedAt | datetime | Last modified |

### `GF_Settings`
Stores per-course feature flags. IVR uses `Name = 'IVR_Enabled'`.

| Column | Description |
|---|---|
| Name | 'IVR_Enabled' |
| Value | 'true' or 'false' |
| CourseID | Which course this setting applies to |

### `GF_WebHooks`
Stores the Python bot webhook URL for Twilio to call on inbound calls.

| Column | Description |
|---|---|
| ClubId | Club this webhook belongs to |
| Type | 'IVR_VOICE' |
| URL | https://ngrok-url/ivr/club-call |
| IsDeleted | Soft delete on deactivation |

---

## 5. Complete Flow: Setting Up IVR (First Time)

This is the **activation flow** — what happens when a club admin sets up LooperVoice for the first time.

```
Club Admin (Angular)
        │
        │  Opens LooperVoice settings panel
        │
        ▼
[1] POST /LooperVoiceIntegration/Settings  { Action: "status", CourseId: 103509 }
        │
        │  POS checks GF_LooperVOiceIntegration for this club
        │  → Not configured → returns { Configured: false }
        │
        ▼
Angular shows "IVR Not Set Up" screen → Admin clicks "SET UP IVR"
        │
        ▼
[2] POST /LooperVoiceIntegration/Settings  { Action: "searchNumbers", AreaCode: "480", Count: 6 }
        │
        │  POS calls Twilio SDK: LocalResource.Read(areaCode: 480, voiceEnabled: true)
        │  → Returns list of available local numbers
        │
        ▼
Angular shows list of numbers → Admin selects one → clicks "NEXT: REVIEW BILLING"
        │
        ▼
[3] POST /LooperVoiceIntegration/Settings  { Action: "billingPreview", PhoneNumber: "+14801234567" }
        │
        │  POS calculates prorated charge:
        │    $29.00 / days_in_month * days_remaining_this_month
        │  → Returns { MonthlyCost: 29.00, ProratedCharge: 14.50, NextBillingDate: "2026-06-01" }
        │
        ▼
Angular shows billing summary → Admin selects which courses to enable → clicks "CONFIRM & ACTIVATE"
        │
        ▼
[4] POST /LooperVoiceIntegration/Settings  {
        Action: "activate",
        PosCourseId: 103509,
        PhoneNumber: "+14801234567",
        EnableCourseIds: [103509, 103510]
    }
        │
        │  POS executes full activation:
        │    a. Gets ClubId from GF_CourseInfo for PosCourseId
        │    b. Calls Twilio SDK: IncomingPhoneNumberResource.Create(
        │         phoneNumber: "+14801234567",
        │         voiceUrl: "https://ngrok-url/ivr/club-call",
        │         voiceMethod: POST
        │       )
        │    c. INSERTs row into GF_LooperVOiceIntegration
        │    d. INSERTs row into GF_WebHooks (Type='IVR_VOICE')
        │    e. For each CourseId in EnableCourseIds:
        │         UPSERT GF_Settings (Name='IVR_Enabled', Value='true', CourseID=id)
        │
        ▼
Angular shows "IVR Activated!" success screen with the phone number
```

---

## 6. Complete Flow: Managing Existing IVR

### Open Settings Panel (IVR Already Active)
```
[1] POST /Settings { Action: "status", CourseId: 103509 }
    → POS reads GF_LooperVOiceIntegration + GF_Settings for all courses in club
    → Returns {
        Configured: true,
        PhoneNumber: "+14801234567",
        FriendlyNumber: "(480) 123-4567",
        ClubId: 103273,
        ClubName: "Define Golf Club",
        EnabledCourses: [
          { CourseId: 103509, CourseName: "Define", IvrEnabled: true },
          { CourseId: 103510, CourseName: "Define1", IvrEnabled: false }
        ]
      }
    → Angular shows ACTIVE panel with phone number + course toggle list
```

### Enable / Disable a Course
```
[2] POST /Settings { Action: "toggleCourse", PosCourseId: 103510, Enabled: true }
    → POS UPSERTs GF_Settings: Name='IVR_Enabled', Value='true', CourseID=103510
    → Angular reloads status panel
```

### Deactivate Entire Club IVR
```
[3] POST /Settings { Action: "deactivate", ClubId: 103273 }
    → POS:
        a. Reads TwilioSid from GF_LooperVOiceIntegration
        b. Calls Twilio SDK: IncomingPhoneNumberResource.Delete(sid)
        c. UPDATE GF_LooperVOiceIntegration SET Status='released', IsDeleted=1
        d. UPDATE GF_Settings SET Value='false' WHERE Name='IVR_Enabled' (all courses in club)
        e. UPDATE GF_WebHooks SET IsDeleted=1
    → Angular shows confirmation, reloads panel → shows "NOT ACTIVE"
```

---

## 7. Complete Flow: Golfer Makes a Call

This is the **live call flow** — what happens when a golfer dials the IVR number.

```
Golfer dials (480) 123-4567
        │
        ▼
TWILIO receives call on the purchased number
        │
        │  Twilio POSTs to webhook URL stored on the number
        │  (set during activation: https://ngrok-url/ivr/club-call)
        │
        ▼
[1] POST /ivr/club-call  (Twilio → Python)
    Form data: { To: "+14801234567", CallSid: "CAxxxx", From: "+16025551234" }
        │
        │  Python validates Twilio signature (security check)
        │  Python calls POS:
        │
        ▼
[2] GET /LooperVoice/ClubByPhone?phone=+14801234567  (Python → POS)
        │
        │  POS queries GF_LooperVOiceIntegration + GF_CourseInfo + GF_Settings
        │  → Returns {
        │      ClubId: 103273,
        │      ClubName: "Define Golf Club",
        │      Courses: [
        │        { CourseId: 103509, CourseName: "Define", IvrEnabled: true },
        │        { CourseId: 103510, CourseName: "Define1", IvrEnabled: false }
        │      ]
        │    }
        │
        ▼
Python checks enabled courses:
  ├── 0 enabled → "Sorry, no courses available" TwiML → call ends
  ├── 1 enabled → skip menu, connect directly to bot
  └── 2+ enabled → build digit selection menu:
        │
        ▼  (multiple courses case)
Python returns TwiML to Twilio:
    <Gather numDigits="1" action="/ivr/club-select/103273">
      <Say>Welcome to Define Golf Club.</Say>
      <Say>Press 1 for Define.</Say>
    </Gather>
        │
        ▼
Golfer presses 1
        │
        ▼
[3] POST /ivr/club-select/103273  (Twilio → Python)
    Form data: { Digits: "1", CallSid: "CAxxxx" }
        │
        │  Python calls POS to confirm courses:
        │
        ▼
[4] GET /LooperVoice/ClubCourses?clubId=103273  (Python → POS)
        │
        │  Python maps digit → course (index 0 = digit 1)
        │  Selected: CourseId 103509 "Define"
        │
        ▼
Python returns TwiML:
    <Connect>
      <Stream url="wss://ngrok-url/ivr/ws/103509/CAxxxx">
        <Parameter name="pos_course_id" value="103509" />
      </Stream>
    </Connect>
        │
        ▼
TWILIO opens WebSocket audio stream to Python bot
        │
        ▼
[5] WebSocket /ivr/ws/103509/CAxxxx  (Twilio ↔ Python, real-time audio)
        │
        │  Python bot pipeline starts:
        │    a. Fetches course context from POS (status action)
        │    b. Logs into Golfler POS as admin (for booking tools)
        │    c. Pipecat pipeline starts:
        │         Golfer audio → Deepgram STT → transcript
        │         Transcript → OpenAI GPT-4o → response text
        │         Response text → OpenAI TTS → audio back to golfer
        │    d. Bot handles: availability queries, tee time bookings,
        │       date/time parsing, course info questions
        │
        ▼
Call ends
        │
        ▼
[6] POST /ivr/status/103509  (Twilio → Python — call status callback)
        │
        │  Python logs analytics to POS:
        │
        ▼
[7] POST /LooperVoice/LogCall  (Python → POS)
    Body: { ClubId, CourseId, TwilioCallSid, CallerNumber, DurationSecs, Status, EndedAt }
    → Currently a stub (returns success, no DB insert yet)
```

---

## 8. All Active APIs

### POS — `LooperVoiceIntegrationController` + `LooperVoiceController` (`http://localhost:49521`)

All endpoints require header: `ApiKey: OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA`

| Method | Endpoint | Controller | Called By | Purpose |
|---|---|---|---|---|
| POST | `/LooperVoiceIntegration/Settings` | LooperVoiceIntegrationController | Angular | Single settings endpoint — all 6 actions below |
| GET | `/LooperVoice/ClubByPhone?phone=` | LooperVoiceController | Python | Identify club + courses by Twilio number on inbound call |
| GET | `/LooperVoice/ClubCourses?clubId=` | LooperVoiceController | Python | Get course list when golfer presses a digit |
| GET | `/LooperVoice/Registry?clubId=` | LooperVoiceController | Angular/Debug | List all registry rows for a club |
| POST | `/LooperVoice/LogCall` | LooperVoiceController | Python | Log call analytics after call ends (stub) |

#### Settings Endpoint Actions

| Action | Parameters | What POS Does |
|---|---|---|
| `status` | `CourseId` | Reads GF_LooperVOiceIntegration + GF_Settings, returns full IVR state |
| `searchNumbers` | `AreaCode`, `Count` | Calls Twilio SDK to list available local numbers |
| `billingPreview` | `PhoneNumber` | Calculates prorated $29/mo charge for remainder of month |
| `activate` | `PosCourseId`, `PhoneNumber`, `EnableCourseIds[]` | Buys Twilio number, saves config, enables courses |
| `toggleCourse` | `PosCourseId`, `Enabled` | Upserts GF_Settings IVR_Enabled for one course |
| `deactivate` | `ClubId` | Releases Twilio number, soft-deletes config, disables all courses |

### Python — IVR Webhook (`http://localhost:8000`)

Called by Twilio (not Angular). Twilio signature validation on every request.

| Method | Endpoint | Called By | Purpose |
|---|---|---|---|
| POST | `/ivr/club-call` | Twilio | Entry point for every inbound call — routes to course menu or direct connect |
| POST | `/ivr/club-select/{club_id}` | Twilio | Handles digit press from course selection menu |
| WebSocket | `/ivr/ws/{pos_course_id}/{call_sid}` | Twilio | Real-time audio stream — runs AI bot pipeline |
| POST | `/ivr/status/{pos_course_id}` | Twilio | Call ended callback — logs analytics |
| GET | `/health` | Monitoring | Server health check |

---

## 9. Angular Settings Panel — What It Does

**File:** `src/app/setting/looper-voice/looper-voice.component.ts`
**Service:** `src/app/service/looper-voice.service.ts`

The panel has 6 views driven by a `view` state variable:

| View | Shown When | What Admin Sees |
|---|---|---|
| `loading` | On open | Spinner while fetching status |
| `not-configured` | `Configured: false` | "Set up IVR" button |
| `status` | `Configured: true` | Phone number, course toggles, deactivate button |
| `pick-number` | After "Set Up" click | Area code search + number list |
| `billing` | After number selected | Cost summary + course enable checkboxes |
| `success` | After activation | "IVR Activated!" with new number |

**Single service method:**
```typescript
settings(action: string, params: any = {}): Observable<any>
// → POST http://localhost:49521/LooperVoiceIntegration/Settings
//      { Action: action, ...params }
```

---

## 10. Python Bot — What It Does

**File:** `server/routers/ivr_webhook.py`
**Config:** `server/config.py`

Python is **fully stateless** — it has no database. Every piece of config is fetched from POS on each request.

**On each call:**
1. Validates Twilio request signature
2. Fetches club/course config from POS via `pos_client`
3. Returns TwiML XML responses to Twilio to control call flow
4. Runs real-time AI pipeline via Pipecat WebSocket
5. Logs call result back to POS when call ends

**POS client:** `server/pos_client.py`
- `get_club_by_phone(phone)` → `GET /LooperVoice/ClubByPhone` (LooperVoiceController)
- `get_club_courses(club_id)` → `GET /LooperVoice/ClubCourses` (LooperVoiceController)
- `log_call(...)` → `POST /LooperVoice/LogCall` (LooperVoiceController)
- `get_ivr_status(course_id)` → `POST /LooperVoiceIntegration/Settings` action=status (LooperVoiceIntegrationController)

**AI Pipeline (Pipecat):**
```
Golfer speaks → Twilio audio stream → Deepgram STT → text
text → OpenAI GPT-4o (with booking tools) → response
response → OpenAI TTS (nova voice) → audio → Twilio → golfer hears
```

---

## 11. POS Side — What It Does

**Controllers:** `PosApi/Controllers/LooperVoiceIntegrationController.cs` (settings), `PosApi/Controllers/LooperVoiceController.cs` (IVR bot)
**Business Logic:** `PosApi/Models/IVR.cs` — class `IVRIntegration`
**Auth:** `[ApiKeyAuthorizationFilter]` — static API key in header

POS is the **single source of truth** for all IVR configuration. It:
- Owns all IVR data in SQL Server
- Handles all Twilio SDK calls (buy/release numbers)
- Serves config to Python on every live call
- Serves status to Angular for the settings panel

**Key methods in `IVRIntegration`:**

| Method | What It Does |
|---|---|
| `GetIvrStatus(courseId)` | Full status read — joins GF_LooperVOiceIntegration + GF_Settings + GF_CourseInfo |
| `SearchNumbers(areaCode, count)` | Twilio SDK: lists available local numbers by area code |
| `BillingPreview(phoneNumber)` | Pure math: prorated $29/mo charge for rest of month |
| `Activate(req)` | Buys Twilio number via SDK, saves to DB, enables selected courses |
| `ToggleCourse(req)` | Upserts GF_Settings IVR_Enabled row for a course |
| `Deactivate(clubId)` | Twilio SDK releases number, soft-deletes all config rows |
| `GetClubByPhone(phone)` | Looks up club + IVR-enabled courses by phone number |
| `GetClubCourses(clubId)` | Returns all courses for a club with IVR status |
| `LogCall(req)` | Stub — returns success (DB insert not yet implemented) |
| `Settings(req)` | Router — dispatches to above methods based on `Action` field |

---

## 12. Configuration & Environment

### POS `Web.config`
```xml
<add key="TwilioSID" value="ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx" />
<add key="TwilioSecret" value="2de8f7eccd144fb9d28f927966937197" />
<add key="BotWebhookBaseUrl" value="https://rectify-flatware-oval.ngrok-free.dev" />
```

### Python `.env`
```
POS_API_BASE_URL=http://localhost:49521
GOLFLER_API_KEY=OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA
TWILIO_ACCOUNT_SID=ACxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
TWILIO_AUTH_TOKEN=2de8f7eccd144fb9d28f927966937197
DEEPGRAM_API_KEY=...
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4o
```

---

## 13. Known Limitations / Future Work

| Item | Status | Notes |
|---|---|---|
| `LogCall` DB insert | Stub only | Returns success but does not save to DB — analytics table not yet created |
| `ClubCourses` redundancy | Minor | Second POS call on digit press — could reuse `ClubByPhone` result if cached |
| Billing / Stripe | Not implemented | `StripeSubscriptionId` column exists but Stripe integration is not wired |
| Per-course POS credentials | Fallback only | Bot uses `.env` credentials for all courses; per-course creds from POS not yet wired |
| `ivr_admin.py` / `admin.py` | Unused | Exist in codebase but not registered in `main.py` |
