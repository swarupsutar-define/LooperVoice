# LooperVoice IVR Auto-Provisioning Architecture
## Production-Ready Design: Club → Course → Dedicated IVR Number

**Document Version:** 1.0  
**Date:** 2026-05-14  
**Audience:** Product, Backend Engineers, Frontend Engineers  
**Telephony Provider:** Twilio (primary) / Telnyx (alternative)

---

## Table of Contents

1. [Executive Summary](#1-executive-summary)
2. [Entity Model](#2-entity-model)
3. [System Architecture Overview](#3-system-architecture-overview)
4. [UX Flow — Club Admin Journey](#4-ux-flow--club-admin-journey)
5. [Billing & Payment Flow](#5-billing--payment-flow)
6. [Backend Architecture](#6-backend-architecture)
7. [Database Schema](#7-database-schema)
8. [API Specifications](#8-api-specifications)
9. [Twilio Integration — Technical Details](#9-twilio-integration--technical-details)
10. [IVR Bot — Course-Context Loading](#10-ivr-bot--course-context-loading)
11. [Security Considerations](#11-security-considerations)
12. [Error Handling & Edge Cases](#12-error-handling--edge-cases)
13. [Scalability & Deployment](#13-scalability--deployment)

---

## 1. Executive Summary

LooperVoice enables golf clubs to offer an AI-powered IVR (Interactive Voice Response) phone system for each of their courses — so golfers can call a dedicated number to book tee times, check availability, or get course info, all without speaking to a human.

**The core promise:** A club admin enables LooperVoice for a course with one click. Within seconds, a dedicated local phone number is automatically purchased and goes live — no Twilio dashboard visits, no manual configuration, no IT involvement.

### Key Actors

| Actor | Role |
|---|---|
| **Club Admin** | Manages all courses under a club, controls billing and feature toggles |
| **LooperVoice Platform** | Provisions numbers, runs IVR bots, manages course context |
| **Twilio** | Telephony provider — sells/manages phone numbers, routes calls |
| **Golfer (End User)** | Calls the course's IVR number |

---

## 2. Entity Model

```
Club (e.g., "Pinehurst Golf & Country Club")
│
├── Club Admin (1 or more admins per club)
│
├── Course A  — "North Course"   → IVR: (910) 555-0101  ✓ Active
├── Course B  — "South Course"   → IVR: Not enabled
└── Course C  — "Championship"   → IVR: (910) 555-0188  ✓ Active
```

**Rules:**
- One Club has many Courses
- One Course gets exactly one dedicated IVR phone number when activated
- The Club Admin manages all courses but billing is at the Club level
- Each Course's IVR is independent — its own number, its own bot context, its own call logs

---

## 3. System Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│                        CLUB ADMIN DASHBOARD                     │
│                    (Web App / ClubCaddie Plugin)                 │
└──────────────────────────────┬──────────────────────────────────┘
                               │ HTTPS REST API
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│                    LOOPERVOICE BACKEND API                       │
│                                                                  │
│  ┌────────────────┐  ┌──────────────────┐  ┌────────────────┐  │
│  │  Auth Service  │  │ Provision Service │  │ Billing Service│  │
│  └────────────────┘  └────────┬─────────┘  └───────┬────────┘  │
│                               │                     │           │
│                      ┌────────▼─────────┐    ┌──────▼──────┐   │
│                       │  Twilio Client   │    │   Stripe    │   │
│                       └────────┬─────────┘    └─────────────┘   │
│                                │                                 │
│  ┌─────────────────────────────▼──────────────────────────────┐ │
│  │                       PostgreSQL DB                         │ │
│  │          clubs | courses | ivr_numbers | call_logs          │ │
│  └────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────┘
                               │
              ┌────────────────┴─────────────────┐
              │           TWILIO PLATFORM         │
              │  Phone Numbers  |  Call Routing   │
              └────────────────┬─────────────────┘
                               │ Incoming call webhook
                               ▼
┌─────────────────────────────────────────────────────────────────┐
│                     LOOPERVOICE IVR BOT                         │
│              POST /ivr/call/{course_id}                         │
│                                                                  │
│   1. Load course context from DB (name, hours, tee system)      │
│   2. Respond with TwiML — AI-powered voice interaction          │
│   3. Log call to call_logs table                                │
└─────────────────────────────────────────────────────────────────┘
```

---

## 4. UX Flow — Club Admin Journey

### 4.1 Onboarding (One-Time Setup)

```
Step 1: Sign Up / Connect Account
┌──────────────────────────────────────────────────┐
│  Welcome to LooperVoice                          │
│                                                  │
│  Club Name:     [ Pinehurst Golf & CC          ] │
│  Admin Email:   [ admin@pinehurst.com          ] │
│  Phone:         [ (910) 555-0000               ] │
│  Country:       [ United States  ▼             ] │
│                                                  │
│  [ Connect with ClubCaddie ]  or  [ Manual Setup]│
└──────────────────────────────────────────────────┘

Step 2: Add Payment Method (Stripe)
┌──────────────────────────────────────────────────┐
│  Add Billing Details                             │
│                                                  │
│  Card Number:   [ **** **** **** 4242          ] │
│  Expiry:        [ 12/28 ]  CVV: [ *** ]          │
│  Billing ZIP:   [ 28374  ]                       │
│                                                  │
│  LooperVoice charges:                            │
│  • $29/mo per active course IVR                  │
│  • Includes phone number + all call minutes      │
│  • Billed on the 1st of each month               │
│                                                  │
│              [ Save Card & Continue ]            │
└──────────────────────────────────────────────────┘

Step 3: Courses Auto-Imported (from ClubCaddie) or Manual Add
┌──────────────────────────────────────────────────┐
│  Your Courses                                    │
│                                                  │
│  ✓ North Course        LooperVoice: [Enable]     │
│  ✓ South Course        LooperVoice: [Enable]     │
│  ✓ Championship Course LooperVoice: [Enable]     │
│                                                  │
│  [ + Add Course Manually ]                       │
└──────────────────────────────────────────────────┘
```

---

### 4.2 Activating IVR for a Course (The Core Flow)

**Admin clicks "Enable" on "North Course":**

```
Step 1 — Confirm Course Details
┌──────────────────────────────────────────────────┐
│  Activate LooperVoice IVR                        │
│  Course: North Course                            │
│                                                  │
│  Course Location:   Pinehurst, NC  28374         │
│  Preferred Area Code: [ 910 ] (auto-detected)    │
│                                                  │
│  LooperVoice will:                               │
│  ✓ Assign a dedicated local phone number         │
│  ✓ Set up AI-powered IVR for this course         │
│  ✓ Start at $29/month — prorated this month      │
│                                                  │
│         [ Cancel ]    [ Continue → ]             │
└──────────────────────────────────────────────────┘

Step 2 — Pick a Number (System fetches 5 options from Twilio)
┌──────────────────────────────────────────────────┐
│  Choose Your IVR Number                          │
│  Available local numbers near Pinehurst, NC:     │
│                                                  │
│  ○ (910) 555-0101  — Pinehurst, NC               │
│  ○ (910) 555-0142  — Pinehurst, NC               │
│  ○ (910) 555-0188  — Aberdeen, NC                │
│  ○ (910) 555-0205  — Southern Pines, NC          │
│  ● (910) 555-0217  — Pinehurst, NC  ← Selected  │
│                                                  │
│  [ Refresh Options ]   [ ← Back ] [ Confirm → ] │
└──────────────────────────────────────────────────┘

Step 3 — Billing Confirmation
┌──────────────────────────────────────────────────┐
│  Confirm & Activate                              │
│                                                  │
│  Course:       North Course                      │
│  IVR Number:   (910) 555-0217                    │
│  Plan:         LooperVoice Standard              │
│  Cost:         $29.00 / month                    │
│  First charge: $14.50 (prorated, today)          │
│  Card:         Visa ending 4242                  │
│                                                  │
│         [ Cancel ]    [ Activate IVR ]           │
└──────────────────────────────────────────────────┘

Step 4 — Success Screen (number goes live in ~5 seconds)
┌──────────────────────────────────────────────────┐
│  ✓ IVR Active — North Course                     │
│                                                  │
│         (910) 555-0217                           │
│                                                  │
│  [ Copy Number ]  [ Call to Test ]               │
│                                                  │
│  Share this number with your golfers.            │
│  All calls to this number are handled by         │
│  LooperVoice AI automatically.                   │
│                                                  │
│  [ Go to Dashboard ]  [ View Call Logs ]         │
└──────────────────────────────────────────────────┘
```

---

### 4.3 Dashboard — Ongoing Management

```
┌─────────────────────────────────────────────────────────────────┐
│  Pinehurst Golf & CC  — LooperVoice Dashboard                   │
├─────────────────────────────────────────────────────────────────┤
│  Course              IVR Number        Status    Calls (30d)    │
├─────────────────────────────────────────────────────────────────┤
│  North Course        (910) 555-0217    ✓ Active      142        │
│  Championship        (910) 555-0101    ✓ Active       89        │
│  South Course        —                 Inactive    [Enable]     │
├─────────────────────────────────────────────────────────────────┤
│  Monthly Bill:  $58.00   (2 active courses × $29)               │
│  Next Invoice:  June 1, 2026                                    │
│  [ View Invoices ]  [ Manage Billing ]                          │
└─────────────────────────────────────────────────────────────────┘
```

---

## 5. Billing & Payment Flow

### 5.1 Pricing Model

| Component | Cost | Who Pays |
|---|---|---|
| LooperVoice subscription | $29/course/month | Club Admin → LooperVoice |
| Twilio phone number | ~$1.15/number/month | LooperVoice absorbs (built into $29) |
| Twilio inbound call minutes | ~$0.0085/min | LooperVoice absorbs |
| Twilio TTS/STT usage | Variable | LooperVoice absorbs |

> LooperVoice pays Twilio directly from its master Twilio account. The club admin never has a Twilio account — they only deal with LooperVoice billing via Stripe.

### 5.2 Stripe Integration Flow

```
1. Club Admin adds card → Stripe creates Customer + PaymentMethod
2. LooperVoice stores: stripe_customer_id in clubs table
3. On IVR activation:
   a. Create Stripe Subscription for that course
   b. Charge prorated amount immediately
   c. Future charges auto-billed monthly
4. On IVR deactivation:
   a. Cancel Stripe Subscription (end of billing period)
   b. Release Twilio number (save cost)
```

### 5.3 What the Admin Sees

- Single monthly invoice covering all active courses
- Line items per course (e.g., "North Course IVR — $29.00")
- Proration when enabling/disabling mid-month
- Invoice history downloadable as PDF

---

## 6. Backend Architecture

### 6.1 Services

```
loopervoice-api/
├── services/
│   ├── provision_service.py     # Twilio number search + purchase + config
│   ├── billing_service.py       # Stripe subscription management
│   ├── ivr_service.py           # TwiML generation, call handling
│   └── course_context_service.py # Load course data for IVR bot
├── routes/
│   ├── admin_routes.py          # Club admin API endpoints
│   └── ivr_routes.py            # Twilio webhook endpoints
└── models/
    ├── club.py
    ├── course.py
    └── ivr_number.py
```

### 6.2 Provision Service — Core Logic

```python
# services/provision_service.py

from twilio.rest import Client
from twilio.base.exceptions import TwilioRestException

class ProvisionService:

    def __init__(self):
        self.client = Client(TWILIO_ACCOUNT_SID, TWILIO_AUTH_TOKEN)
        self.bot_base_url = "https://bot.loopervoice.com"

    def search_available_numbers(self, area_code: str, count: int = 5) -> list:
        """
        Search Twilio for available local numbers near a given area code.
        Reference: https://www.twilio.com/docs/phone-numbers/api/availablephonenumberlocal-resource
        """
        numbers = self.client.available_phone_numbers("US") \
                             .local \
                             .list(
                                 area_code=area_code,
                                 voice_enabled=True,
                                 exclude_all_address_required=True,
                                 limit=count
                             )
        return [
            {
                "phone_number": n.phone_number,
                "friendly_name": n.friendly_name,
                "locality": n.locality,
                "region": n.region
            }
            for n in numbers
        ]

    def provision_number_for_course(self, course_id: str, phone_number: str) -> dict:
        """
        Purchase a Twilio number and wire it directly to the IVR bot webhook.
        Reference: https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#create-an-incomingphonenumber-resource
        """
        webhook_url = f"{self.bot_base_url}/ivr/call/{course_id}"
        status_callback = f"{self.bot_base_url}/ivr/status/{course_id}"

        try:
            number = self.client.incoming_phone_numbers.create(
                phone_number=phone_number,
                voice_url=webhook_url,
                voice_method="POST",
                status_callback=status_callback,
                status_callback_method="POST",
                friendly_name=f"LooperVoice — Course {course_id}"
            )
            return {
                "phone_number": number.phone_number,
                "twilio_sid": number.sid,
                "status": "active"
            }
        except TwilioRestException as e:
            raise ProvisioningError(f"Twilio error: {e.msg}")

    def release_number(self, twilio_sid: str) -> bool:
        """
        Release a Twilio number back to the pool (called when IVR is disabled).
        Reference: https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#delete-an-incomingphonenumber-resource
        """
        self.client.incoming_phone_numbers(twilio_sid).delete()
        return True

    def update_webhook(self, twilio_sid: str, course_id: str) -> bool:
        """
        Update webhook URL — useful if course_id changes or bot URL changes.
        Reference: https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#update-an-incomingphonenumber-resource
        """
        webhook_url = f"{self.bot_base_url}/ivr/call/{course_id}"
        self.client.incoming_phone_numbers(twilio_sid).update(
            voice_url=webhook_url,
            voice_method="POST"
        )
        return True
```

---

## 7. Database Schema

```sql
-- Top-level club entity
CREATE TABLE clubs (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    name                VARCHAR(255) NOT NULL,
    slug                VARCHAR(100) UNIQUE NOT NULL,       -- "pinehurst-golf-cc"
    country             CHAR(2) NOT NULL DEFAULT 'US',
    stripe_customer_id  VARCHAR(100),                       -- Stripe customer
    billing_email       VARCHAR(255),
    created_at          TIMESTAMP DEFAULT NOW(),
    updated_at          TIMESTAMP DEFAULT NOW()
);

-- Club admins (one club can have multiple admins)
CREATE TABLE club_admins (
    id          UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    club_id     UUID NOT NULL REFERENCES clubs(id) ON DELETE CASCADE,
    email       VARCHAR(255) UNIQUE NOT NULL,
    name        VARCHAR(255),
    role        VARCHAR(50) DEFAULT 'admin',               -- 'owner' | 'admin'
    created_at  TIMESTAMP DEFAULT NOW()
);

-- Individual courses under a club
CREATE TABLE courses (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    club_id         UUID NOT NULL REFERENCES clubs(id) ON DELETE CASCADE,
    name            VARCHAR(255) NOT NULL,
    address         TEXT,
    city            VARCHAR(100),
    state           CHAR(2),
    zip_code        VARCHAR(10),
    area_code       CHAR(3),                               -- derived from zip/state
    timezone        VARCHAR(50) DEFAULT 'America/New_York',
    tee_time_system VARCHAR(100),                          -- 'clubcaddie' | 'foreup' etc.
    ivr_enabled     BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMP DEFAULT NOW(),
    updated_at      TIMESTAMP DEFAULT NOW()
);

-- IVR number assignments — one active record per course
CREATE TABLE ivr_numbers (
    id                      UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id               UUID NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
    phone_number            VARCHAR(20) NOT NULL,           -- "+19105550217"
    twilio_sid              VARCHAR(50) NOT NULL UNIQUE,    -- "PN..." from Twilio
    status                  VARCHAR(20) DEFAULT 'active',   -- 'active' | 'released'
    stripe_subscription_id  VARCHAR(100),                   -- Stripe sub for this course
    activated_at            TIMESTAMP DEFAULT NOW(),
    released_at             TIMESTAMP,
    CONSTRAINT one_active_per_course UNIQUE (course_id, status)
    -- only one active number per course enforced at app level
);

-- Call logs — every inbound call recorded
CREATE TABLE call_logs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    course_id       UUID NOT NULL REFERENCES courses(id),
    ivr_number_id   UUID REFERENCES ivr_numbers(id),
    twilio_call_sid VARCHAR(50) UNIQUE,
    caller_number   VARCHAR(20),
    duration_secs   INTEGER,
    status          VARCHAR(30),                           -- 'completed' | 'no-answer' etc.
    recording_url   TEXT,
    started_at      TIMESTAMP,
    ended_at        TIMESTAMP
);

-- Indexes
CREATE INDEX idx_courses_club_id ON courses(club_id);
CREATE INDEX idx_ivr_numbers_course_id ON ivr_numbers(course_id);
CREATE INDEX idx_call_logs_course_id ON call_logs(course_id);
CREATE INDEX idx_call_logs_started_at ON call_logs(started_at);
```

---

## 8. API Specifications

### 8.1 Admin API Endpoints

All endpoints require `Authorization: Bearer <jwt_token>` header.

---

#### `GET /api/clubs/{club_id}/courses`

Returns all courses for a club with their IVR status.

**Response:**
```json
{
  "courses": [
    {
      "id": "uuid-course-a",
      "name": "North Course",
      "city": "Pinehurst",
      "state": "NC",
      "ivr_enabled": true,
      "ivr_number": {
        "phone_number": "+19105550217",
        "status": "active",
        "activated_at": "2026-05-01T10:00:00Z"
      }
    },
    {
      "id": "uuid-course-b",
      "name": "South Course",
      "ivr_enabled": false,
      "ivr_number": null
    }
  ]
}
```

---

#### `GET /api/courses/{course_id}/ivr/available-numbers`

Fetches available Twilio numbers for the course's area code. Called during Step 2 of the activation flow.

**Query params:** `area_code` (optional, defaults to course's area code), `count` (default 5)

**Response:**
```json
{
  "area_code": "910",
  "numbers": [
    { "phone_number": "+19105550101", "locality": "Pinehurst", "region": "NC" },
    { "phone_number": "+19105550142", "locality": "Pinehurst", "region": "NC" },
    { "phone_number": "+19105550188", "locality": "Aberdeen",  "region": "NC" }
  ]
}
```

---

#### `POST /api/courses/{course_id}/ivr/activate`

Purchases the chosen number and activates IVR for the course. This is the core provisioning call.

**Request body:**
```json
{
  "phone_number": "+19105550217",
  "confirmed_billing": true
}
```

**Response (200 OK):**
```json
{
  "status": "active",
  "phone_number": "+19105550217",
  "friendly_number": "(910) 555-0217",
  "activated_at": "2026-05-14T10:35:00Z",
  "monthly_cost": 29.00,
  "prorated_charge": 14.50
}
```

**Errors:**
- `409 Conflict` — Course already has an active IVR number
- `402 Payment Required` — Billing not set up or charge failed
- `503 Service Unavailable` — Twilio provisioning failed (number taken by another buyer)

---

#### `DELETE /api/courses/{course_id}/ivr/deactivate`

Disables IVR, releases the Twilio number, cancels Stripe subscription.

**Response:**
```json
{
  "status": "released",
  "message": "IVR deactivated. Your subscription ends on June 1, 2026.",
  "number_released": "+19105550217"
}
```

---

### 8.2 Twilio Webhook Endpoints (Internal)

These are called **by Twilio**, not by the admin.

---

#### `POST /ivr/call/{course_id}`

Twilio calls this when a golfer dials the course's IVR number.

**Twilio sends (form-encoded):**
```
CallSid=CAxxxxxxxxxx
From=+19195551234
To=+19105550217
CallStatus=ringing
```

**Response: TwiML XML**
```xml
<?xml version="1.0" encoding="UTF-8"?>
<Response>
  <Say voice="Polly.Joanna">
    Welcome to North Course at Pinehurst Golf and Country Club.
    To book a tee time, press 1.
    To check today's availability, press 2.
    To hear our hours and location, press 3.
  </Say>
  <Gather numDigits="1" action="/ivr/menu/uuid-course-a" method="POST" timeout="5">
  </Gather>
  <Say>We didn't receive your selection. Please call back and try again.</Say>
</Response>
```

---

#### `POST /ivr/status/{course_id}`

Twilio calls this when a call ends (status callback). Used to write call logs.

**Twilio sends:**
```
CallSid=CAxxxxxxxxxx
CallStatus=completed
CallDuration=183
RecordingUrl=https://api.twilio.com/recordings/...
```

---

## 9. Twilio Integration — Technical Details

### 9.0 Official API Reference Index

Every Twilio API call used in this architecture is listed below with its official documentation link.

| Operation | HTTP Method + Path | Official Docs |
|---|---|---|
| Search available local numbers | `GET /2010-04-01/Accounts/{Sid}/AvailablePhoneNumbers/US/Local.json` | https://www.twilio.com/docs/phone-numbers/api/availablephonenumberlocal-resource |
| Purchase a phone number | `POST /2010-04-01/Accounts/{Sid}/IncomingPhoneNumbers.json` | https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#create-an-incomingphonenumber-resource |
| Update a phone number (webhook) | `POST /2010-04-01/Accounts/{Sid}/IncomingPhoneNumbers/{NumberSid}.json` | https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#update-an-incomingphonenumber-resource |
| Release a phone number | `DELETE /2010-04-01/Accounts/{Sid}/IncomingPhoneNumbers/{NumberSid}.json` | https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#delete-an-incomingphonenumber-resource |
| Fetch an existing number | `GET /2010-04-01/Accounts/{Sid}/IncomingPhoneNumbers/{NumberSid}.json` | https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#fetch-an-incomingphonenumber-resource |
| TwiML `<Say>` verb | Response XML element | https://www.twilio.com/docs/voice/twiml/say |
| TwiML `<Gather>` verb | Response XML element | https://www.twilio.com/docs/voice/twiml/gather |
| TwiML `<Response>` root | Response XML element | https://www.twilio.com/docs/voice/twiml |
| Call status values | `CallStatus` field in webhook | https://www.twilio.com/docs/voice/api/call-resource#call-status-values |
| Webhook request validation | `X-Twilio-Signature` header | https://www.twilio.com/docs/usage/webhooks/webhooks-security |
| Python helper library | `twilio.rest.Client` | https://www.twilio.com/docs/libraries/python |
| Twilio error codes | `TwilioRestException.code` | https://www.twilio.com/docs/api/errors |

### 9.1 Account Structure

LooperVoice operates a **single master Twilio account**. All course numbers live under it.

```
Twilio Master Account (LooperVoice)
├── Phone Number: +1-910-555-0217  → webhook: /ivr/call/uuid-course-a
├── Phone Number: +1-910-555-0101  → webhook: /ivr/call/uuid-course-b
├── Phone Number: +1-602-555-1234  → webhook: /ivr/call/uuid-course-c
└── ... (one per active course)
```

> **Why one master account?**  
> Simpler billing (one Twilio invoice), easier number management, no sub-account complexity. If regulatory isolation per club is needed later, Twilio sub-accounts can be introduced.

### 9.2 Available Number Search — Key Parameters

```
GET /2010-04-01/Accounts/{AccountSid}/AvailablePhoneNumbers/US/Local.json
```

Reference: https://www.twilio.com/docs/phone-numbers/api/availablephonenumberlocal-resource#read-multiple-availablephonenumberlocal-resources

| Parameter | Value Used | Purpose |
|---|---|---|
| `AreaCode` | Course area code | Find local numbers near the course |
| `VoiceEnabled` | `true` | IVR requires voice capability |
| `ExcludeAllAddressRequired` | `true` | Skip numbers that need address proof documents |
| `Limit` | `5` | Return 5 options to show admin |
| `InPostalCode` | Course zip code | Alternative to AreaCode — more precise locality match |
| `NearLatLong` | `lat,long` | Alternative — search by GPS coordinates |

### 9.3 Number Purchase — Key Parameters

```
POST /2010-04-01/Accounts/{AccountSid}/IncomingPhoneNumbers.json
```

Reference: https://www.twilio.com/docs/phone-numbers/api/incomingphonenumber-resource#create-an-incomingphonenumber-resource

| Parameter | Value | Purpose |
|---|---|---|
| `PhoneNumber` | Admin-selected E.164 (e.g. `+19105550217`) | The exact number to purchase |
| `VoiceUrl` | `https://bot.loopervoice.com/ivr/call/{course_id}` | Twilio POSTs here when a call arrives |
| `VoiceMethod` | `POST` | HTTP method Twilio uses for VoiceUrl |
| `StatusCallback` | `https://bot.loopervoice.com/ivr/status/{course_id}` | Twilio POSTs call completion events here |
| `StatusCallbackMethod` | `POST` | HTTP method for StatusCallback |
| `FriendlyName` | `LooperVoice — {course name}` | Human-readable label in Twilio console |

> **Note on `StatusCallback` values:** The `CallStatus` field Twilio sends can be `queued`, `ringing`, `in-progress`, `completed`, `busy`, `failed`, or `no-answer`.  
> Reference: https://www.twilio.com/docs/voice/api/call-resource#call-status-values

### 9.4 Webhook Security — Twilio Request Validation

All Twilio webhook endpoints must validate the `X-Twilio-Signature` header to reject spoofed requests.

```python
from twilio.request_validator import RequestValidator

def validate_twilio_request(request) -> bool:
    validator = RequestValidator(TWILIO_AUTH_TOKEN)
    return validator.validate(
        request.url,
        request.form,
        request.headers.get("X-Twilio-Signature", "")
    )
```

Reference: https://www.twilio.com/docs/usage/webhooks/webhooks-security

### 9.5 Race Condition — Number Already Taken

Between the admin selecting a number (Step 2) and confirming purchase (Step 3), another buyer may have taken it. Handle this:

```python
try:
    number = client.incoming_phone_numbers.create(phone_number=selected_number, ...)
except TwilioRestException as e:
    if e.code == 21422:   # 21422: PhoneNumber is not currently available
        return {"error": "number_taken", "message": "That number was just taken. Please choose another."}
    if e.code == 21421:   # 21421: PhoneNumber parameter is invalid (bad format)
        raise InvalidPhoneNumberError()
    raise
```

> **Twilio error code reference:** https://www.twilio.com/docs/api/errors  
> Relevant codes: `21421` (invalid number format), `21422` (number not available), `21450` (number not purchasable in your account's region)

---

## 10. IVR Bot — Course-Context Loading

When Twilio calls `/ivr/call/{course_id}`, the bot must instantly load course-specific data to personalize the response.

### 10.1 Context Object

```python
# services/course_context_service.py

def get_course_context(course_id: str) -> dict:
    course = db.query("""
        SELECT c.name, c.timezone, c.tee_time_system,
               cl.name as club_name
        FROM courses c
        JOIN clubs cl ON c.club_id = cl.id
        WHERE c.id = %s AND c.ivr_enabled = true
    """, [course_id])

    if not course:
        raise CourseNotFoundError(course_id)

    return {
        "course_name": course["name"],
        "club_name": course["club_name"],
        "timezone": course["timezone"],
        "tee_time_system": course["tee_time_system"]
    }
```

### 10.2 TwiML Response Generation

> **TwiML verb references used below:**
> - `<Say>`: https://www.twilio.com/docs/voice/twiml/say — text-to-speech, supports Amazon Polly voices
> - `<Gather>`: https://www.twilio.com/docs/voice/twiml/gather — collect DTMF key presses from caller
> - `VoiceResponse` (Python SDK): https://www.twilio.com/docs/libraries/python#voice-response

```python
# routes/ivr_routes.py

@app.post("/ivr/call/{course_id}")
async def handle_inbound_call(course_id: str, request: Request):
    if not validate_twilio_request(request):
        raise HTTPException(status_code=403)

    ctx = course_context_service.get_course_context(course_id)

    response = VoiceResponse()
    response.say(
        f"Welcome to {ctx['course_name']}. "
        f"I'm your automated assistant. "
        f"To book a tee time, press 1. "
        f"To check today's availability, press 2. "
        f"To speak with the pro shop, press 0.",
        voice="Polly.Joanna"
    )

    gather = Gather(num_digits=1, action=f"/ivr/menu/{course_id}", method="POST", timeout=5)
    response.append(gather)

    call_log_service.create_log(course_id, request.form)

    return Response(content=str(response), media_type="application/xml")
```

---

## 11. Security Considerations

| Concern | Mitigation |
|---|---|
| Twilio webhook spoofing | Validate `X-Twilio-Signature` on every webhook |
| Unauthorized IVR activation | JWT auth + club membership check on all admin endpoints |
| Number enumeration | Don't expose Twilio SIDs in API responses to admin frontend |
| Billing fraud | Stripe webhook signature validation for payment events |
| PII in call logs | Mask caller numbers in logs (store last 4 digits only) |
| SSRF via webhook URL | Bot webhook URL is hardcoded per-environment, not user-supplied |
| Course ID tampering | Validate course belongs to authenticated club on every request |

---

## 12. Error Handling & Edge Cases

| Scenario | Handling |
|---|---|
| No numbers available in area code | Show message: "No numbers available in 910. Try nearby area code 919." |
| Twilio API timeout during purchase | Retry once; if failed, show error, refund proration |
| Admin disables IVR mid-month | Number released immediately; subscription cancels at period end |
| Course deleted with active IVR | Auto-release Twilio number + cancel Stripe subscription |
| Stripe payment fails | IVR stays active for 3-day grace period; then deactivated |
| Same number selected by two admins simultaneously | First writer wins; second gets `number_taken` error (Twilio 21422) |
| Club admin role removed | Their JWT is invalidated; course IVR continues running uninterrupted |

---

## 13. Scalability & Deployment

### Infrastructure

```
loopervoice-api        → Containerized (Docker), horizontally scalable
loopervoice-ivr-bot    → Separate service, stateless, scales independently
PostgreSQL             → Managed instance (RDS / Supabase)
Redis                  → Cache for course context (reduce DB hits on every call)
```

### Course Context Caching

Every inbound call hits `/ivr/call/{course_id}` — this must be fast (<100ms response to Twilio).

```python
CACHE_TTL = 300  # 5 minutes

def get_course_context_cached(course_id: str) -> dict:
    key = f"course_ctx:{course_id}"
    cached = redis.get(key)
    if cached:
        return json.loads(cached)
    ctx = get_course_context(course_id)
    redis.setex(key, CACHE_TTL, json.dumps(ctx))
    return ctx
```

### Scale Estimates

| Metric | Assumption |
|---|---|
| Clubs | Up to 10,000 |
| Courses per club | 1–5 average |
| Active IVR numbers | Up to 50,000 |
| Peak concurrent calls | ~500 (tournament days) |
| Twilio rate limit | 1 req/sec on number purchase API |

> For bulk onboarding (e.g., ClubCaddie imports 500 clubs at once), queue provisioning jobs with a rate limiter to stay within Twilio's API limits.

---

## Summary — What the Club Admin Does

| Step | Action | Who Automates It |
|---|---|---|
| 1 | Signs up on LooperVoice dashboard | Manual (one-time) |
| 2 | Adds credit card | Manual (one-time, via Stripe) |
| 3 | Sees their courses (auto-imported from ClubCaddie or added manually) | LooperVoice |
| 4 | Clicks "Enable" on a course | Manual (one click) |
| 5 | Picks a local phone number from a list | Manual (one click) |
| 6 | Confirms billing | Manual (one click) |
| 7 | Number is purchased, wired, live | **Fully automated** |
| 8 | Shares number with golfers | Manual |
| 9 | Views call logs, usage stats | Self-serve dashboard |

**Total admin effort:** 3 clicks after initial signup. Everything else is automated.
