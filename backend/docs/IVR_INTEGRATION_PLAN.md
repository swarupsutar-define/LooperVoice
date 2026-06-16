# LooperVoice × Golfler POS — IVR Integration Plan

> **Goal:** Integrate the Golfler POS APIs into the LooperVoice voice AI bot so callers
> can book, cancel, and check tee times by speaking naturally over the phone.

---

## Table of Contents

1. [Architecture Overview](#1-architecture-overview)
2. [Complete Call Flow](#2-complete-call-flow)
3. [Authentication Flow](#3-authentication-flow)
4. [Customer Identification](#4-customer-identification)
5. [Use Cases & Conversation Flows](#5-use-cases--conversation-flows)
6. [API Mapping](#6-api-mapping)
7. [Tool Definitions](#7-tool-definitions-llm-function-calling)
8. [Code Structure](#8-code-structure)
9. [Environment Variables](#9-environment-variables)
10. [Error Handling](#10-error-handling)
11. [Build Order](#11-build-order)
12. [Stateless Migration — IVR Provisioning (COMPLETED)](#12-stateless-migration--ivr-provisioning-completed)

---

## 1. Architecture Overview

```
Caller (Phone)
     |
     | PSTN call
     v
  Telnyx  ──── WebSocket (audio stream) ────>  LooperVoice Bot
                                                     |
                                          ┌──────────┼──────────┐
                                          |          |          |
                                       Deepgram   OpenAI    Cartesia
                                        (STT)     (LLM)      (TTS)
                                                    |
                                          ┌─────────┼─────────┐
                                          |         |         |
                                     lookup_    get_slots  book_tee
                                     customer             time
                                          |         |         |
                                          └─────────┼─────────┘
                                                    |
                                          Golfler POS API
                                          http://localhost:49521
```

**Key principle:** The LLM understands intent and manages conversation. The tools make
the actual API calls. The LLM never directly touches the POS — it only calls tools.

---

## 2. Complete Call Flow

```
┌─────────────────────────────────────────────────────────────────┐
│  BOT STARTUP (once, before any calls)                           │
│                                                                 │
│  POST /CourseUsers/Login                                        │
│  → store APIUserToken in memory                                 │
│  → store CourseId, ClubId from .env                             │
└─────────────────────────────────────────────────────────────────┘
                          |
                          | (call comes in)
                          v
┌─────────────────────────────────────────────────────────────────┐
│  CALL CONNECT                                                   │
│                                                                 │
│  1. Telnyx sends caller phone number (from_number)              │
│  2. Bot silently calls lookup_customer(phone)                   │
│     ├─ Found  → inject name into context                        │
│     │          → greet: "Welcome back, {FirstName}!"            │
│     └─ Not found → greet: "Welcome to Define Golf Course!"      │
└─────────────────────────────────────────────────────────────────┘
                          |
                          v
┌─────────────────────────────────────────────────────────────────┐
│  CONVERSATION LOOP                                              │
│                                                                 │
│  Caller speaks  →  Deepgram STT  →  OpenAI LLM                 │
│                                                                 │
│  LLM detects intent:                                            │
│  ├─ "book a tee time"     → book_tee_time flow                  │
│  ├─ "cancel my booking"   → cancel_booking flow                 │
│  ├─ "check my booking"    → get_booking flow                    │
│  ├─ "what times are open" → get_available_slots flow            │
│  └─ general question      → answer from system prompt           │
│                                                                 │
│  LLM calls tool → tool hits POS API → result back to LLM       │
│  LLM speaks response → Cartesia TTS → audio to caller          │
└─────────────────────────────────────────────────────────────────┘
                          |
                          | (caller hangs up)
                          v
┌─────────────────────────────────────────────────────────────────┐
│  CALL END                                                       │
│  → save recording to /recordings/                               │
│  → log transcript                                               │
└─────────────────────────────────────────────────────────────────┘
```

---

## 3. Authentication Flow

### Bot Startup Login

```
POST http://localhost:49521/CourseUsers/Login
Headers:
  ApiKey: OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA
Body:
  { "UserName": "gophie421", "Password": "12345678!" }

Response:
  Record.User.APIUserToken  → used in all subsequent calls
  Record.User.Id            → admin user ID
  Record.Club.ClubId        → 103273
  Record.Club.Courses[0].ID → 103274 (courseId)
```

### All Subsequent API Calls

Every API call after login sends two headers:

```
ApiKey: OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA
APIUserToken: <token from login>
```

### Token Refresh

The `APIUserToken` may expire. Strategy:
- On any API call returning `401` → re-login automatically → retry the call once
- Log the re-login event for monitoring

---

## 4. Customer Identification

### Via Phone Number (Telnyx — production)

When a real phone call comes in via Telnyx, the caller's number is available immediately:

```python
from_number = call_data["from"]  # e.g. "+14155552671"
```

Then search:
```
GET /Customers
Headers: ApiKey + APIUserToken
Params:
  courseId=103274
  searchText={phone_number}
  page=1
  pageSize=5
```

Response fields used:
```json
{
  "Record": [{
    "CustomerId": 202788,
    "GolferId": 0,
    "CourseMembership": {
      "FirstName": "Kavita",
      "LastName": "Nair",
      "Email": "kavita.nair@email.com",
      "MobileNo": "+14155552671"
    }
  }]
}
```

### Via Name/Email (WebRTC local testing or unknown caller)

If phone lookup fails or no number available:
- Bot asks: *"Could I get your name or email to pull up your account?"*
- Search by name: `searchText={name}`
- Search by email: `searchText={email}`

### Guest / New Customer

If no match found:
- Bot proceeds as a guest
- Collects name + email verbally during booking
- Optionally creates a new customer record (future scope)

---

## 5. Use Cases & Conversation Flows

### 5.1 Book a Tee Time

```
Caller: "I want to book a tee time for tomorrow at 9am for 2 players"

Bot (internally):
  1. Extract: date=tomorrow, time~9am, players=2
  2. Call get_available_slots(date, "08:00", "10:00", players=2, holes=18)
  3. Get list of available slots

Bot (speaks):
  "I found slots at 9:00am, 9:20am, and 9:40am tomorrow for 2 players.
   Which time works for you?"

Caller: "9am please"

Bot (internally):
  4. Call get_slot_pricing(courseId, date, slot_id, players, customerId)
  5. Get pricing details

Bot (speaks):
  "That's $45 per player, $90 total. Shall I confirm this booking?"

Caller: "Yes"

Bot (internally):
  6. Call lock_and_book(customerId, golferId, date, slot, players, holes)
  7. Get booking confirmation

Bot (speaks):
  "Done! Your tee time is booked for tomorrow May 13th at 9:00am.
   Your confirmation number is 12345. We'll see you then!"
```

### 5.2 Cancel a Booking

```
Caller: "I need to cancel my tee time"

Bot (internally):
  1. Call get_customer_bookings(customerId) to find upcoming bookings

Bot (speaks):
  "I see you have a booking for tomorrow May 13th at 9:00am.
   Would you like to cancel that one?"

Caller: "Yes"

Bot (internally):
  2. Call cancel_booking(booking_id, course_uid, cancelled_by="IVR")

Bot (speaks):
  "Your tee time for May 13th at 9:00am has been cancelled.
   Is there anything else I can help you with?"
```

### 5.3 Check Existing Booking

```
Caller: "What's my next tee time?"

Bot (internally):
  1. Already has customerId from call start lookup
  2. Call get_customer_bookings(customerId)

Bot (speaks):
  "Your next tee time is this Saturday, May 17th at 10:20am
   for 2 players, 18 holes."
```

### 5.4 Check Availability (No Booking)

```
Caller: "What times are available this Saturday?"

Bot (internally):
  1. Call get_available_slots(date="2026-05-17", "07:00", "18:00", players=1, holes=18)

Bot (speaks):
  "This Saturday we have openings at 7:00am, 8:20am, 9:40am,
   11:00am, and 2:30pm. Would you like to book one of these?"
```

---

## 6. API Mapping

### Confirmed Working Endpoints

| Action | Method | Endpoint | Key Params |
|--------|--------|----------|------------|
| Login | POST | `/CourseUsers/Login` | UserName, Password |
| List customers | GET | `/Customers` | courseId, searchText, page, pageSize |

### Endpoints to Verify Next

| Action | Method | Endpoint | Key Params |
|--------|--------|----------|------------|
| Get available slots | GET | `/TeeTimesV2` or `/api/v1/teetimes/Get` | courseId, date, startTime, endTime, Players, holes |
| Get slot pricing | POST | `/TeeTimesV2/SlotDetails` | courseId, date, holeGroup, startTime, players, customerId |
| Lock slot | POST | `/TeeTimesV2/TeeBookingIntention` | courseId, golferId, customerId, teeDate, slots, players |
| Confirm booking | POST | `/TeeTimesV2/TeeBookingOrder` | same as TeeBookingIntention |
| Cancel booking | PUT | `/api/v1/teetimes/Cancel` | course_uid, booking_id, cancelled_by |
| Get tee sheet | GET | `/TeeSheet` | courseId, date |
| Get customer bookings | GET | `/customer/PlayingHistory` | customerId, startDate, endDate |

### Request Headers (all calls)

```
ApiKey: OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA
APIUserToken: <from login>
Content-Type: application/json
```

---

## 7. Tool Definitions (LLM Function Calling)

These are the functions the OpenAI LLM can call. Defined in `tools.py`.

### Tool 1: `lookup_customer`
```python
{
  "name": "lookup_customer",
  "description": "Look up a customer by phone number, name, or email. Call this at the start of every conversation.",
  "parameters": {
    "phone": "string — caller phone number",
    "search_text": "string — name or email if phone not available"
  }
}
```
→ Calls `GET /Customers?courseId=X&searchText={phone or name}`

---

### Tool 2: `get_available_slots`
```python
{
  "name": "get_available_slots",
  "description": "Get available tee time slots for a given date and player count.",
  "parameters": {
    "date": "string YYYY-MM-DD — the date requested",
    "players": "integer — number of players (default 1)",
    "holes": "integer — 9 or 18 (default 18)",
    "start_time": "string HH:mm — earliest time (default 07:00)",
    "end_time": "string HH:mm — latest time (default 18:00)"
  }
}
```
→ Calls `GET /TeeTimesV2?courseId=X&date=X&startTime=X&endTime=X&Players=X&holes=X`

---

### Tool 3: `get_slot_pricing`
```python
{
  "name": "get_slot_pricing",
  "description": "Get the price for a specific tee time slot before confirming a booking.",
  "parameters": {
    "slot_id": "integer — slot ID from get_available_slots",
    "date": "string YYYY-MM-DD",
    "start_time": "string HH:mm",
    "end_time": "string HH:mm",
    "hole_group": "string",
    "players": "integer",
    "holes": "integer",
    "customer_id": "integer — optional, for member pricing"
  }
}
```
→ Calls `POST /TeeTimesV2/SlotDetails`

---

### Tool 4: `book_tee_time`
```python
{
  "name": "book_tee_time",
  "description": "Book a tee time slot for the caller. Only call after caller confirms the time and price.",
  "parameters": {
    "customer_id": "integer",
    "golfer_id": "integer",
    "date": "string YYYY-MM-DD",
    "slot_id": "integer",
    "start_time": "string HH:mm",
    "end_time": "string HH:mm",
    "hole_group": "string",
    "players": "integer",
    "holes": "integer"
  }
}
```
→ Calls `POST /TeeTimesV2/TeeBookingIntention` then `POST /TeeTimesV2/TeeBookingOrder`

---

### Tool 5: `get_customer_bookings`
```python
{
  "name": "get_customer_bookings",
  "description": "Get upcoming tee time bookings for the caller.",
  "parameters": {
    "customer_id": "integer",
    "start_date": "string YYYY-MM-DD — default today",
    "end_date": "string YYYY-MM-DD — default 30 days from today"
  }
}
```
→ Calls `GET /customer/PlayingHistory?customerId=X&startDate=X&endDate=X`

---

### Tool 6: `cancel_booking`
```python
{
  "name": "cancel_booking",
  "description": "Cancel an existing tee time booking. Only call after caller confirms cancellation.",
  "parameters": {
    "booking_id": "integer — the booking to cancel"
  }
}
```
→ Calls `PUT /api/v1/teetimes/Cancel`

---

## 8. Code Structure

```
server/
├── bot.py              ← main entry point (already exists, will be updated)
├── tools.py            ← NEW: all LLM tool functions + API calls
├── golfler_client.py   ← NEW: HTTP client wrapper for Golfler POS API
├── test_api.py         ← testing script (already created)
├── pyproject.toml
└── .env
```

### `golfler_client.py` — responsibilities:
- Login on startup, store token
- Auto re-login on 401
- Provide async methods: `login()`, `get_customers()`, `get_slots()`, `book()`, `cancel()`
- Single shared `httpx.AsyncClient` instance

### `tools.py` — responsibilities:
- Define OpenAI tool schemas (JSON)
- Implement handler functions that call `golfler_client`
- Return clean, LLM-friendly strings (not raw JSON)
- Handle errors gracefully with user-friendly messages

### `bot.py` changes needed:
- Import and register tools with the OpenAI LLM service
- Call `golfler_client.login()` at startup
- Pass `from_number` from Telnyx into the initial context
- Update system prompt to include golf course name + bot capabilities

---

## 9. Environment Variables

Full `.env` reference:

```env
# Voice AI Services
DEEPGRAM_API_KEY=          # Speech-to-Text
CARTESIA_API_KEY=          # Text-to-Speech
CARTESIA_VOICE_ID=         # TTS voice selection
OPENAI_API_KEY=            # LLM
OPENAI_MODEL=gpt-4o        # LLM model

# Telephony (production only)
TELNYX_API_KEY=            # Only needed for real phone calls

# Golfler POS Integration
GOLFLER_BASE_URL=http://localhost:49521
GOLFLER_API_KEY=OCuED5fcxFU7cgjusr6vlEi3KwGvSNyA
GOLFLER_ADMIN_USERNAME=gophie421
GOLFLER_ADMIN_PASSWORD=12345678!
GOLFLER_CLUB_ID=103273
GOLFLER_COURSE_ID=103274
```

---

## 10. Error Handling

| Scenario | Bot Response |
|----------|-------------|
| Customer not found | "I couldn't find your account. Let me connect you as a guest." |
| No slots available | "I'm sorry, there are no available times on that date. Would you like to try a different day?" |
| Booking failed | "I wasn't able to complete your booking. Please try again or call the pro shop directly." |
| API timeout | "I'm having trouble connecting to our booking system. Please try again in a moment." |
| 401 token expired | Auto re-login silently, retry once. If still fails → apologize and offer to transfer. |
| Cancel failed | "I wasn't able to cancel that booking. Please contact the pro shop directly at [number]." |

---

## 11. Build Order

Follow this sequence to build and test incrementally:

### Phase 1 — API Client (no bot changes yet)
- [ ] Build `golfler_client.py` with login + token management
- [ ] Test all endpoints via `test_api.py`
- [ ] Confirm: customer lookup, available slots, slot pricing, booking, cancellation

### Phase 2 — Tools Layer
- [ ] Build `tools.py` with all 6 tool functions
- [ ] Write tool schemas (JSON for OpenAI function calling)
- [ ] Unit test each tool independently

### Phase 3 — Bot Integration
- [ ] Register tools with OpenAI LLM in `bot.py`
- [ ] Add startup login call
- [ ] Update system prompt with course name + capabilities
- [ ] Pass `from_number` into initial context for WebRTC testing (hardcode test number)

### Phase 4 — Conversation Testing
- [ ] Run bot locally (`python bot.py --transport webrtc`)
- [ ] Test each use case end-to-end via browser
- [ ] Test: booking flow, cancellation, availability check, unknown caller

### Phase 5 — Telephony (production)
- [ ] Set up Telnyx phone number
- [ ] Configure TeXML Bin with ngrok URL
- [ ] Test with a real phone call
- [ ] Replace hardcoded test number with live `from_number`

---

## Key Decisions Summary

| Decision | Choice | Reason |
|----------|--------|--------|
| Auth method | Login at startup, cache token | Avoids login overhead on every call |
| Customer lookup | By phone number (Telnyx) | Automatic, no friction for caller |
| Slot locking | TeeBookingIntention before Order | Thread-safe, prevents double booking |
| Payment | No payment via IVR (pay on arrival) | Phone bookings don't collect card |
| Multi-course | Default to courseId=103274 ("Define") | Single course for now |
| Token expiry | Auto re-login on 401 | Seamless recovery |

---

## 12. Stateless Migration — IVR Provisioning (COMPLETED)

> **What changed:** LooperVoice Python server no longer owns any database.
> All IVR provisioning config is stored in the Golfler POS SQL Server.
> Python is stateless — it handles Twilio operations and proxies config reads/writes to POS.

---

### 12.1 What Was Built

#### POS Side — New IVR Endpoints (`PosApi/Controllers/IVRController.cs`)

Pure ADO.NET (`SqlConnection`/`SqlCommand`) — no EF6, bypasses the EDMX context entirely to avoid `UnintentionalCodeFirstException` and duplicate CLR type mapping errors.

| Method | Endpoint | Action |
|--------|----------|--------|
| GET | `/IVR/ClubByPhone?phone=` | Looks up club + courses by Twilio phone number — called on every inbound call |
| GET | `/IVR/ClubCourses?clubId=` | Returns all courses under a club for the activate checklist |
| GET | `/IVR/Status?courseId=` | Returns full IVR status for a course (used by Angular panel on open) |
| POST | `/IVR/Config` | Saves phone number + Twilio SID to `GF_IVRConfig`, saves webhook to `GF_WebHooks` |
| POST | `/IVR/ToggleCourse` | Upserts `GF_Settings` row `Name='IVR_Enabled'` for a course |
| DELETE | `/IVR/Deactivate?clubId=` | Soft-deletes `GF_IVRConfig`, disables all `GF_Settings IVR_Enabled`, removes webhook |
| POST | `/IVR/LogCall` | Records a completed call (stub — returns success) |

Auth: all endpoints protected by `[ApiKeyAuthorizationFilter]` — requires `ApiKey` header.

#### POS Side — Database Tables Used

| Table | Purpose |
|-------|---------|
| `GF_IVRConfig` | Stores club phone number, Twilio SID, activation status, timestamps |
| `GF_Settings` | Row per course: `Name='IVR_Enabled'`, `Value='true'/'false'`, `CourseID` |
| `GF_WebHooks` | Stores Python bot webhook URL: `Type='IVR_VOICE'`, `ClubId` |
| `GF_CourseInfo` | Read-only: course name, `ClubHouseID` (FK to club), `TimeZoneId` |
| `GF_Courses` | Read-only: club name |

#### Python Side — `pos_client.py`

Singleton `httpx.AsyncClient` that wraps all 7 POS IVR endpoints.
Base URL: `POS_API_BASE_URL` from `.env`. Auth: `ApiKey` header.

```
pos_client.get_club_by_phone(phone)    → GET /IVR/ClubByPhone
pos_client.get_club_courses(club_id)   → GET /IVR/ClubCourses
pos_client.get_ivr_status(course_id)   → GET /IVR/Status
pos_client.save_config(...)            → POST /IVR/Config
pos_client.toggle_course(id, enabled)  → POST /IVR/ToggleCourse
pos_client.deactivate(club_id)         → DELETE /IVR/Deactivate
pos_client.log_call(...)               → POST /IVR/LogCall
```

#### Python Side — `routers/pos_api.py`

Angular-facing REST endpoints at `http://localhost:8000/api/pos/`:

| Endpoint | What it does |
|----------|-------------|
| `GET /ivr-status` | Proxies POS `/IVR/Status`, reshapes response for Angular |
| `GET /available-numbers` | Calls Twilio API to search available phone numbers |
| `POST /billing-preview` | Returns prorated charge calculation (no DB needed) |
| `POST /activate` | Buys Twilio number → saves to POS via `/IVR/Config` → enables courses via `/IVR/ToggleCourse` |
| `POST /toggle-course` | Proxies to POS `/IVR/ToggleCourse` |
| `DELETE /deactivate` | Releases Twilio number → proxies to POS `/IVR/Deactivate` |
| `POST /register-course` | No-op (courses already exist in POS) — kept for Angular compatibility |

#### Angular Side — `looper-voice` component

Reads `CurrentCourseID` from `localStorage` on init. All HTTP calls go through `LooperVoiceService` to `http://localhost:8000/api/pos`.

---

### 12.2 Activate Flow (Number Purchase)

```
Angular confirmActivation()
  └─► POST /api/pos/activate { pos_course_id, phone_number, enable_course_ids }

Python:
  1. GET POS /IVR/Status?courseId=...          ← get clubId, confirm not yet active
  2. Twilio API: buy phone_number               ← provision_service.provision_number()
  3. POST POS /IVR/Config                       ← save number + SID + webhook URL
       → INSERT GF_IVRConfig (ClubId, PhoneNumber, TwilioSid, Status='active')
       → INSERT GF_WebHooks  (ClubId, Type='IVR_VOICE', URL=bot_webhook)
  4. GET POS /IVR/ClubCourses?clubId=...        ← get course list
  5. POST POS /IVR/ToggleCourse (per course)    ← UPSERT GF_Settings IVR_Enabled=true
```

---

### 12.3 Toggle Course Flow

```
Angular toggleCourse(courseId, enabled)
  └─► POST /api/pos/toggle-course { pos_course_id, enabled }

Python:
  └─► POST POS /IVR/ToggleCourse { PosCourseId, Enabled }
        → UPSERT GF_Settings WHERE Name='IVR_Enabled' AND CourseID=@cid
```

---

### 12.4 Inbound Call Flow (Bot)

```
Twilio dials BOT_WEBHOOK_BASE_URL/ivr/club-call
  └─► Python routers/ivr_webhook.py
        └─► pos_client.get_club_by_phone(caller_number)
              → GET POS /IVR/ClubByPhone?phone=...
              → returns club name, webhook URL, enabled courses
        └─► Bot greets caller, routes to correct course
```

---

### 12.5 Key Files Changed

| File | Change |
|------|--------|
| `server/pos_client.py` | New — POS IVR HTTP client singleton |
| `server/routers/pos_api.py` | New — Angular-facing provisioning endpoints |
| `server/routers/ivr_webhook.py` | New — Twilio inbound call webhook handler |
| `PosApi/Controllers/IVRController.cs` | New — 7 IVR REST endpoints |
| `PosApi/Models/IVR.cs` | New — DTOs + pure ADO.NET business logic |
| `PosApi/PosApi.csproj` | Updated — added `<Compile Include>` for both new files |
| `GolflerDataModel/Models/GolflerDataModel.Context.IVR.cs` | Emptied — removed `DbSet<GF_IVRConfig>` that caused EF6 crash |

---

### 12.6 Why Pure ADO.NET in IVR.cs (not EF6)

Two EF6 blockers made it necessary:

1. **`UnintentionalCodeFirstException`** — Adding `DbSet<GF_IVRConfig>` to the EDMX-generated partial context caused EF to call `OnModelCreating`, which throws by design in Database-First mode.
2. **Ambiguous CLR type** — `PosApi.Models` contains auto-generated duplicates of `GF_Settings`, `GF_CashPayouts`, etc. (same as `GolflerDataModel.Models`). EF6 cannot resolve which class maps to which table.

Solution: bypass EF entirely. Extract the SQL connection string from the EF connection string using `EntityConnectionStringBuilder`, then use `SqlConnection`/`SqlCommand` directly.
