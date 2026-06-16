# Story 001 — LooperVoice API Consolidation & Stateless POS Migration

**Jira Epic:** [CCAI-309 — Looper Voice](https://clubcaddie.atlassian.net/browse/CCAI-309)
**Jira Task:** [CCAI-310 — Remove unnecessary APIs and make 1 single API to manage Looper Voice Settings](https://clubcaddie.atlassian.net/browse/CCAI-310)
**Branch:** `feature/stateless-pos-migration`
**Date Documented:** 2026-06-13

---

## Overview

The goal of this task is to clean up the Looper Voice integration so that Angular never talks directly to the Python IVR server. All API traffic must flow through the ASP.NET POS layer:

```
Angular (UI) → ASP.NET PosApi → Python LooperVoice Server
```

Additionally, the Python server itself was migrated from a stateful model (Club owns IVR per-course) to a stateless model (config lives in `IvrPhoneRegistry` JSONB, read on every call — no live POS callbacks in the call path).

---

## Repositories Involved

| Codebase | Location | Purpose |
|---|---|---|
| ASP.NET PosApi | `D:\project\golfler_asp_2` | Middleware layer — all Angular requests proxy through here |
| Angular Frontend | `D:\project\sgs-cts-angular` | ClubCaddie settings UI |
| Python IVR Server | `D:\LooperVoice` | Twilio bot, provisioning, analytics |

---

## Sub-Tasks

| Ticket | Title | Status |
|---|---|---|
| [CCAI-311](https://clubcaddie.atlassian.net/browse/CCAI-311) | Update Looper Voice Table Name to GF_LooperVOiceIntegration | ✅ Dev Done |
| [CCAI-312](https://clubcaddie.atlassian.net/browse/CCAI-312) | Update Controller Name to LooperVOiceIntegrationController | ✅ Dev Done |
| [CCAI-313](https://clubcaddie.atlassian.net/browse/CCAI-313) | Make a CRUD to manage Looper Voice settings | ✅ Dev Done |
| CCAI-310 (parent) | Overall task | ⚠️ Still marked "To Do" — needs status update |

---

## What Is Done

### 1. ASP.NET — Table Created (CCAI-311)

**File:** `D:\project\golfler_asp_2\GolflerDB\dbo\Tables\GF_LooperVOiceIntegration.sql`

The table `GF_LooperVOiceIntegration` is fully created with the following columns:

| Column | Type | Notes |
|---|---|---|
| `Id` | BIGINT IDENTITY PK | |
| `ClubId` | BIGINT NOT NULL | Club owning this IVR config |
| `CourseId` | BIGINT NULL | Primary course at activation |
| `ClubName` | NVARCHAR(256) | Cached at provision time |
| `PhoneNumber` | NVARCHAR(32) NULL | E.164 Twilio number |
| `FriendlyNumber` | NVARCHAR(20) | Human-readable e.g. (408) 555-1234 |
| `TwilioSid` | NVARCHAR(50) | Twilio SID for release |
| `WebhookUrl` | VARCHAR(500) | Twilio webhook URL |
| `EnvName` | NVARCHAR(32) | Environment tag (Local, CC17, etc.) |
| `BaseUrl` | NVARCHAR(512) | POS base URL for Python callbacks |
| `EnableCourseIds` | NVARCHAR(MAX) | JSON array of enabled course IDs |
| `Status` | NVARCHAR(20) | Lifecycle state (see below) |
| `ActivatedAt` | DATETIME | When number was purchased |
| `ReleasedAt` | DATETIME | When number was released |
| `CreatedAt` | DATETIME | Row creation |
| `UpdatedAt` | DATETIME | Last update |
| `IsDeleted` | BIT | Soft delete flag |

**Status lifecycle:**
```
search_initiated → number_registered | registration_failed → released
```

**Migration scripts applied** (all in `D:\project\golfler_asp_2\GolflerDB\DBScripts\LooperVoice\`):
- `0002_AddEnableCourseIds_UpdateStatusValues.sql`
- `0003_AddClubNameCourseId.sql`
- `0004_MakePhoneNumberNullable.sql`
- `0005_FixClubIdUniqueIndex_AddEnvName.sql`

> **Note on naming:** The table name is `GF_LooperVOiceIntegration` — the capital "V" in "VOice" is intentional per the ticket wording. It is a known typo in the naming but kept for consistency with the ticket requirement.

---

### 2. ASP.NET — Controller Created (CCAI-312)

**File:** `D:\project\golfler_asp_2\PosApi\Controllers\LooperVOiceIntegrationController.cs`
**File:** `D:\project\golfler_asp_2\PosApi\Models\LooperVOiceModel.cs` (~706 lines)

The controller `LooperVOiceIntegrationController` exposes the following endpoints. Angular talks exclusively to these — never directly to Python.

| Method | Endpoint | What it does |
|---|---|---|
| GET | `/LooperVOiceIntegration/ClubByPhone?phone=...` | Resolve club + courses by Twilio phone number |
| GET | `/LooperVOiceIntegration/ClubCourses?clubId=...` | List courses for a club with IVR status |
| POST | `/LooperVOiceIntegration/LogCall` | Log IVR call details **(stub — see remaining items)** |
| POST | `/LooperVOiceIntegration/Settings` | Unified settings dispatcher (see below) |
| GET | `/LooperVOiceIntegration/Registry?clubId=...&envName=...` | Get IVR registration history |

**Auth:** All endpoints protected by `[ApiKeyAuthorizationFilter]`.

**Web.config setting:** `LooperVoicePythonUrl` defaults to `http://localhost:8000` — the proxy target.

---

### 3. ASP.NET — Unified Settings Endpoint (CCAI-313)

**File:** `D:\project\golfler_asp_2\PosApi\Controllers\LooperVOiceIntegrationController.cs`

`POST /LooperVOiceIntegration/Settings` is the single consolidated endpoint. It accepts a `SettingsRequest` with an `Action` discriminator and dispatches to the appropriate method in `IVRIntegration`:

| Action value | What it does | Python proxy target |
|---|---|---|
| `status` | Get current IVR status for a course | reads DB directly |
| `searchNumbers` | Search available Twilio numbers by area code | `POST /api/loopervoice/settings` |
| `activate` | Purchase Twilio number, register in DB | `POST /api/loopervoice/settings` |
| `toggleCourse` | Enable/disable a course on the shared number | `POST /api/loopervoice/settings` |
| `deactivate` | Release Twilio number, mark as released | `POST /api/loopervoice/settings` |

All proxy calls in `LooperVOiceModel.cs` use `LooperVoicePythonUrl` from Web.config and forward `X-API-Key` for authentication.

---

### 4. Python Server — Stateless Migration Completed

**Old file (DELETED):** `D:\LooperVoice\server\routers\pos_api.py`

The old `pos_api.py` was stateful — it maintained Club/Course models and did live POS API calls during the call path. It has been deleted and replaced by:

**New file:** `D:\LooperVoice\server\routers\ivr_provision.py`
**Route prefix:** `/api/loopervoice`

| Method | Endpoint | What it does |
|---|---|---|
| POST | `/api/loopervoice/settings` | Multi-action endpoint (searchNumbers / activate / toggleCourse / deactivate) |
| POST | `/api/loopervoice/register` | Store an already-purchased Twilio number |
| GET | `/api/loopervoice/registry` | Fetch registry rows for a club by `club_id` + `env_name` |

All config is now stored in `IvrPhoneRegistry` (PostgreSQL JSONB). The IVR call path reads this config once at call-start — no live POS API calls mid-call.

**The full Python API surface** (`D:\LooperVoice\server\routers\`):

| Router file | Prefix | Key responsibility |
|---|---|---|
| `admin.py` | `/admin/api` | Club/Course CRUD, Stripe billing setup |
| `admin_calls.py` | `/admin` | JWT auth, paginated call log, cost analytics |
| `admin_dashboard.py` | `/admin` | Live calls (SSE), IVR registry management |
| `admin_environments.py` | `/admin/environments` | Environment health ping + uptime |
| `admin_settings.py` | `/admin/settings` | System settings CRUD (Twilio, TTS, STT, IVR greeting) |
| `ivr_admin.py` | `/api` | Number search, billing preview, activate/deactivate (Angular-facing) |
| `ivr_provision.py` | `/api/loopervoice` | POS proxy target — multi-action settings |
| `ivr_webhook.py` | `/ivr` | Twilio call entry, WebSocket bot, audio generation |
| `webrtc_test.py` | `/webrtc` | Browser WebRTC test calls |

---

### 5. Angular — Routes Through ASP.NET Only

**Files:**
- `D:\project\sgs-cts-angular\src\app\service\looper-voice.service.ts`
- `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.ts`
- `D:\project\sgs-cts-angular\src\app\setting\looper-voice\looper-voice.component.html`

Angular's `LooperVoiceService` is correctly wired — all calls go to the ASP.NET `baseURL` (stored in localStorage as `env`). The service comment explicitly states: _"Angular never calls the Python service directly; POS handles auth and routing."_

**API calls Angular makes (all through ASP.NET):**

| Action | Method | Endpoint |
|---|---|---|
| Get IVR status | POST | `/LooperVoiceIntegration/Settings` (action: `status`) |
| Search numbers | POST | `/LooperVoiceIntegration/Settings` (action: `searchNumbers`) |
| Activate | POST | `/LooperVoiceIntegration/Settings` (action: `activate`) |
| Toggle course | POST | `/LooperVoiceIntegration/Settings` (action: `toggleCourse`) |
| Deactivate | POST | `/LooperVoiceIntegration/Settings` (action: `deactivate`) |
| Get courses | GET | `/LooperVoice/ClubCourses` |
| Get registry | GET | `/LooperVoice/Registry` |

The `LooperVoiceComponent` implements a multi-step wizard:
```
loading → not-configured → pick-number → billing → success → status
```

Route registered at `/setting/looper-voice`. Menu item added to the settings sidebar.

---

## What Is Remaining

### R1 — Update CCAI-310 Status in Jira
**Priority: Low**
The parent task is still marked **"To Do"** in Jira even though all 3 sub-tasks are **Dev Done**. This is a bookkeeping gap — the parent should be moved to **Dev Done** or **In Review** once the branch is verified.

---

### R2 — Merge `feature/stateless-pos-migration` to Main
**Priority: High**
The entire migration (deleted `pos_api.py`, new `ivr_provision.py`, updated models, new routers) is sitting on the `feature/stateless-pos-migration` branch in `D:\LooperVoice`. It has not been merged to `main`. The ASP.NET changes exist on their own branch as well.

Before merging:
- Confirm `ivr_provision.py` endpoints match what `LooperVOiceModel.cs` proxy methods call
- Run end-to-end test: Angular → ASP.NET → Python `ivr_provision.py` → DB

---

### R3 — Fix `LogCall` Stub in ASP.NET Controller
**Priority: Medium**

`POST /LooperVOiceIntegration/LogCall` currently returns a success response without doing anything. The Python server has a full call analytics system (`CallLog`, `CallTranscriptTurn` models, `/admin/calls` endpoints). The ASP.NET endpoint should either:
- Forward the call log payload to Python's analytics endpoint, **or**
- Write directly to the ASP.NET `GF_LooperVOiceIntegration`-related tables (if analytics are to live in SQL Server)

This needs a decision on where call analytics are owned (Python DB vs SQL Server).

---

### R4 — Verify Angular Service URL vs ASP.NET Controller Route
**Priority: Medium — Potential Bug**

Angular's `LooperVoiceService` calls:
- `/LooperVoice/ClubCourses` (no "Integration" suffix)
- `/LooperVoice/Registry` (no "Integration" suffix)

But the ASP.NET controller's route prefix is `/LooperVOiceIntegration/`. The full controller paths are:
- `/LooperVOiceIntegration/ClubCourses`
- `/LooperVOiceIntegration/Registry`

**This is a potential URL mismatch.** If Angular is sending requests to `/LooperVoice/ClubCourses` and the controller only listens on `/LooperVOiceIntegration/ClubCourses`, these calls will 404.

**Action:** Verify and align the Angular service URL constants with the ASP.NET controller route attributes. One of the two must be updated.

---

### R5 — LooperVoice Menu Item Not in Permission System
**Priority: Low (deferred by design)**

The "Looper Voice" sidebar menu entry in Angular is hardcoded in `setting.component.ts` (lines 130–138) with a comment:

> _"remove this block and add it to the backend menu config once role-gating is implemented."_

This is intentionally deferred. When role-gating is ready, the hardcoded push must be removed and replaced with a backend-driven permission entry so that only authorized clubs see the menu item.

---

### R6 — Integration Test: End-to-End Provision Flow
**Priority: High (before merge)**

The critical path that needs manual or automated verification:

```
1. Angular POST /LooperVOiceIntegration/Settings {action: "searchNumbers"}
2. ASP.NET LooperVOiceModel.SearchNumbersViaProxy()
   → HTTP POST LooperVoicePythonUrl/api/loopervoice/settings {action: "searchNumbers"}
3. Python ivr_provision.py handles searchNumbers
   → Twilio API call
4. Response flows back through ASP.NET to Angular

Repeat for: activate, toggleCourse, deactivate
```

A live phone call test should also verify:
```
5. Twilio calls the webhook URL (ivr/club-call)
6. Python reads IvrPhoneRegistry (no POS call)
7. Bot connects via WebSocket
8. Call ends → /ivr/status/{pos_course_id} logs analytics
```

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────┐
│                    ClubCaddie Angular UI                     │
│         D:\project\sgs-cts-angular                          │
│  LooperVoiceComponent → LooperVoiceService                  │
│  All calls to baseURL (localStorage "env") = ASP.NET POS    │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP (API Key auth)
                           ▼
┌─────────────────────────────────────────────────────────────┐
│                  ASP.NET PosApi                             │
│         D:\project\golfler_asp_2                            │
│  LooperVOiceIntegrationController                           │
│  ├── GET  /LooperVOiceIntegration/ClubByPhone               │
│  ├── GET  /LooperVOiceIntegration/ClubCourses               │
│  ├── POST /LooperVOiceIntegration/LogCall  ← STUB           │
│  ├── POST /LooperVOiceIntegration/Settings (dispatcher)     │
│  └── GET  /LooperVOiceIntegration/Registry                  │
│                                                             │
│  LooperVOiceModel (IVRIntegration class)                    │
│  ├── reads/writes GF_LooperVOiceIntegration (SQL Server)    │
│  └── proxies action calls → Python (LooperVoicePythonUrl)   │
└──────────────────────────┬──────────────────────────────────┘
                           │ HTTP (X-API-Key)
                           ▼
┌─────────────────────────────────────────────────────────────┐
│              Python LooperVoice Server                      │
│         D:\LooperVoice\server                               │
│                                                             │
│  ivr_provision.py  POST /api/loopervoice/settings           │
│  ├── searchNumbers → Twilio API                             │
│  ├── activate      → Twilio API + IvrPhoneRegistry write    │
│  ├── toggleCourse  → IvrPhoneRegistry update                │
│  └── deactivate    → Twilio API + IvrPhoneRegistry update   │
│                                                             │
│  ivr_webhook.py  (Twilio calls this directly)              │
│  ├── POST /ivr/club-call   ← Twilio inbound call            │
│  ├── WS   /ivr/ws/{id}    ← Twilio media stream            │
│  └── POST /ivr/status/{id} ← Call end analytics            │
│                                                             │
│  admin_settings.py  (Dashboard: Twilio/TTS/STT config)     │
│  admin_calls.py     (Dashboard: call logs + analytics)      │
│  admin_dashboard.py (Dashboard: live calls, registry UI)    │
└─────────────────────────────────────────────────────────────┘
                           │
                           ▼
                    PostgreSQL (IvrPhoneRegistry,
                    CallLog, SystemSetting, ...)
                    +
                    SQL Server (GF_LooperVOiceIntegration)
```

---

## Summary Checklist

| # | Item | Status |
|---|---|---|
| CCAI-311 | Table `GF_LooperVOiceIntegration` created in SQL Server | ✅ Done |
| CCAI-312 | Controller renamed to `LooperVOiceIntegrationController` | ✅ Done |
| CCAI-313 | Unified Settings endpoint with 5 actions | ✅ Done |
| — | Python `pos_api.py` replaced with stateless `ivr_provision.py` | ✅ Done |
| — | Angular `LooperVoiceService` routes through ASP.NET only | ✅ Done |
| — | Angular `LooperVoiceComponent` settings UI complete | ✅ Done |
| R1 | Update CCAI-310 parent ticket status in Jira | ⬜ Remaining |
| R2 | Merge `feature/stateless-pos-migration` to main | ⬜ Remaining |
| R3 | Implement `LogCall` (currently a stub) | ⬜ Remaining |
| R4 | Verify Angular URL vs ASP.NET route mismatch | ⚠️ Verify First |
| R5 | Move LooperVoice menu to backend permission system | ⬜ Deferred |
| R6 | End-to-end integration test of full provision flow | ⬜ Remaining |
